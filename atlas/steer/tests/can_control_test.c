/* 実制御・原点探索・PIDを周辺機器スタブで結合し、安全境界と通知を検証する。 */
#include "../Core/Src/can_control.c"

#include <assert.h>
#include <math.h>
#include <stdio.h>

#include "device_settings.h"
#include "sim_hal.h"
void maintenanceTick(void) {}
static sim_regs_t regs;
FDCAN_HandleTypeDef hfdcan1 = {&regs};
static uint32_t clock_ms, irq_mask, reset_count;
void NVIC_SystemReset(void) { reset_count++; }
static int32_t encoder, pwm;
static bool enabled, mag_ok = true, cal_ok = true, update_pending;
static float mag_error;
static uint16_t limit_mv;
static can_message_t incoming;
static bool incoming_pending;
static unsigned sent_count[0x800], tx_capacity = 3;
static device_settings_t settings = {.counts_per_turn = 387286, .magnetic_direction = 1, .calibrated = 1};
const device_settings_t * deviceSettingsGet(void)
{
  return &settings;
}
uint16_t deviceSettingsCanOffset(void)
{
  return (uint16_t)settings.can_offset;
}
float deviceSettingsZeroTrimRad(void)
{
  return 0;
}
bool ma732CorrectionFlashValid(void)
{
  return cal_ok;
}
uint16_t ma732CorrectRaw(uint16_t raw)
{
  return raw;
}
bool fwUpdateIsPending(void)
{
  return update_pending;
}
bool fwUpdateHandleCan(uint32_t id, const uint8_t * data, uint8_t n)
{
  if (id != 0x600 + offset) return false;
  if (n == 8 && data[0] == 1) update_pending = true;
  return true;
}
uint32_t HAL_GetTick(void)
{
  return clock_ms;
}
uint32_t __get_PRIMASK(void)
{
  return irq_mask;
}
void __disable_irq(void)
{
  irq_mask = 1;
}
void __set_PRIMASK(uint32_t m)
{
  irq_mask = m;
}
void __DMB(void)
{
}
int HAL_FDCAN_AbortTxRequest(FDCAN_HandleTypeDef * h, uint32_t bits)
{
  h->Instance->TXBRP &= ~bits;
  return 0;
}
uint32_t canRxPending(void)
{
  return incoming_pending;
}
bool canReceive(can_message_t * m)
{
  *m = incoming;
  incoming_pending = false;
  return true;
}
bool canSendStd(uint16_t id, const uint8_t * data, uint8_t n)
{
  (void)data;
  assert(n == 4 || n == 8);
  if (!tx_capacity) return false;
  tx_capacity--;
  sent_count[id]++;
  return true;
}
uint8_t adcPollFreshInputs(adc_inputs_t * a)
{
  *a = (adc_inputs_t){100, 200, 300};
  return 7;
}
void motorPwmCoast(void)
{
  pwm = 0;
}
void motorPwmSetDutyPermille(int32_t d)
{
  if (canControlPwmAllowed()) pwm = d;
}
void motorPwmSetDutyNormalized(float d)
{
  motorPwmSetDutyPermille((int32_t)(d * 400));
}
int32_t motorPwmGetDuty(void)
{
  return pwm;
}
void motorEnable(void)
{
  enabled = true;
}
void motorDisable(void)
{
  enabled = false;
}
void drv8231SetCurrentLimitVrefMv(uint16_t v)
{
  limit_mv = v;
}
uint16_t drv8231GetCurrentLimitVrefMv(void)
{
  return limit_mv;
}
int32_t motorEncoderGetCount(void)
{
  return encoder;
}
void motorEncoderReset(void)
{
  encoder = 0;
}
bool ma732ReadRaw(uint16_t * raw)
{
  *raw = (uint16_t)(wrap(0.34906585f - (float)encoder * PI2 / 387286.0f + mag_error) * 65536.0f / PI2);
  return mag_ok;
}
void setLedGreen(bool b)
{
  (void)b;
}
void setLedRed(bool b)
{
  (void)b;
}
static void fixture(void)
{
  clock_ms = 1000;
  encoder = pwm = 0;
  enabled = false;
  mag_ok = cal_ok = true;
  mag_error = 0;
  update_pending = false;
  settings.can_offset = 0;
  settings.range_measured = 0;
  regs = (sim_regs_t){0};
  memset(sent_count, 0, sizeof(sent_count));
  tx_capacity = 3;
  incoming_pending = false;
  canControlInit();
  clock_ms++;
  canControlProcess();
  canControlTick();
}
static void tick(void)
{
  clock_ms++;
  tx_capacity = 3;
  canControlProcess();
  canControlTick();
  tx_capacity = 3;
  canControlProcess();
}
static void inject(uint16_t id, const void * data, uint8_t n)
{
  incoming = (can_message_t){.id = id + offset, .length = n};
  memcpy(incoming.data, data, n);
  incoming_pending = true;
  HAL_FDCAN_RxFifo0Callback(&hfdcan1, 0);
}
static void command(uint16_t id, float v)
{
  inject(id, &v, 4);
  tick();
}
static void home(void)
{
  const uint8_t h[] = {1, 0, 0, 0, 0};
  inject(0x408, h, 5);
  tick();
}
static void establish(void)
{
  home();
  for (unsigned i = 0; i < 800 && !reference_valid; i++) tick();
  assert(reference_valid && init_state == IN_PROGRESS);
}
int main(void)
{
  float v;
  uint8_t bytes[8] = {0};
  assert(!canDecodeDuty(bytes, 8, &v));
  v = INFINITY;
  memcpy(bytes, &v, 4);
  assert(!canDecodeDuty(bytes, 4, &v));
  v = 2.21f;
  memcpy(bytes, &v, 4);
  assert(!canDecodeCurrentLimit(bytes, 4, &v));
  bytes[0] = 1;
  bytes[1] = bytes[2] = bytes[3] = bytes[4] = 0;
  assert(canDecodeHoming(bytes, 5));
  bytes[4] = 1;
  assert(!canDecodeHoming(bytes, 5));
  fixture();
  command(0x400, 0.3f);
  assert(pwm == 300 && mode == DUTY);
  uint32_t at = duty_at;
  while (clock_ms - at < 99) tick();
  assert(mode == DUTY);
  tick();
  assert(mode == IDLE && !enabled && pwm == 0);
  command(0x400, 0.9f);
  assert(pwm == 800);
  command(0x406, 0);
  assert(!enabled && pwm == 0 && limit_mv == 0);
  command(0x400, 0.3f);
  assert(pwm == 0);
  command(0x406, 1);
  assert(limit_mv == 1500);
  fixture();
  establish();
  assert(fabsf(canControlGetAngleRad() - 6.63225f) < 0.001f);
  command(0x409, 1);
  assert(mode == ANGLE && init_state == INTERRUPTED && detail_code == 4 && pwm < 0);
  command(0x400, 0);
  assert(mode == DUTY && pwm == 0);
  at = duty_at;
  while (clock_ms - at < 99) {
    command(0x409, 1);
  }
  assert(mode == DUTY);
  tick();
  assert(mode == ANGLE);
  while (clock_ms - angle_at < 100) tick();
  assert(mode == IDLE);
  fixture();
  home();
  uint32_t begin = clock_ms;
  for (unsigned i = 0; i < 400; i++) {
    if (i % 10 == 0)
      home();
    else
      tick();
  }
  assert(mode == INITIALIZING && !reference_valid && clock_ms - begin >= 400);
  while (!reference_valid) tick();
  assert(mode == INITIALIZING);
  encoder = 408802;
  for (unsigned i = 0; i < 250; i++) tick();
  assert(mode == IDLE && init_state == COMPLETE);
  fixture();
  home();
  for (unsigned i = 0; i < 100; i++) tick();
  encoder = 817604;
  tick();
  assert(mode == FAULT && error_code == ERR_HOMING && detail_code == 1 && pwm == 0);
  fixture();
  settings.range_measured = 1;
  settings.left_end_rad = -506.0f * STEERING_TWO_PI_RAD / 360.0f;
  settings.right_end_rad = -settings.left_end_rad;
  home();
  for (unsigned i = 0; i < 100; i++) tick();
  encoder = -817604; /* 760度を超えても実測端へ進める。 */
  tick();
  assert(mode == INITIALIZING && pwm == 200);
  encoder = -(int32_t)(settings.counts_per_turn * 1012.0f / 360.0f);
  tick();
  assert(mode == INITIALIZING && pwm == 200);
  encoder = -(int32_t)ceilf(settings.counts_per_turn *
      (settings.right_end_rad-settings.left_end_rad+STEERING_SEARCH_MARGIN_RAD) / STEERING_TWO_PI_RAD);
  tick();
  assert(mode == FAULT && error_code == ERR_HOMING && detail_code == 1 && pwm == 0);

  fixture();
  home();
  for (unsigned i = 0; i < 100; i++) tick();
  for (unsigned i = 0; i < 5000 && mode != FAULT; i++) {
    encoder = (int32_t)((i / 100) % 2) * 10000;
    tick();
  }
  assert(mode == FAULT && error_code == ERR_HOMING && detail_code == 2);
  fixture();
  home();
  for (unsigned i = 0; i < 800 && !reference_valid; i++) {
    command(0x409, 0.5f);
  }
  assert(reference_valid && mode == ANGLE && init_state == INTERRUPTED);
  fixture();
  for (unsigned i = 0; i < RX_SIZE + 1; i++) {
    float d = 0.3f;
    inject(0x400, &d, 4);
  }
  tick();
  assert(error_code == ERR_CAN && pwm == 0);
  fixture();
  command(0x400, 0.2f);
  mag_ok = false;
  for (unsigned i = 0; i < 21; i++) tick();
  assert(mode == FAULT && error_code == ERR_SENSOR_STALE && pwm == 0);
  fixture();
  mag_error = 0.7f;
  for (unsigned i = 0; i < 600; i++) tick();
  assert(mode != FAULT && error_code == ERR_NONE);
  mag_ok = false;
  for (unsigned i = 0; i < 21; i++) tick();
  assert(mode == FAULT && error_code == ERR_SENSOR_STALE);
  assert(!reference_valid && !canControlPwmAllowed());
  float diagnostic_angle = canControlGetAngleRad();
  encoder += 1000;
  tick();
  assert(isfinite(feedback.angle) && feedback.angle != diagnostic_angle);
  assert(!(feedback.flags & 128U) && pwm == 0);
  assert(sent_count[0x402] > 0);

  fixture();
  assert(canControlSetMaintenance(true));
  command(0x400, 0.8f);
  assert(pwm == 0 && mode == MAINTENANCE);
  assert(canControlCalibrationSetCurrentLimit(0));
  assert(!canControlCalibrationDrive(200));
  assert(!canControlCalibrationSetCurrentLimit(3));
  assert(canControlCalibrationSetCurrentLimit(0.9f));
  assert(canControlCalibrationDrive(999));
  assert(pwm == 200 && canControlPwmAllowed());
  assert(!canControlCalibrationSetCurrentLimit(1));
  assert(canControlCalibrationDrive(0));
  assert(!canControlPwmAllowed() && pwm == 0);
  assert(canControlSetMaintenance(false));
  tick();
  assert(mode == IDLE);
  fixture();
  command(0x400, 0.3f);
  update_pending = true;
  tick();
  assert(mode == UPDATING && pwm == 0 && canControlIsStopped());
  fixture();
  command(0x400, 0.3f);
  regs.PSR = FDCAN_PSR_BO;
  tick();
  assert(mode == FAULT && error_code == ERR_CAN && pwm == 0);
  fixture();
  settings.can_offset = 16;
  canControlInit();
  command(0x400, 0.2f);
  assert(pwm == 200 && offset == 16);
  fixture();
  clock_ms = UINT32_MAX - 50;
  last_tick = initialized_at = ma_at = sampled_at = clock_ms;
  command(0x400, 0.2f);
  at = duty_at;
  while (clock_ms - at < 100) tick();
  assert(mode == IDLE);
  fixture();
  motorControlSetReference(INT32_MAX - 5, 1);
  encoder = INT32_MIN + 4;
  assert(fabsf(motorControlGetOutputAngleRad() - (1 - 10 * PI2 / 387286)) < 0.00001f);
  fixture();
  for (unsigned i = 0; i < 1000; i++) tick();
  assert(sent_count[0x401] >= 1000 && sent_count[0x402] >= 1000);
  assert(sent_count[0x403] >= 100 && sent_count[0x404] >= 10 && sent_count[0x40b] >= 10);
  fixture();
  cal_ok = false;
  home();
  assert(error_code == ERR_CALIBRATION && pwm == 0);
  /* 同一100 ms境界で6種類が期限到来。HW3枠が満杯なら保持し、1枠ずつ解放する。 */
  fixture();
  cal_ok = false;
  home();
  clock_ms = 1100;
  canControlTick();
  tx_capacity = 3;
  unsigned fast_before = sent_count[0x401];
  canControlProcess();
  assert(sent_count[0x40c] == 1 && sent_count[0x40b] == 1 && sent_count[0x404] == 1);
  assert(tx_slots[3].pending && tx_slots[4].pending && tx_slots[5].pending);
  canControlProcess();
  assert(tx_slots[3].pending && tx_capacity == 0);
  tx_capacity = 1;
  canControlProcess();
  assert(sent_count[0x403] == 1 && !tx_slots[3].pending);
  tx_capacity = 1;
  canControlProcess();
  assert(sent_count[0x401] == fast_before + 1 && !tx_slots[4].pending);
  tx_capacity = 1;
  canControlProcess();
  assert(!tx_slots[5].pending);
  for (unsigned j = 0; j < 6; j++) assert(!tx_slots[j].pending);
  fixture();
  home();
  mag_error = 0.3f;
  for (unsigned j = 0; j < 502; j++) tick();
  assert(init_state == IN_PROGRESS && error_code == ERR_NONE);
  mag_error = 0;
  mag_ok = false;
  for (unsigned j = 0; j < 25; j++) tick();
  assert(error_code == ERR_SENSOR_STALE && detail_code == 4); /* 更新停止保護は維持 */
  fixture();
  home();
  mag_ok = false;
  for (unsigned j = 0; j < 21; j++) tick();
  assert(init_state == FAILED && detail_code == 4 && error_code == ERR_SENSOR_STALE);
  for (int j = -45000; j <= 45000; j += 137) {
    float r = wrap((float)j);
    assert(r >= 0 && r < PI2);
    float expected = fmodf((float)j, PI2);
    if (expected < 0) expected += PI2;
    assert(fabsf(difference(r - expected)) < 0.005f);
  }
  fixture();
  uint8_t reset_cmd[5] = {2, 0, 0, 0, 0};
  for (unsigned state = IDLE; state <= FAULT; state++) {
    mode = state;
    update_pending = true;
    incoming = (can_message_t){.id = 0x408 + offset, .length = 5};
    memcpy(incoming.data, reset_cmd, 5);
    incoming_pending = true;
    unsigned before = reset_count;
    HAL_FDCAN_RxFifo0Callback(&hfdcan1, 0);
    assert(reset_count == before + 1);
  }
  assert(!canDecodeReset(reset_cmd, 4));
  reset_cmd[1] = 1;
  assert(!canDecodeReset(reset_cmd, 5));
  reset_cmd[1] = 0;
  reset_cmd[0] = 1;
  assert(!canDecodeReset(reset_cmd, 5));
  puts("PASS: protocol, autonomous homing, endpoint handover, duty deadline, sensor fault, maintenance, update stop, wrap, 1kHz telemetry");
}
