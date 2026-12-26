/* 個体の可動幅+20度（未測定760度）/5秒を上限に探索し、機械端から中立へ戻す。 */
#include "startup_sequence.h"

#include "device_settings.h"
#include "tim.h"
#include "steering_config.h"
enum { SETTLE, SEARCH, BACKOFF_WAIT, BACKOFF, FINAL_WAIT, DONE, FAILED };
static uint8_t phase, stalled;
static uint16_t reason;
static uint32_t started, window_at;
static int32_t origin, previous, endpoint;
static uint32_t search_limit, return_distance;
static bool found;
static int32_t delta(int32_t a, int32_t b)
{
  return (int32_t)((uint32_t)a - (uint32_t)b);
}
static uint32_t distance(int32_t a, int32_t b)
{
  int32_t d = delta(a, b);
  return d < 0 ? 0U - (uint32_t)d : (uint32_t)d;
}
void startupSequenceStart(uint32_t now)
{
  phase = SETTLE;
  started = now;
  stalled = 0;
  reason = 0;
  found = false;
  const device_settings_t * settings = deviceSettingsGet();
  float c = settings->counts_per_turn;
  float search_turns = settings->range_measured ?
      (settings->right_end_rad - settings->left_end_rad + STEERING_SEARCH_MARGIN_RAD) / STEERING_TWO_PI_RAD : STEERING_SEARCH_TURNS;
  search_limit = (uint32_t)(c * search_turns + 0.999f);
  return_distance = (uint32_t)(c * (deviceSettingsGet()->range_measured ? deviceSettingsGet()->right_end_rad / STEERING_TWO_PI_RAD : STEERING_ENDPOINT_TURNS) + 0.5f);
  motorPwmCoast();
}
void startupSequenceCancel(void)
{
  phase = DONE;
  motorPwmCoast();
}
bool startupSequenceReferenceFound(void)
{
  return found;
}
int32_t startupSequenceReferenceCount(void)
{
  return endpoint;
}
uint16_t startupSequenceDetail(void)
{
  if (phase == FAILED) return reason;
  static const uint8_t details[] = {1, 2, 3, 4, 4, 0, 0};
  return details[phase];
}
homing_result_t startupSequenceTick(uint32_t now)
{
  int32_t count = motorEncoderGetCount();
  switch (phase) {
    case SETTLE:
      if (now - started >= STEERING_SETTLE_MS) {
        origin = previous = count;
        started = window_at = now;
        phase = SEARCH;
        motorPwmSetDutyPermille(STEERING_SEARCH_DUTY_PERMILLE);
      }
      break;
    case SEARCH:
      if (distance(count, origin) >= search_limit) {
        reason = 1;
        phase = FAILED;
        break;
      }
      if (now - started >= STEERING_SEARCH_TIMEOUT_MS) {
        reason = 2;
        phase = FAILED;
        break;
      }
      if (now - window_at >= STEERING_STALL_WINDOW_MS) {
        stalled = (now - started >= STEERING_STALL_GRACE_MS && distance(count, previous) <= STEERING_STALL_MAX_COUNTS) ? stalled + 1 : 0;
        previous = count;
        window_at = now;
        if (stalled >= STEERING_STALL_WINDOWS) {
          motorPwmCoast();
          endpoint = count;
          found = true;
          started = now;
          phase = BACKOFF_WAIT;
        }
      }
      break;
    case BACKOFF_WAIT:
      if (now - started >= STEERING_SETTLE_MS) {
        motorPwmSetDutyPermille(-STEERING_SEARCH_DUTY_PERMILLE);
        started = now;
        phase = BACKOFF;
      }
      break;
    case BACKOFF:
      if (delta(count, endpoint) >= (int32_t)return_distance) {
        motorPwmCoast();
        started = now;
        phase = FINAL_WAIT;
      } else if (now - started >= STEERING_RETURN_TIMEOUT_MS) {
        reason = 3;
        phase = FAILED;
      }
      break;
    case FINAL_WAIT:
      if (now - started >= STEERING_SETTLE_MS) phase = DONE;
      break;
    default:
      break;
  }
  if (phase == FAILED) {
    motorPwmCoast();
    return HOMING_FAILED;
  }
  return phase == DONE ? HOMING_DONE : HOMING_BUSY;
}
