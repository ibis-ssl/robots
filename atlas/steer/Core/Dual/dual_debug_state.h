/* Atlasの端探索/AB位置制御にも用いる揮発状態。内部API番号と外部で許可する操作は別。 */
#ifndef DUAL_DEBUG_STATE_H
#define DUAL_DEBUG_STATE_H
#include "calibration_motion.h"
#ifndef DUAL_SEEK_WIDTH_DEG
#define DUAL_SEEK_WIDTH_DEG 0
#endif
#ifndef DUAL_SEEK_FIXED_MA
#define DUAL_SEEK_FIXED_MA 0
#endif
#ifndef DUAL_SEEK_TRIP_MA
#define DUAL_SEEK_TRIP_MA 1000
#endif
#if DUAL_SEEK_TRIP_MA != 1000 && !(DUAL_SEEK_TRIP_MA == 1800 && DUAL_SEEK_FIXED_MA == 1500)
#error Unsupported Atlas homing ADC cutoff
#endif
#if DUAL_SEEK_FIXED_MA && (!DUAL_SEEK_WIDTH_DEG || (DUAL_SEEK_FIXED_MA != 1500 && DUAL_SEEK_FIXED_MA != 1800))
#error Unsupported fixed Atlas homing current
#endif
#if DUAL_SEEK_WIDTH_DEG
#if DUAL_SEEK_WIDTH_DEG < 612 || DUAL_SEEK_WIDTH_DEG > 1068
#error Unsupported Atlas steering stroke
#endif
/* Stable detail codes for the read-only first-fault record. */
enum {
  SEEK_BAD_PHASE=1, SEEK_ADC_INVALID=2, SEEK_OVERCURRENT=3, SEEK_ADC_STALE=4,
  SEEK_ADC_GAP=5, SEEK_TIMEOUT=6, SEEK_AB_STEP=7, SEEK_SPAN=8, SEEK_TRAVEL=9,
  SEEK_TOTAL=10, SEEK_OVERSPEED=11, SEEK_SETTLING=12, SEEK_REVERSE=13,
  SEEK_CENTER_STALL=14, SEEK_MOVING_STALL=15, SEEK_BACKOFF_STALL=16,
  SEEK_INTERIOR=17, SEEK_RETRY_USED=18, SEEK_BUDGET=19, SEEK_WIDTH=20,
  SEEK_NO_PROGRESS=21, SEEK_CONTACT_LIMIT=22
};
typedef struct {
  uint32_t phase_start, progress_at, sequence, start_assist_at;
  int32_t previous[4], mark, min_count, max_count;
  float load, previous_speed, center_target, center_error;
  bool position_active;
  uint8_t failure, failure_phase;
  uint8_t phase, index, loaded_ticks, contacts, backed, resume_phase;
  bool running, sampled, near_center, retracing, start_assist, start_spent;
} dual_seek_t;
#endif
enum { DBG_NONE, DBG_RTT, DBG_CAN, DBG_ATLAS };
enum { DBG_IDLE, DBG_DUTY, DBG_INITIALISE, DBG_ANGLE, DBG_PAUSED };
enum { DBG_OK, DBG_BAD_COMMAND, DBG_BAD_STATE, DBG_BUSY, DBG_LIMIT, DBG_SENSOR, DBG_RANGE };
enum { DBG_INFO, DBG_OPEN, DBG_STOP_ALL, DBG_STOP_AXIS, DBG_CLOSE, DBG_PING,
       DBG_POLICY=6, DBG_AXIS=10, DBG_BOARD=11, DBG_CONFIG=20, DBG_SET_DUTY=21, DBG_INIT=22,
       DBG_SET_ANGLE=23, DBG_RESUME=24, DBG_LIVE_DUTY=25, DBG_LIVE_ANGLE=26, DBG_LIVE_CONFIG=27,
       DBG_INIT_BOTH=28, DBG_ANGLE_BOTH=29, DBG_INIT_CONFIG=30, DBG_RESET=31, DBG_ANGLE_CONFIG=32,
       DBG_SET_BOARD_ID=33, DBG_SET_POLARITY=36,
       DBG_STAGE_STEERING=37, DBG_APPLY_STEERING=38, DBG_READ_STEERING=39 };
typedef struct {
  calibration_motion_t motion;
#if DUAL_SEEK_WIDTH_DEG
  dual_seek_t seek;
#endif
  uint8_t mode, result;
  bool initialised;
  bool realtime;
  uint16_t current_ma, duration_ms;
  uint16_t init_current_ma, init_duty, angle_duty;
  uint32_t command_at, arrived_at;
  int32_t previous_count;
  float left, right, target, velocity, steering_integral;
  bool arriving;
} dual_debug_axis_t;
typedef struct {
  dual_debug_axis_t axis[2];
  uint8_t source, token;
  uint32_t nonce, lease_at;
} dual_debug_t;
#endif
