/* Fixed V4 output boundary: trial inhibition, DRV8231A brake wakeup and DAC current limits. */
#ifdef DUAL_OUTPUT_HOST_TEST
#include "dual_output_test_hal.h"
#else
#include "dual_board.h"
#endif
#include "dual_debug_control.h"

#include "dual_build_config.h"
#include "dual_pwm_config.h"
int16_t dual_observed_duty[2];
static uint32_t wake_at[2];
static bool waking[2];
static int32_t wiring_direction = 1;

void dualBoardInitMotorDirection(uint32_t uid0, uint32_t uid1, uint32_t uid2)
{
  /* 対象の2台は両軸の正DutyでABカウントが増える。基板IDは変更可能なのでUIDで配線を識別する。 */
  bool reversed = (uid0 == 0x0047001EU && uid1 == 0x54305015U) ||
                  (uid0 == 0x00410037U && uid1 == 0x54305014U);
  wiring_direction = reversed && uid2 == 0x2030344EU ? -1 : 1;
}

void dualBoardOutput(const dual_control_t * c)
{
  const dual_settings_t * s = dualSettingsGet();
  uint32_t now = HAL_GetTick();
  for (unsigned i = 0; i < 2; i++) {
    float output = c->axis[i].output;
    float limit=c->gui.source==DBG_ATLAS && c->gui.axis[i].mode==DBG_ANGLE ? 1.0f : 0.8f;
    int32_t duty = output >= -limit && output <= limit ? (int32_t)(output * (float)DUAL_PWM_PERIOD_COUNTS) * s->axis[i].motor_direction * wiring_direction : 0;
    float current = c->axis[i].current_limit;
    if (current > DUAL_TRIAL_CURRENT_A) current = DUAL_TRIAL_CURRENT_A;
    bool debug = c->mode == DUAL_MAINTENANCE && c->service_open && c->debug_duty && c->selected_axis == i && !c->error && now - c->axis[i].duty_at < 100;
    bool allow = c->mode == DUAL_NORMAL || (c->mode == DUAL_MAINTENANCE && !c->calibration.segmented && c->selected_axis == i && calibrationMotionActive(&c->calibration));
    bool range = c->mode==DUAL_MAINTENANCE && c->service_open && c->selected_axis==i && c->calibration.segmented && calibrationMotionActive(&c->calibration) && now-c->lease_at<500 && output>=-0.2f && output<=0.2f;
    allow = !c->error && current > 0 && dualTrialOutputAllowed(&c->axis[i].trial, now) &&
            (dualDebugAllowed(c,i,now) || debug || range || allow);
    if (DUAL_NO_MOTOR_TEST || !allow || c->axis[i].current_limit <= 0) duty = 0;
    if (duty && !waking[i]) {
      waking[i] = true;
      wake_at[i] = now;
    }
    /* IN1=IN2=high wakes without applying differential motor voltage.
       A 2 ms HAL interval guarantees >1 ms even at the tick boundary, exceeding
       datasheet tWAKE=250 us. Short PWM pulses alone do not guarantee wakeup.
       The brake interval consumes the existing trial budget; stop always wins. */
    if (!duty) waking[i] = false;
    bool brake_wake = (duty && now - wake_at[i] < 2) || (allow && !duty && dualDebugBrake(c,i,now));
    if (brake_wake) duty = 0;
    dual_observed_duty[i] = duty ? (int16_t)(output*1000.0f) : 0;
    uint32_t ccr1 = DUAL_PWM_PERIOD_COUNTS, ccr2 = DUAL_PWM_PERIOD_COUNTS; /* PWM2: stopped pins are both low. */
    if (brake_wake) {
      ccr1 = ccr2 = 0; /* high/high, differential motor voltage is zero */
    } else if (duty) {
      /* Keep one IN high and PWM the other low. The active interval has the
         same sign as before; the remaining interval is high/high slow decay. */
      ccr1 = i ? (duty < 0 ? (uint32_t)-duty : 0) : (duty > 0 ? (uint32_t)duty : 0);
      ccr2 = i ? (duty > 0 ? (uint32_t)duty : 0) : (duty < 0 ? (uint32_t)-duty : 0);
    }
    TIM_TypeDef * t = i ? TIM15 : TIM1;
    /* Update both preloaded CCRs atomically with respect to PWM update events. */
    t->CR1 |= TIM_CR1_UDIS;
    t->CCR1 = ccr1;
    t->CCR2 = ccr2;
    t->CR1 &= ~TIM_CR1_UDIS;
    uint32_t code = !DUAL_NO_MOTOR_TEST && allow ? (uint32_t)(current * (1.5f * 4095.0f / 3.3f)) : 0;
    if (i)
      DAC1->DHR12R1 = code;
    else
      DAC1->DHR12R2 = code;
  }
}
