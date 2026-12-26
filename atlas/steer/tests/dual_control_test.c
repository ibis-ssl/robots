/* Exercise independent deadlines, shared stops, calibration lease, wrap and V3 record validation. */
#include "dual_control.h"

#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
static dual_settings_t s;
static dual_control_t c;
static dual_input_t in[2];
static void init(void)
{
  dualSettingsDefaults(&s);
  s.commissioned = 1;
  s.enabled_mask = 3;
  s.axis[0].current_limit = s.axis[1].current_limit = 0.5f;
  memset(in, 0, sizeof in);
  in[0].magnetic_valid = in[1].magnetic_valid = true;
  dualControlInit(&c, &s, 0);
  /* Legacy control cases start after the boot cooldown; trial timing is tested separately. */
  for (unsigned i = 0; i < 2; i++) {
    c.axis[i].trial.state = TRIAL_READY;
    assert(dualControlArm(&c, i, 0));
  }
}
static void tick(unsigned ms)
{
  in[0].magnetic_at = in[1].magnetic_at = ms;
  c.timing_valid = false;
  dualControlTick(&c, &s, in, ms, ms * 1000);
}
int main(void)
{
  init();
  s.commissioned = 0; s.enabled_mask = 0;
  dualControlInit(&c, &s, 0);
  c.axis[1].trial.state = TRIAL_READY;
  assert(!dualControlDebugDuty(&c, 1, 0.1f, 0.2f, 0, in));
  assert(dualControlService(&c, &s, true, 0));
  assert(dualControlSelect(&c, 1));
  assert(dualControlArm(&c, 1, 0));
  assert(!dualControlDebugDuty(&c, 0, 0.1f, 0.2f, 0, in));
  assert(!dualControlDebugDuty(&c, 1, NAN, 0.2f, 0, in));
  assert(!dualControlDebugDuty(&c, 1, 0.81f, 0.2f, 0, in));
  assert(!dualControlDebugDuty(&c, 1, 0.1f, 0, 0, in));
  assert(!dualControlDebugDuty(&c, 1, 0.1f, 2.01f, 0, in));
  assert(!dualControlDebugDuty(&c, 1, 0.1f, 0.2f, 20, in));
  assert(dualControlDebugDuty(&c, 1, -0.1f, 0.2f, 0, in));
  tick(99);
  assert(c.axis[1].output == -0.1f && !c.axis[0].output);
  assert(!dualControlSelect(&c, 0));
  assert(!dualControlCalibrate(&c, &s, false, 99, in));
  c.lease_at = 99; /* Heartbeats alone must not keep a stale duty alive. */
  tick(100);
  assert(!c.debug_duty && !c.service_open && !c.axis[0].output && !c.axis[1].output);
  assert(c.axis[1].current_limit == DUAL_DEFAULT_CURRENT_A);
  assert(!dualControlDebugDuty(&c, 1, -0.1f, 0.2f, 100, in));
  init();
  in[0].magnetic_at = in[1].magnetic_at = 100;
  assert(dualControlService(&c, &s, true, 100));
  assert(dualControlSelect(&c, 1));
  assert(dualControlArm(&c, 1, 100));
  assert(dualControlDebugDuty(&c, 1, 0.2f, 0.2f, 100, in));
  tick(101);
  in[1].magnetic_valid = false;
  c.timing_valid = false;
  dualControlTick(&c, &s, in, 102, 102000);
  assert(c.error == DUAL_ERR_SENSOR && !c.axis[1].output);
  assert(!dualControlDebugDuty(&c, 1, 0.1f, 0.2f, 102, in));
  init();
  assert(dualControlService(&c, &s, true, 0));
  assert(dualControlArm(&c, 0, 0));
  assert(dualControlDebugDuty(&c, 0, 0.2f, 0.1f, 0, in));
  tick(1);
  dualControlTick(&c, &s, in, 3, 3000);
  assert(c.error == DUAL_ERR_DELAY && !c.axis[0].output);
  init();
  assert(dualControlCommand(&c, &s, 0, CMD_DUTY, 0.3f, 0, 0));
  assert(dualControlCommand(&c, &s, 1, CMD_DUTY, -0.2f, 50, 50));
  tick(99);
  assert(c.axis[0].output == 0.3f && c.axis[1].output == -0.2f);
  tick(100);
  assert(c.axis[0].output == 0 && c.axis[1].output == -0.2f);
  tick(150);
  assert(c.axis[1].output == 0);
  assert(!dualControlCommand(&c, &s, 2, CMD_DUTY, 1, 150, 150));
  assert(!dualControlCommand(&c, &s, 0, CMD_DUTY, NAN, 150, 150));
  init();
  c.axis[0].reference_valid = true;
  assert(dualControlCommand(&c, &s, 0, CMD_DUTY, 0, 0, 0));
  assert(dualControlCommand(&c, &s, 0, CMD_ANGLE, 0.1f, 50, 50));
  tick(99);
  assert(c.axis[0].mode == AXIS_DUTY && c.axis[0].output == 0);
  tick(100);
  assert(c.axis[0].mode == AXIS_ANGLE && c.axis[0].output > 0);
  assert(dualControlCommand(&c, &s, 0, CMD_CURRENT, 0, 100, 100));
  assert(!dualControlCommand(&c, &s, 0, CMD_DUTY, 0.5f, 100, 100));
  assert(!dualControlCommand(&c, &s, 0, CMD_ANGLE, 0.5f, 100, 100));
  assert(dualControlCommand(&c, &s, 0, CMD_CURRENT, 0.5f, 101, 101));
  tick(101);
  assert(c.axis[0].output == 0 && c.axis[0].reference_valid);
  init();
  assert(dualControlCommand(&c, &s, 0, CMD_DUTY, 0.3f, 0, 0));
  tick(0);
  in[0].magnetic_at = 20;
  c.timing_valid = false;
  dualControlTick(&c, &s, in, 20, 20000);
  assert(c.mode == DUAL_FAULT && c.fault_axis == 1 && c.error == DUAL_ERR_SENSOR);
  assert(c.axis[0].output == 0 && c.axis[1].output == 0);
  assert(dualControlService(&c, &s, true, 20));
  assert(c.error == DUAL_ERR_SENSOR);
  assert(!dualControlCalibrate(&c, &s, false, 20, in));
  c.timing_valid = false;
  dualControlTick(&c, &s, in, 100, 100000);
  assert(c.mode == DUAL_MAINTENANCE && c.error == DUAL_ERR_SENSOR);
  dualControlStop(&c, &s, 100);
  assert(c.mode == DUAL_FAULT);
  init();
  assert(dualControlService(&c, &s, true, 0));
  assert(dualControlSelect(&c, 1));
  assert(dualControlArm(&c, 1, 0));
  assert(dualControlCalibrate(&c, &s, false, 0, in));
  assert(!dualControlSelect(&c, 0));
  tick(499);
  assert(c.mode == DUAL_MAINTENANCE);
  tick(500);
  assert(c.mode == DUAL_NORMAL && !calibrationMotionActive(&c.calibration));
  assert(c.axis[0].output == 0 && c.axis[1].output == 0);
  dualControlUpdate(&c, 500);
  assert(c.mode == DUAL_UPDATING);
  assert(!dualControlService(&c, &s, true, 501));
  init();
  s.enabled_mask = 1;
  in[1].magnetic_valid = false;
  tick(50);
  assert(c.error == DUAL_ERR_SENSOR);
  init();
  assert(!dualControlCommand(&c, &s, 0, CMD_HOME, 0, 0, 0));
  assert(c.error == DUAL_ERR_CALIBRATION);
  init();
  c.axis[0].reference_count = INT32_MAX;
  in[0].count = INT32_MIN;
  tick(0);
  assert(c.axis[0].angle < 0 && c.axis[0].angle > -0.001f);
  assert(dualSettingsValidate(&s));
  dual_settings_record_t r = {0};
  r.magic = DUAL_SETTINGS_MAGIC;
  r.version = DUAL_SETTINGS_VERSION;
  r.generation = UINT32_MAX;
  r.size = sizeof s;
  r.payload = s;
  r.crc = dualCrc(&r, offsetof(dual_settings_record_t, crc));
  r.commit = DUAL_SETTINGS_COMMIT;
  dual_settings_t decoded;
  assert(dualSettingsDecode(&r, &decoded, NULL));
  assert(!memcmp(&s, &decoded, sizeof s));
  r.payload.axis[1].lut[20] = 1;
  assert(!dualSettingsDecode(&r, NULL, NULL));
  r.payload = s;
  r.commit = 0;
  assert(!dualSettingsDecode(&r, NULL, NULL));
  uint8_t old[584] = {0};
  uint32_t * h = (uint32_t *)old;
  h[0] = DUAL_SETTINGS_MAGIC;
  h[1] = 2;
  h[2] = 12;
  h[3] = 552;
  h[4] = 16;
  uint32_t crc = dualCrc(old, 568);
  uint64_t commit = DUAL_SETTINGS_COMMIT;
  memcpy(old + 568, &crc, 4);
  memcpy(old + 576, &commit, 8);
  uint16_t offset;
  uint32_t gen;
  assert(dualSettingsLegacyOffset(old, &offset, &gen) && offset == 16 && gen == 12);
  assert(!dualSettingsDecode(old, NULL, NULL));
  old[20] ^= 1;
  assert(!dualSettingsLegacyOffset(old, NULL, NULL));
  init();
  s.axis[0].calibrated = 1;
  assert(dualControlCommand(&c, &s, 0, CMD_HOME, 0, 0, 0));
  tick(100);
  assert(c.axis[0].home_phase == 2);
  tick(5000);
  assert(c.error == DUAL_ERR_HOME && c.axis[0].home_result == 4 && c.axis[0].output == 0 && c.axis[1].output == 0);
  init();
  assert(dualControlCommand(&c, &s, 0, CMD_DUTY, 0.2f, UINT32_MAX - 49U, 0));
  tick(49);
  assert(c.axis[0].output == 0.2f);
  tick(50);
  assert(c.axis[0].output == 0);
  for(unsigned error=DUAL_ERR_SENSOR;error<=DUAL_ERR_CALIBRATION;error++) {
    init();s.axis[0].calibrated=1;
    dualControlFault(&c,(uint16_t)error,0,100);
    dualControlStop(&c,&s,101);
    assert(dualControlService(&c,&s,true,102));
    assert(dualControlService(&c,&s,false,103));
    assert(c.error==error && c.fault_axis==0);
    assert(!dualControlArm(&c,0,104));
    dualControlInit(&c,&s,105); /* Startup is the sole clearing path. */
    assert(!c.error && c.fault_axis==255);
  }
  puts("dual: latched faults, deadlines, priority, shared fault, both sensors, lease, update, wrap, V3 and migration passed");
}
