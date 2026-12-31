// Orionのマウス・後輪から機体中心の変位と速度を計算し、Visionの遅延を補償する。
#include "management.h"
#include "ring_buffer.h"
#include "robot_packet.h"
#include "util.h"

#define TWO_PI_F (6.2831853071795864769f)
#define RAD_TO_DEG_F (57.295779513082320877f)
#define ENC_NOISE_EVAL_CYCLE (MAIN_LOOP_CYCLE)

// 機体座標でのマウス距離換算と光軸位置。距離の倍率は取付寸法に掛けない。
#if defined(ORION07_LEGACY_POWER)
// 2026A・7番、Power CRC32C 9172D70B。旧Powerのカウント単位で実測。
#define MOUSE_COUNT_DIVISOR 20.0f
#define MOUSE_FLOOR_SCALE_M ((0.066f / 1.56f / 3.0f) * 1.0652984f)
#define MOUSE_AXIS_X_M (-0.0678f)
#define MOUSE_AXIS_Y_M 0.0090f
// 低速旋回の光学変位を実測し、CADの光軸ベクトルに射影した比。
#define MOUSE_ROTATION_RESPONSE 0.5268875f
#else
// 通常版は従来の1600 CPI用の換算と既存の位置補正を保持する。
#define MOUSE_COUNT_DIVISOR 80.0f
#define MOUSE_FLOOR_SCALE_M ((0.066f / 1.56f) / 3.0f)
#define MOUSE_AXIS_X_M (0.066f / 1.56f / 3.0f)
#define MOUSE_AXIS_Y_M 0.0f
#define MOUSE_ROTATION_RESPONSE 1.0f
#endif

// Powerの0x241受信ごとに積算する。global_velは直近の変位。
void mouseOdometryUpdate(mouse_t * mouse, imu_t * imu)
{
  const float yaw = imu->yaw_rad;
  float offset[2] = {MOUSE_AXIS_X_M * MOUSE_ROTATION_RESPONSE, MOUSE_AXIS_Y_M * MOUSE_ROTATION_RESPONSE};
  float rotated_offset[2], floor_diff[2];
  for (int i = 0; i < 2; i++) {
    mouse->raw_diff[i] = -(float)mouse->raw[i] / MOUSE_COUNT_DIVISOR;
    mouse->raw_odom[i] += mouse->raw_diff[i];
  }
  convertLocalToGlobal(mouse->raw_diff, floor_diff, yaw);
  convertLocalToGlobal(offset, rotated_offset, yaw);
  for (int i = 0; i < 2; i++) {
    mouse->pre_odom[i] = mouse->odom[i];
    mouse->floor_odom[i] += floor_diff[i];
    mouse->odom[i] = MOUSE_FLOOR_SCALE_M * mouse->floor_odom[i] - (rotated_offset[i] - offset[i]);
    mouse->global_vel[i] = mouse->odom[i] - mouse->pre_odom[i];
  }
}

void omniOdometryUpdate(motor_t * motor, omni_t * omni, imu_t * imu)
{
  for (int i = 0; i < 4; i++) {
    if (isnan(motor->angle_rad[i])) {
      motor->angle_rad[i] = 0;
    }
    motor->angle_diff[i] = getAngleDiff(motor->angle_rad[i], motor->pre_angle_rad[i]);
    motor->enc_noise_rad[i] = fabsf(motor->angle_diff[i] - ((TWO_PI_F * motor->rps[i]) / MAIN_LOOP_CYCLE)) * RAD_TO_DEG_F;
    motor->enc_noise_sum_rad[i] += motor->enc_noise_rad[i];
    if (motor->enc_noise_rad[i] > motor->enc_noise_peak_rad[i]) {
      motor->enc_noise_peak_rad[i] = motor->enc_noise_rad[i];
    }
    motor->pre_angle_rad[i] = motor->angle_rad[i];
    omni->travel_distance[i] = motor->angle_diff[i] * OMNI_DIAMETER;
  }
  motor->enc_noise_sample_cnt++;
  if (motor->enc_noise_sample_cnt >= ENC_NOISE_EVAL_CYCLE) {
    for (int i = 0; i < 4; i++) {
      motor->enc_noise_avg_rad[i] = motor->enc_noise_sum_rad[i] / motor->enc_noise_sample_cnt;
      motor->enc_noise_max_rad[i] = motor->enc_noise_peak_rad[i];
      motor->enc_noise_sum_rad[i] = 0.0f;
      motor->enc_noise_peak_rad[i] = 0.0f;
    }
    motor->enc_noise_sample_cnt = 0;
  }

  // right back & left back

  // 右後方車輪を基準とした座標系､travel_distance[2]は反転している
  float raw_odom_angle = -(M_PI * 1 / 4);  // + imu->yaw_rad;
  omni->local_raw_odom_vel[0] = omni->travel_distance[1] * cosf(raw_odom_angle) + omni->travel_distance[2] * sinf(raw_odom_angle);
  omni->local_raw_odom_vel[1] = omni->travel_distance[1] * sinf(raw_odom_angle) - omni->travel_distance[2] * cosf(raw_odom_angle);

  omni->local_raw_odom_vel[0] *= MAIN_LOOP_CYCLE / 2;
  omni->local_raw_odom_vel[1] *= MAIN_LOOP_CYCLE / 2;

  convertLocalToGlobal(omni->local_raw_odom_vel, omni->global_raw_odom_vel, imu->yaw_rad);

  // 後輪2輪によるodom
  // 基準座標の原点が後輪輪の推力線の交点になるので､機体中心位置までずらす
  // 原点座標が交点にあるため､回転の影響を無視できる
  float zero_point_offset[2] = {-0.107, 0};  //, offset_dist[2];
#if defined(ORION07_LEGACY_POWER)
  // 後輪交点の移動から旋回分を除き、機体中心の並進速度だけを機体座標で補正する。
  const bool first_sample = omni->offset_dist[0] == 0.0f && omni->offset_dist[1] == 0.0f;
  float previous_offset[2] = {omni->offset_dist[0], omni->offset_dist[1]};
#endif
  convertLocalToGlobal(zero_point_offset, omni->offset_dist, imu->yaw_rad);

  for (int i = 0; i < 2; i++) {
    omni->global_raw_odom[i] += omni->global_raw_odom_vel[i] / MAIN_LOOP_CYCLE;
    omni->pre_odom[i] = omni->odom[i];
#if defined(ORION07_LEGACY_POWER)
    const float delta = first_sample ? 0.0f : omni->offset_dist[i] - previous_offset[i];
    omni->global_odom_speed[i] = omni->global_raw_odom_vel[i] - delta * MAIN_LOOP_CYCLE;
#else
    omni->odom[i] = omni->global_raw_odom[i] - omni->offset_dist[i];
    omni->global_odom_speed[i] = (omni->odom[i] - omni->pre_odom[i]) * MAIN_LOOP_CYCLE;
#endif
  }
  convertGlobalToLocal(omni->global_odom_speed, omni->local_odom_speed, imu->yaw_rad);
#if defined(ORION07_LEGACY_POWER)
  const float vx = omni->local_odom_speed[0], vy = omni->local_odom_speed[1];
  omni->local_odom_speed[0] = 0.961265f * vx + 0.042784f * vy;
  omni->local_odom_speed[1] = 0.038979f * vx + 0.860249f * vy;
  convertLocalToGlobal(omni->local_odom_speed, omni->global_odom_speed, imu->yaw_rad);
  for (int i = 0; i < 2; i++) {
    omni->odom[i] += omni->global_odom_speed[i] / MAIN_LOOP_CYCLE;
  }
#endif
  omni->local_odom_speed[2] = (omni->travel_distance[0] - omni->travel_distance[3]) * MAIN_LOOP_CYCLE * 0.5 * 0.5;

  for (int i = 0; i < 3; i++) {
    enqueue(omni->local_speed_log[i], omni->local_odom_speed[i]);
    omni->local_odom_speed_mvf[i] = sumNewestN(omni->local_speed_log[i], SPEED_MOVING_AVERAGE_FILTER_BUF_SIZE) / SPEED_MOVING_AVERAGE_FILTER_BUF_SIZE;
  }
}

void inntegOdomUpdate(RobotCommandV2 * ai_cmd, omni_t * omni, integ_control_t * integ, connection_t * connection, imu_t * imu, system_t * sys)
{
  connection->ai_cmd_delta_time = sys->system_time_ms - connection->latest_ai_cmd_update_time;
  integ->latency_cycle = (ai_cmd->latency_time_ms + ai_cmd->elapsed_time_ms_since_last_vision + connection->ai_cmd_delta_time) / (1000 / MAIN_LOOP_CYCLE);
  for (int i = 0; i < 2; i++) {
    enqueue(integ->odom_log[i], omni->global_odom_speed[i]);
    integ->global_odom_vision_diff[i] = sumNewestN(integ->odom_log[i], integ->latency_cycle) / MAIN_LOOP_CYCLE;
    integ->vision_based_position[i] = ai_cmd->vision_global_pos[i] + integ->global_odom_vision_diff[i];
  }
}
