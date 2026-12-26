/* HAL非依存の自動校正運動、端探索と往復経路の状態管理。 */
#ifndef CALIBRATION_MOTION_H
#define CALIBRATION_MOTION_H
#define CALIBRATION_TRIAL_DUTY_PERMILLE 150U
#define CALIBRATION_RANGE_MAX_DEG 1080.0f
#define CALIBRATION_TOTAL_MAX_DEG 2700.0f
#include <stdbool.h>
#include <stdint.h>
typedef struct {
  uint8_t state, reason, stalled;
  uint32_t started, phase_at, window_at, settled_at, travel;
  int32_t count, first, second, origin, previous, neutral_sample_count;
  float neutral, counts_per_turn;
  uint16_t neutral_raw;
  bool settling, segmented, paused;
  uint8_t pause_reason;
  uint16_t duty_limit;
  uint32_t last_tick, active_ms, phase_ms, total_travel, travel_limit;
} calibration_motion_t;
bool calibrationMotionInProgress(const calibration_motion_t * c);
void calibrationMotionPause(calibration_motion_t * c, uint8_t reason);
bool calibrationMotionResume(calibration_motion_t * c, uint32_t now);
bool calibrationMotionActive(const calibration_motion_t * c);
bool calibrationMotionStart(calibration_motion_t * c, bool lut, uint32_t now, int32_t count, float counts_per_turn);
void calibrationMotionAbort(calibration_motion_t * c, uint8_t reason);
int32_t calibrationMotionTick(calibration_motion_t * c, uint32_t now, int32_t count, uint16_t raw);
#endif
