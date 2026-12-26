/* Check thermal trial limits against real control admission, timeout, reset and shared-stop paths. */
#include "dual_control.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
static dual_settings_t s;
static dual_control_t c;
static dual_input_t in[2];
static void tick(uint32_t now)
{
  in[0].magnetic_valid = in[1].magnetic_valid = true;
  in[0].magnetic_at = in[1].magnetic_at = now;
  c.timing_valid = false;
  dualControlTick(&c, &s, in, now, now * 1000);
}
int main(void)
{
  dualSettingsDefaults(&s);
  s.commissioned = 1; s.enabled_mask = 3;
  s.axis[0].current_limit = s.axis[1].current_limit = 2;
  uint32_t base = UINT32_MAX - 10000U;
  dualControlInit(&c, &s, base);
  assert(c.axis[0].current_limit == 1.0f && c.axis[1].current_limit == 1.0f);
  assert(dualTrialCoolRemaining(&c.axis[0].trial,base)==0);
  uint32_t start = base + 30000U;
  tick(start);
  assert(c.axis[0].trial.state == TRIAL_READY && !c.axis[0].output);
  assert(!dualControlCommand(&c, &s, 0, CMD_DUTY, .1f, start, start));
  assert(dualControlArm(&c, 0, start));
  assert(!dualControlArm(&c, 0, start));
  assert(!dualControlCommand(&c, &s, 0, CMD_CURRENT, 2.001f, start, start));
  assert(dualControlCommand(&c, &s, 0, CMD_CURRENT, 1.0f, start, start));
  /* Continue transmitting and insert a short zero command: the 3 s origin cannot move. */
  for (unsigned dt = 0; dt <= 3000; dt++) {
    uint32_t now = start + dt;
    if (dt % 20 == 0 && dt < 3000)
      assert(dualControlCommand(&c, &s, 0, CMD_DUTY, dt >= 1000 && dt < 1100 ? 0 : .1f, now, now));
    tick(now);
    if (dt < 3000) {
      assert(c.axis[0].trial.at == start && c.axis[0].trial.state == TRIAL_RUNNING);
      assert(c.axis[1].output == 0);
    }
  }
  uint32_t stopped = start + 3000;
  assert(!c.axis[0].output && c.axis[0].trial.state == TRIAL_COOLING && c.axis[0].trial.reason == TRIAL_LIMIT);
  assert(!dualControlCommand(&c, &s, 0, CMD_DUTY, .1f, stopped, stopped));
  assert(dualControlArm(&c, 0, stopped));
  assert(c.axis[0].output==0); /* Admission alone never replays motion. */
  dualControlStop(&c,&s,stopped);
  uint32_t ready = stopped + 30000;
  tick(ready);
  assert(!c.axis[0].output && !dualTrialAdmitted(&c.axis[0].trial, ready));
  assert(dualControlArm(&c, 0, ready));
  assert(dualControlCommand(&c, &s, 0, CMD_DUTY, .1f, ready, ready));
  tick(ready);
  dualControlStop(&c, &s, ready + 10);
  assert(dualTrialCoolRemaining(&c.axis[0].trial, ready + 11) == 0);
  /* Service entry and re-selection does not impose cooldown. */
  assert(dualControlService(&c, &s, true, ready + 20));
  assert(dualControlSelect(&c, 0));
  assert(dualControlArm(&c, 0, ready + 20));
  assert(!dualControlArm(&c, 1, ready + 20));
  assert(dualControlSelect(&c, 1));
  assert(dualControlArm(&c, 1, ready + 20));
  assert(!dualControlDebugDuty(&c, 0, .1f, .5f, ready + 20, in)); /* wrong selection */
  dualControlStop(&c, &s, ready + 30);
  /* Reset is ready immediately but requires an explicit new arm. */
  dualControlInit(&c, &s, ready + 50);
  tick(ready + 30049);
  assert(dualControlArm(&c, 0, ready + 30049));
  dualControlStop(&c,&s,ready+30049);
  tick(ready + 30050);
  assert(dualControlArm(&c, 0, ready + 30050));
  tick(ready + 30550);
  assert(c.axis[0].trial.state == TRIAL_READY && c.axis[0].trial.reason == TRIAL_ARM_EXPIRED);
  /* Home/calibration output must also be armed; calibration cannot refresh the trial origin. */
  uint32_t cal = ready + 31000;
  assert(dualControlService(&c, &s, true, cal));
  assert(dualControlSelect(&c, 1));
  tick(cal);
  assert(!dualControlCalibrate(&c, &s, false, cal, in));
  assert(dualControlArm(&c, 1, cal));
  assert(dualControlCalibrate(&c, &s, false, cal, in));
  for (unsigned dt = 0; dt <= 3102; dt++) {
    c.lease_at = cal + dt;
    in[1].count = -(int32_t)(dt * 20); /* motion prevents an incidental stall transition */
    tick(cal + dt);
  }
  assert(c.axis[1].trial.state == TRIAL_READY && c.axis[1].trial.reason == TRIAL_LIMIT);
  assert(!c.axis[1].output && !calibrationMotionActive(&c.calibration));
  /* Segmented commissioning does not need normal enable and cannot auto-resume. */
  dualSettingsDefaults(&s); dualControlInit(&c,&s,0);
  uint32_t t=30000; tick(t);
  assert(dualControlService(&c,&s,true,t)); assert(dualControlSelect(&c,0));
  assert(dualControlRangeTrial(&c,&s,0,0,t,in));
  for(unsigned dt=1;dt<=3102;dt++) {
    c.lease_at=t+dt; in[0].count=-(int32_t)(dt*20); tick(t+dt);
    assert(c.axis[1].output==0);
  }
  assert(c.calibration.paused && c.calibration.pause_reason==2);
  assert(c.axis[0].trial.state==TRIAL_READY && !c.axis[0].output);
  assert(!dualControlSelect(&c,1));
  assert(dualTrialCoolRemaining(&c.axis[0].trial,t+3102)==0);
  c.lease_at=t+3103; tick(t+3103);
  uint32_t active=c.calibration.active_ms, travel=c.calibration.total_travel;
  t+=33102; c.lease_at=t; tick(t);
  assert(!c.axis[0].output && c.calibration.paused);
  assert(c.calibration.active_ms==active && c.calibration.total_travel==travel);
  assert(dualControlRangeTrial(&c,&s,0,1,t,in));
  c.lease_at=t+102; tick(t+102); tick(t+103);
  assert(c.axis[0].output==.15f && c.axis[1].output==0);
  assert(c.calibration.active_ms>active && c.calibration.total_travel==travel);
  assert(dualControlRangeTrial(&c,&s,0,2,t+104,in));
  assert(c.calibration.paused && !c.axis[0].output);
  dualControlStop(&c,&s,t+105);
  assert(!calibrationMotionInProgress(&c.calibration));
  assert(!dualControlRangeTrial(&c,&s,0,1,t+40000,in));
  /* LUT is a separate explicit operation after range completion and full cooling. */
  dualControlInit(&c,&s,0);t=30000;tick(t);
  assert(dualControlService(&c,&s,true,t));assert(dualControlSelect(&c,0));
  assert(!dualControlRangeTrial(&c,&s,0,3,t,in));
  c.calibration.state=4;c.calibration.segmented=true;c.calibration.counts_per_turn=387286;
  c.calibration.first=-800000;c.calibration.second=0;c.calibration.neutral=400000;
  c.calibration.active_ms=10000;c.calibration.total_travel=2000000;
  assert(dualControlRangeTrial(&c,&s,0,3,t,in));
  assert(c.calibration.state==5 && c.calibration.duty_limit==150);
  assert(!c.calibration.active_ms && !c.calibration.total_travel);
  for(unsigned dt=1;dt<=3002;dt++) { c.lease_at=t+dt;in[0].count=-(int32_t)(dt*20);tick(t+dt); }
  assert(c.calibration.paused && c.calibration.state==5 && c.axis[0].output==0);
  dualControlStop(&c,&s,t+3010);
  assert(!dualControlRangeTrial(&c,&s,0,1,t+40000,in));
  assert(!dualControlRangeTrial(&c,&s,0,3,t+40000,in));
  puts("trial: 2 A admission, no FW cooldown, timing wrap, explicit arm, 3 s refresh/zero, calibration, stop and reset passed");
}
