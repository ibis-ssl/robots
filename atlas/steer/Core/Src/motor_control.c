/**
 * @file motor_control.c
 * @brief Runs the 1kHz motor angle PID control loop and exposes its state.
 */
#include "motor_control.h"

#include "device_settings.h"
#include "main.h"
#include "tim.h"
#include "steering_config.h"

#define STEERING_TARGET_ANGLE_0_RAD (0.0f)
#define STEERING_TARGET_ANGLE_180_RAD (3.14159265358979323846f)
#define STEERING_TARGET_ANGLE_MINUS_180_RAD (-3.14159265358979323846f)

static int32_t reference_count;
static float reference_angle, rad_per_count, integral;
static volatile bool motor_control_enabled = false;
static volatile int32_t motor_control_encoder_count = 0;
static volatile float motor_control_output_angle_rad = STEERING_TARGET_ANGLE_0_RAD;
static volatile float motor_control_target_angle_rad = STEERING_TARGET_ANGLE_0_RAD;
static volatile float motor_control_duty = 0.0f;
static float motor_control_previous_output_angle_rad = STEERING_TARGET_ANGLE_0_RAD;

static float motorControlPidUpdate(float target_angle_rad, float output_angle_rad)
{
  const float error = target_angle_rad - output_angle_rad;
  const float derivative = (output_angle_rad - motor_control_previous_output_angle_rad) / STEERING_PID_PERIOD_S;
  const float candidate = integral + STEERING_PID_KI * error * STEERING_PID_PERIOD_S;
  const float duty = (STEERING_PID_KP * error) + candidate - (STEERING_PID_KD * derivative);
  if ((duty <= 1.0f && duty >= -1.0f) || (duty > 1.0f && error < 0) || (duty < -1.0f && error > 0)) integral = candidate;

  motor_control_previous_output_angle_rad = output_angle_rad;
  if (duty > 1.0f) {
    return 1.0f;
  }
  if (duty < -1.0f) {
    return -1.0f;
  }
  return duty;
}

void motorControlInit(void)
{
  const int32_t encoder_count = motorEncoderGetCount();
  reference_count = encoder_count;
  reference_angle = 0;
  integral = 0;
  rad_per_count = -STEERING_TWO_PI_RAD / deviceSettingsGet()->counts_per_turn;
  const float output_angle_rad = 0;

  motor_control_enabled = false;
  motor_control_encoder_count = encoder_count;
  motor_control_output_angle_rad = output_angle_rad;
  motor_control_target_angle_rad = STEERING_TARGET_ANGLE_0_RAD;
  motor_control_duty = 0.0f;
  motor_control_previous_output_angle_rad = output_angle_rad;
}

void motorControlSetReference(int32_t count, float angle_rad)
{
  reference_count = count;
  reference_angle = angle_rad;
  integral = 0;
  motor_control_output_angle_rad = motorControlGetOutputAngleRad();
  motor_control_previous_output_angle_rad = motor_control_output_angle_rad;
}

void motorControlStart(void)
{
  integral = 0;
  motor_control_previous_output_angle_rad = motorControlGetOutputAngleRad();
  motor_control_enabled = true;
}

void motorControlStop(void)
{
  const uint32_t primask = __get_PRIMASK();

  __disable_irq();
  motor_control_enabled = false;
  motor_control_duty = 0.0f;
  motorPwmCoast();
  if (primask == 0U) {
    __set_PRIMASK(primask);
  }
}

void motorControlUpdate1kHz(void)
{
  int32_t encoder_count;
  float output_angle_rad;
  float duty;

  if (!motor_control_enabled) {
    return;
  }

  encoder_count = motorEncoderGetCount();
  output_angle_rad = motorControlGetOutputAngleRad();
  duty = motorControlPidUpdate(motor_control_target_angle_rad, output_angle_rad);
  motorPwmSetDutyNormalized(duty);

  motor_control_encoder_count = encoder_count;
  motor_control_output_angle_rad = output_angle_rad;
  motor_control_duty = duty;
}

bool motorControlSetTarget(float target_angle_rad)
{
  if (!(target_angle_rad >= -STEERING_ANGLE_LIMIT_RAD && target_angle_rad <= STEERING_ANGLE_LIMIT_RAD)) {
    return false;
  }
  const uint32_t primask = __get_PRIMASK();
  __disable_irq();
  if (motor_control_target_angle_rad != target_angle_rad) {
    motor_control_target_angle_rad = target_angle_rad;
    motor_control_previous_output_angle_rad = motor_control_output_angle_rad;
  }
  if (primask == 0U) {
    __set_PRIMASK(primask);
  }
  return true;
}

float motorControlToggleTarget(void)
{
  const uint32_t primask = __get_PRIMASK();
  float target_angle_rad;

  __disable_irq();
  if (motor_control_target_angle_rad == STEERING_TARGET_ANGLE_180_RAD) {
    target_angle_rad = STEERING_TARGET_ANGLE_MINUS_180_RAD;
  } else {
    target_angle_rad = STEERING_TARGET_ANGLE_180_RAD;
  }
  motor_control_target_angle_rad = target_angle_rad;
  motor_control_previous_output_angle_rad = motor_control_output_angle_rad;
  if (primask == 0U) {
    __set_PRIMASK(primask);
  }
  return target_angle_rad;
}

int32_t motorControlGetEncoderCount(void)
{
  return motorEncoderGetCount();
}

float motorControlAngleFromCount(int32_t count)
{
  return reference_angle + (float)(int32_t)((uint32_t)count - (uint32_t)reference_count) * rad_per_count;
}
float motorControlGetOutputAngleRad(void)
{
  return motorControlAngleFromCount(motorEncoderGetCount());
}

float motorControlGetTargetAngleRad(void)
{
  return motor_control_target_angle_rad;
}

float motorControlGetDuty(void)
{
  return motor_control_duty;
}

void motorControlGetGains(float * kp, float * ki, float * kd)
{
  *kp = STEERING_PID_KP;
  *ki = STEERING_PID_KI;
  *kd = STEERING_PID_KD;
}
