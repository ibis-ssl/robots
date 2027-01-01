/* Verify hard no-motor inhibition and normal hardware mapping against the real output code. */
#include "dual_diagnostics.h"
#include "dual_debug_control.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "dual_output_test_hal.h"
TIM_TypeDef test_tim1, test_tim15;
test_dac_t test_dac;
static dual_settings_t settings;
static uint32_t now;
uint32_t HAL_GetTick(void)
{
  return now;
}
const dual_settings_t * dualSettingsGet(void)
{
  return &settings;
}
int main(void)
{
  memset(&settings, 0, sizeof settings);
  settings.commissioned = 1;
  settings.enabled_mask = 3;
  settings.axis[0].motor_direction = settings.axis[1].motor_direction = 1;
  dual_control_t c = {0};
  c.mode = DUAL_NORMAL;
  c.axis[0].trial = c.axis[1].trial = (dual_trial_t){.state = TRIAL_RUNNING};
  c.axis[0].output = 0.5f;
  c.axis[1].output = -0.25f;
  c.axis[0].current_limit = 1;
  c.axis[1].current_limit = 2;
  /* Seed every hardware register with nonzero values, including preserved settings. */
  test_tim1.CCR1 = test_tim1.CCR2 = test_tim15.CCR1 = test_tim15.CCR2 = 8400;
  test_dac.DHR12R1 = test_dac.DHR12R2 = 4095;
  dualBoardOutput(&c);
#if DUAL_NO_MOTOR_TEST
  assert(test_tim1.CCR1 == 8400 && test_tim1.CCR2 == 8400 && test_tim15.CCR1 == 8400 && test_tim15.CCR2 == 8400);
  assert(!test_dac.DHR12R1 && !test_dac.DHR12R2);
  now = 100;
  c.mode = DUAL_MAINTENANCE;
  c.selected_axis = 1;
  c.calibration.state = 1;
  dualBoardOutput(&c);
  assert(test_tim15.CCR1 == 8400 && test_tim15.CCR2 == 8400 && !test_dac.DHR12R1);
#else
  assert(test_tim1.CCR1 == 0 && test_tim1.CCR2 == 0);
  assert(test_tim15.CCR1 == 0 && test_tim15.CCR2 == 0);
  now = 1;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1 == 0 && test_tim1.CCR2 == 0);
  now = 2;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1 == 4200 && test_tim1.CCR2 == 0);
  assert(test_tim15.CCR1 == 2100 && test_tim15.CCR2 == 0);
  assert(test_dac.DHR12R2 == 1861 && test_dac.DHR12R1 == 3722);
  c.axis[0].current_limit = c.axis[1].current_limit = 1.5f;
  dualBoardOutput(&c);
  assert(test_dac.DHR12R2 == 2792 && test_dac.DHR12R1 == 2792);
  c.axis[0].current_limit = c.axis[1].current_limit = 1.8f;
  dualBoardOutput(&c);
  assert(test_dac.DHR12R2 == 3350 && test_dac.DHR12R1 == 3350);
  c.axis[0].current_limit = 1;
  c.axis[1].current_limit = 2;
  for (unsigned count = 0; count < 8400; count++) {
    int m0_in1 = count >= test_tim1.CCR2, m0_in2 = count >= test_tim1.CCR1;
    int m1_in1 = count >= test_tim15.CCR1, m1_in2 = count >= test_tim15.CCR2;
    assert(m0_in1 - m0_in2 == (count < 4200 ? 1 : 0));
    assert(m1_in1 - m1_in2 == (count < 2100 ? -1 : 0));
    if (count >= 4200) assert(m0_in1 && m0_in2);
    if (count >= 2100) assert(m1_in1 && m1_in2);
  }
  dualBoardInitMotorDirection(0x0047001E, 0x54305015, 0x2030344E);
  dualBoardOutput(&c);
  assert(test_tim1.CCR1 == 0 && test_tim1.CCR2 == 4200);
  assert(test_tim15.CCR1 == 0 && test_tim15.CCR2 == 2100);
  assert(settings.axis[0].motor_direction == 1 && settings.axis[1].motor_direction == 1);
  dualBoardInitMotorDirection(0x00410037, 0x54305014, 0x2030344E);
  dualBoardOutput(&c);
  assert(test_tim1.CCR1 == 0 && test_tim1.CCR2 == 4200);
  assert(test_tim15.CCR1 == 0 && test_tim15.CCR2 == 2100);
  settings.axis[1].motor_direction = -1;
  dualBoardOutput(&c);
  assert(test_tim15.CCR1 == 2100 && test_tim15.CCR2 == 0);
  settings.axis[1].motor_direction = 1;
  dualBoardInitMotorDirection(0x0047001E, 0x54305015, 0x2030344F);
  now = 100;
  /* Sweep both directions at the diagnostic duties over the full 50 us period. */
  const float duties[] = {.1f, .15f, .2f, .8f};
  const unsigned widths[] = {840, 1260, 1680, 6720};
  for (unsigned k = 0; k < 4; k++) {
    for (int sign = -1; sign <= 1; sign += 2) {
      c.axis[0].output = c.axis[1].output = duties[k] * (float)sign;
      dualBoardOutput(&c);
      for (unsigned count = 0; count < 8400; count++) {
        int m0_in1 = count >= test_tim1.CCR2, m0_in2 = count >= test_tim1.CCR1;
        int m1_in1 = count >= test_tim15.CCR1, m1_in2 = count >= test_tim15.CCR2;
        int expected = count < widths[k] ? sign : 0;
        assert(m0_in1 - m0_in2 == expected && m1_in1 - m1_in2 == expected);
        if (count >= widths[k]) assert(m0_in1 && m0_in2 && m1_in1 && m1_in2);
      }
    }
  }
  /* Atlas角度制御だけは100%を最終PWM境界まで通す。 */
  c.gui.source=DBG_ATLAS;c.gui.lease_at=now;
  c.gui.axis[0].mode=c.gui.axis[1].mode=DBG_ANGLE;
  c.axis[0].output=1;c.axis[1].output=-1;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1==8400 && test_tim1.CCR2==0);
  assert(test_tim15.CCR1==8400 && test_tim15.CCR2==0);
  c.gui.source=0;c.gui.axis[0].mode=c.gui.axis[1].mode=DBG_IDLE;
  c.axis[0].output = .5f;
  c.axis[1].output = -.25f;
  c.mode = DUAL_FAULT;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1 == 8400 && test_tim1.CCR2 == 8400 && test_tim15.CCR1 == 8400 && test_tim15.CCR2 == 8400);
  assert(!test_dac.DHR12R1 && !test_dac.DHR12R2);
#endif
  settings.commissioned = settings.enabled_mask = 0;
  c.mode = DUAL_MAINTENANCE;
  c.debug_duty = c.service_open = true;
  c.selected_axis = 1;
  c.axis[1].duty_at = now;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1 == 8400 && test_tim1.CCR2 == 8400 && !test_dac.DHR12R2);
#if DUAL_NO_MOTOR_TEST
  assert(test_tim15.CCR1 == 8400 && test_tim15.CCR2 == 8400 && !test_dac.DHR12R1);
#else
  assert(test_tim15.CCR1 == 0 && test_tim15.CCR2 == 0);
  now += 2;
  dualBoardOutput(&c);
  assert(test_tim15.CCR1 == 2100 && test_tim15.CCR2 == 0 && test_dac.DHR12R1 == 3722);
  now = c.axis[1].duty_at + 100;
  dualBoardOutput(&c);
  assert(test_tim15.CCR1 == 8400 && test_tim15.CCR2 == 8400 && !test_dac.DHR12R1);
#endif
  /* Volatile range permission reaches only its selected axis and needs a fresh lease. */
  c.debug_duty=false; c.calibration.state=1; c.calibration.segmented=true;
  c.calibration.paused=false; c.service_open=true; c.selected_axis=0;
  c.axis[0].output=.1f; c.lease_at=now;
  c.axis[0].trial=(dual_trial_t){.at=now,.state=TRIAL_RUNNING};
  dualBoardOutput(&c);
#if !DUAL_NO_MOTOR_TEST
  assert(test_dac.DHR12R2==1861 && !test_dac.DHR12R1);
#endif
  c.calibration.paused=true;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1==8400 && test_tim1.CCR2==8400 && !test_dac.DHR12R2);
  c.calibration.paused=false; now=c.lease_at+500;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1==8400 && test_tim1.CCR2==8400 && !test_dac.DHR12R2);
  c.service_open=false;
  c.mode = DUAL_NORMAL;
  settings.commissioned = 1; settings.enabled_mask = 3;
  c.axis[0].trial.at=0;
  now = 3000;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1 == 8400 && test_tim1.CCR2 == 8400 && test_tim15.CCR1 == 8400 && test_tim15.CCR2 == 8400);
  assert(!test_dac.DHR12R1 && !test_dac.DHR12R2);
  /* Revoking a trial during wake must cancel the high/high pulse immediately. */
  now = 10000;
  c.mode = DUAL_NORMAL;
  c.axis[0].trial = c.axis[1].trial = (dual_trial_t){.at = now, .state = TRIAL_RUNNING};
  dualBoardOutput(&c);
  c.axis[0].trial.state = c.axis[1].trial.state = TRIAL_COOLING;
  now++;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1 == 8400 && test_tim1.CCR2 == 8400 && test_tim15.CCR1 == 8400 && test_tim15.CCR2 == 8400);
  assert(!test_dac.DHR12R1 && !test_dac.DHR12R2);
  now = 0;
  c.axis[0].trial.state = TRIAL_COOLING;
  c.axis[1].trial.state = TRIAL_ARMED;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1 == 8400 && test_tim1.CCR2 == 8400 && test_tim15.CCR1 == 8400 && test_tim15.CCR2 == 8400);
  assert(!test_dac.DHR12R1 && !test_dac.DHR12R2);
  /* Independent GUI permission bypasses saved commissioning, never the trial/fault gate. */
  memset(&c,0,sizeof c);settings.commissioned=settings.enabled_mask=0;
  now=20000;c.mode=DUAL_MAINTENANCE;c.gui.source=DBG_RTT;c.gui.lease_at=now;
  for(unsigned i=0;i<2;i++) {
    c.gui.axis[i].mode=DBG_DUTY;c.axis[i].output=.15f;c.axis[i].current_limit=.5f;
    c.axis[i].trial=(dual_trial_t){.at=now,.state=TRIAL_RUNNING};
  }
  dualBoardOutput(&c);now+=2;dualBoardOutput(&c);
#if !DUAL_NO_MOTOR_TEST
  assert(test_tim1.CCR1==1260 && test_tim15.CCR2==1260);
  assert(test_dac.DHR12R1==930 && test_dac.DHR12R2==930);
  c.gui.axis[0].mode=DBG_ANGLE;c.axis[0].output=0;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1==0 && test_tim1.CCR2==0); /* arrival brake */
  c.axis[0].trial.state=TRIAL_COOLING;
  dualBoardOutput(&c);
  assert(test_tim1.CCR1==8400 && test_tim1.CCR2==8400 && !test_dac.DHR12R2);
  assert(test_tim15.CCR2==1260 && test_dac.DHR12R1==930);
#endif
  now=c.gui.lease_at+100;dualBoardOutput(&c);
  assert(test_tim1.CCR1==8400 && test_tim1.CCR2==8400 && test_tim15.CCR1==8400 && test_tim15.CCR2==8400);
  assert(!test_dac.DHR12R1 && !test_dac.DHR12R2);
  c.gui.lease_at=now;c.gui.axis[0].mode=DBG_DUTY;
  c.axis[0].trial=(dual_trial_t){.at=now-4000,.state=TRIAL_RUNNING,.continuous=true};
  c.axis[0].output=.15f;dualBoardOutput(&c);
#if !DUAL_NO_MOTOR_TEST
  assert(test_dac.DHR12R2==930);
#else
  assert(!test_dac.DHR12R2 && test_tim1.CCR1==8400 && test_tim1.CCR2==8400);
#endif
  c.axis[0].trial.continuous=false;dualBoardOutput(&c);
  assert(!test_dac.DHR12R2 && test_tim1.CCR1==8400 && test_tim1.CCR2==8400);
  printf("diagnostics: actual PWM/DAC boundary passed (NO_MOTOR=%d)\n", DUAL_NO_MOTOR_TEST);
}
