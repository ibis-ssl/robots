/* モーター軸rpmから加速方向のPWM上限を算出する。HAL非依存、1 kHz用。 */
#ifndef MOTOR_SPEED_LIMIT_H
#define MOTOR_SPEED_LIMIT_H
#include <stdint.h>
#include "steering_config.h"

static inline float motorSpeedRpm(int32_t delta, uint32_t elapsed_ms)
{
  return elapsed_ms ? (float)delta * (60000.0f / MOTOR_ENCODER_COUNTS_PER_TURN) / (float)elapsed_ms : 0.0f;
}

static inline int32_t motorSpeedLimitedDuty(int32_t requested, float rpm, int32_t max_duty)
{
  /* 正dutyでcountは減少する。回転と逆向きのトルクは減速用に維持する。 */
  if (!((requested > 0 && rpm < 0) || (requested < 0 && rpm > 0))) return requested;
  float speed = rpm < 0 ? -rpm : rpm;
  if (speed <= MOTOR_SPEED_TAPER_RPM) return requested;
  if (speed >= MOTOR_SPEED_LIMIT_RPM) return 0;
  int32_t cap = (int32_t)((float)max_duty * (MOTOR_SPEED_LIMIT_RPM-speed) /
                          (MOTOR_SPEED_LIMIT_RPM-MOTOR_SPEED_TAPER_RPM));
  if (requested > cap) return cap;
  if (requested < -cap) return -cap;
  return requested;
}
#endif
