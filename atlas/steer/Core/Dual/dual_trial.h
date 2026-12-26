/* Per-axis permit: up to 2 A; timed/test 3 s, cooldown enforced by AI CLI, live users run until stopped. */
#ifndef DUAL_TRIAL_H
#define DUAL_TRIAL_H
#include <stdbool.h>
#include <stdint.h>
#define DUAL_DEFAULT_CURRENT_A 1.0f
#define DUAL_DEFAULT_CURRENT_MA 1000U
#define DUAL_TRIAL_CURRENT_A 2.0f
#define DUAL_TRIAL_CURRENT_MA 2000U
#define DUAL_TRIAL_RUN_MS 3000U
#define DUAL_TRIAL_ARM_MS 500U
enum { TRIAL_COOLING, TRIAL_READY, TRIAL_ARMED, TRIAL_RUNNING };
enum { TRIAL_BOOT, TRIAL_NONE, TRIAL_STOP, TRIAL_LIMIT, TRIAL_FAULT, TRIAL_ARM_EXPIRED };
typedef struct {
  uint32_t at;
  uint8_t state, reason;
  bool allow_continuous;
  bool continuous;
} dual_trial_t;
static inline uint32_t dualTrialCoolRemaining(const dual_trial_t * t, uint32_t now)
{
  (void)t; (void)now;
  return 0; /* Kept as a zero-valued telemetry field for existing clients. */
}
static inline uint32_t dualTrialRunRemaining(const dual_trial_t * t, uint32_t now)
{
  if(t->continuous)return 0;
  if (t->state == TRIAL_READY || t->state == TRIAL_ARMED) return DUAL_TRIAL_RUN_MS;
  uint32_t age = now - t->at;
  return t->state == TRIAL_RUNNING && age < DUAL_TRIAL_RUN_MS ? DUAL_TRIAL_RUN_MS - age : 0;
}
static inline bool dualTrialAdmitted(const dual_trial_t * t, uint32_t now)
{
  return (t->state == TRIAL_ARMED && now - t->at < DUAL_TRIAL_ARM_MS) ||
         (t->state == TRIAL_RUNNING && (t->continuous || now - t->at < DUAL_TRIAL_RUN_MS));
}
static inline bool dualTrialOutputAllowed(const dual_trial_t * t, uint32_t now)
{
  return t->state == TRIAL_RUNNING && (t->continuous || now - t->at < DUAL_TRIAL_RUN_MS);
}
static inline void dualTrialFinish(dual_trial_t * t, uint32_t now, uint8_t reason)
{
  if (t->state == TRIAL_RUNNING) {
    t->state = TRIAL_COOLING;
    t->at = now;
    t->reason = reason;
  } else if (t->state == TRIAL_ARMED) {
    t->state = TRIAL_READY; /* No physical output was requested. */
    t->reason = reason;
  }
  t->continuous=false;
}
static inline bool dualTrialPoll(dual_trial_t * t, uint32_t now)
{
  if (t->state == TRIAL_COOLING && !dualTrialCoolRemaining(t, now)) t->state = TRIAL_READY;
  if (t->state == TRIAL_ARMED && now - t->at >= DUAL_TRIAL_ARM_MS)
    dualTrialFinish(t, now, TRIAL_ARM_EXPIRED);
  if (t->state == TRIAL_RUNNING && !t->continuous && now - t->at >= DUAL_TRIAL_RUN_MS) {
    dualTrialFinish(t, now, TRIAL_LIMIT);
    return true;
  }
  return false;
}
static inline bool dualTrialArm(dual_trial_t * t, uint32_t now)
{
  (void)dualTrialPoll(t, now);
  if (t->state != TRIAL_READY) return false;
  t->state = TRIAL_ARMED;
  t->continuous=false;
  t->reason = TRIAL_NONE;
  t->at = now;
  return true;
}
#endif
