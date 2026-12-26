/* 1 kHz指令調停・安全監視と、main側の非同期CAN計測送信を管理する。 */
#include "can_control.h"
#include "maintenance.h"

#include <math.h>
#include <string.h>

#include "adc.h"
#include "can_measurement_config.h"
#include "can_protocol.h"
#include "dac.h"
#include "device_settings.h"
#include "fdcan.h"
#include "fw_update.h"
#include "gpio.h"
#include "ma732_correction.h"
#include "motor_control.h"
#include "spi.h"
#include "startup_sequence.h"
#include "tim.h"
#define RX_SIZE 32U
#define TIMEOUT_MS STEERING_COMMAND_TIMEOUT_MS
#define PI2 STEERING_TWO_PI_RAD
enum { IDLE, DUTY, ANGLE, INITIALIZING, MAINTENANCE, UPDATING, FAULT };
enum { UNINITIALIZED, IN_PROGRESS, COMPLETE, FAILED, INTERRUPTED };
enum { ERR_NONE, ERR_CAN, ERR_SENSOR_STALE, ERR_ENCODER_MISMATCH, ERR_HOMING, ERR_CALIBRATION, ERR_CONTROL_DELAY };
typedef struct
{
  uint32_t at;
  uint8_t kind;
  float value;
} rx_entry_t;
typedef struct
{
  int32_t count;
  float current, voltage, magnetic, angle;
  uint8_t flags, mode, init;
  uint16_t error, detail;
} feedback_t;
static rx_entry_t rx[RX_SIZE];
static volatile uint32_t rx_write, rx_read;
static volatile bool ready, rx_fault;
static volatile uint8_t mode, init_state;
static volatile bool reference_valid;
static uint16_t offset, error_code, detail_code;
static float error_value, duty_value, angle_value, current_limit;
static bool duty_valid, angle_valid, ma_valid, compare_valid, mismatch;
static uint32_t duty_at, angle_at, last_tick, ma_at, compare_at, mismatch_at, initialized_at;
static float magnetic, compare_offset;
static int32_t magnetic_count;
static feedback_t feedback;
static uint32_t sampled_at, sent_fast, sent_voltage, sent_status, sent_error;
static bool recovering;
static volatile bool calibration_drive;
typedef struct
{
  uint16_t id;
  uint8_t data[8], length;
  uint32_t at;
  bool pending;
} tx_slot_t;
static tx_slot_t tx_slots[6];
static uint32_t lock(void)
{
  uint32_t m = __get_PRIMASK();
  __disable_irq();
  return m;
}
static void unlock(uint32_t m)
{
  __set_PRIMASK(m);
}
static float wrap(float v)
{
  /* count差はint32、counts/turnは300000以上なので入力は約±45000 rad以内。
     回転数を一度で除き、最大二回の補正で終了する。 */
  int32_t turns = (int32_t)(v * (1.0f / PI2));
  v -= (float)turns * PI2;
  if (v < 0) v += PI2;
  if (v >= PI2) v -= PI2;
  return v;
}
static float difference(float v)
{
  v = wrap(v);
  return v > PI2 * 0.5f ? v - PI2 : v;
}
static bool fresh(bool valid, uint32_t at, uint32_t now)
{
  return valid && now - at < TIMEOUT_MS;
}
static void stopOutput(void)
{
  calibration_drive = false;
  motorControlStop();
  motorPwmCoast();
  motorDisable();
  mode = IDLE;
}
static void clearCommands(void)
{
  duty_valid = angle_valid = false;
  rx_read = rx_write;
}
static void fail(uint16_t code, float value)
{
  stopOutput();
  clearCommands();
  error_code = code;
  error_value = value;
  mode = FAULT;
  if (init_state == IN_PROGRESS) {
    if (code == ERR_SENSOR_STALE || code == ERR_ENCODER_MISMATCH)
      detail_code = 4;
    else if (code == ERR_CALIBRATION)
      detail_code = 5;
    init_state = FAILED;
    startupSequenceCancel();
  }
  if (code == ERR_ENCODER_MISMATCH || code == ERR_SENSOR_STALE || code == ERR_CALIBRATION) reference_valid = false;
}
uint16_t canControlOffset(void)
{
  return offset;
}
bool canControlReferenceValid(void)
{
  return reference_valid;
}
float canControlGetAngleRad(void)
{
  /* 診断値は故障後も最後の座標系で更新する。制御可否はreference_validで分離。 */
  return motorControlGetOutputAngleRad();
}
bool canControlIsStopped(void)
{
  return (mode == IDLE || mode == FAULT || mode == MAINTENANCE || mode == UPDATING) && motorPwmGetDuty() == 0;
}
bool canControlPwmAllowed(void)
{
  return ready && current_limit > 0 && (mode == DUTY || mode == ANGLE || mode == INITIALIZING || (mode == MAINTENANCE && calibration_drive));
}
bool canControlSetMaintenance(bool enabled)
{
  uint32_t m = lock();
  if (enabled && (!canControlIsStopped() || (error_code != ERR_NONE && error_code != ERR_CALIBRATION))) {
    unlock(m);
    return false;
  }
  if (!enabled && mode != MAINTENANCE) {
    unlock(m);
    return false;
  }
  stopOutput();
  clearCommands();
  if (enabled) {
    mode = MAINTENANCE;
    reference_valid = false;
    init_state = UNINITIALIZED;
  } else {
    if (error_code == ERR_CALIBRATION && ma732CorrectionFlashValid()) error_code = 0;
    mode = error_code ? FAULT : IDLE;
    compare_valid = false;
    ma_valid = false;
    motorControlInit();
    initialized_at = HAL_GetTick();
  }
  unlock(m);
  return true;
}
bool canControlCalibrationSetCurrentLimit(float amps)
{
  uint32_t m=lock();
  if(mode!=MAINTENANCE || calibration_drive || !isfinite(amps) || amps<0 || amps>STEERING_CURRENT_LIMIT_MAX_A) { unlock(m); return false; }
  current_limit=amps;
  drv8231SetCurrentLimitVrefMv((uint16_t)(amps*STEERING_CURRENT_VREF_MV_PER_A+0.5f));
  unlock(m); return true;
}
bool canControlCalibrationDrive(int32_t duty)
{
  uint32_t m=lock();
  if(mode!=MAINTENANCE || current_limit<=0 || fwUpdateIsPending()) { unlock(m); return false; }
  if(duty>200) duty=200;
  if(duty< -200) duty=-200;
  calibration_drive=duty!=0;
  if(duty) { motorEnable(); motorPwmSetDutyPermille(duty); }
  else { motorPwmCoast(); motorDisable(); }
  unlock(m); return true;
}
void canControlInit(void)
{
  uint32_t m = lock();
  ready = false;
  rx_write = rx_read = 0;
  rx_fault = false;
  mode = IDLE;
  init_state = UNINITIALIZED;
  reference_valid = false;
  error_code = detail_code = 0;
  duty_valid = angle_valid = ma_valid = compare_valid = mismatch = false;
  offset = deviceSettingsCanOffset();
  current_limit = STEERING_CURRENT_LIMIT_MAX_A;
  motorPwmCoast();
  motorDisable();
  motorControlInit();
  drv8231SetCurrentLimitVrefMv(STEERING_CURRENT_DEFAULT_VREF_MV);
  initialized_at = last_tick = HAL_GetTick();
  ma_at = compare_at = 0;
  sampled_at = sent_fast = sent_voltage = sent_status = sent_error = last_tick;
  memset(tx_slots, 0, sizeof(tx_slots));
  feedback = (feedback_t){.current = NAN, .voltage = NAN, .magnetic = NAN, .angle = NAN};
  recovering = false;
  ready = true;
  unlock(m);
}
void HAL_FDCAN_RxFifo0Callback(FDCAN_HandleTypeDef * h, uint32_t flags)
{
  if (h != &hfdcan1) return;
  if (flags & FDCAN_IT_RX_FIFO0_MESSAGE_LOST) rx_fault = true;
  for (unsigned i = 0; i < 3 && canRxPending(); i++) {
    can_message_t msg;
    if (!canReceive(&msg) || msg.is_extended) continue;
    /* 状態や指令期限に関係なく、受信時に即時リセットする。 */
    if (msg.id == 0x408U + offset && canDecodeReset(msg.data, msg.length)) {
      NVIC_SystemReset();
      return;
    }
    if (fwUpdateHandleCan(msg.id, msg.data, msg.length)) continue;
    if (!ready || mode == MAINTENANCE || mode == FAULT || mode == UPDATING || fwUpdateIsPending()) continue;
    rx_entry_t e = {.at = HAL_GetTick()};
    if (msg.id == 0x400U + offset && canDecodeDuty(msg.data, msg.length, &e.value))
      e.kind = DUTY;
    else if (msg.id == 0x409U + offset && canDecodeAngle(msg.data, msg.length, &e.value)) {
      const device_settings_t *settings=deviceSettingsGet();
      if(settings->range_measured && (e.value<settings->left_end_rad+settings->zero_trim_rad+0.1745329252f || e.value>settings->right_end_rad+settings->zero_trim_rad-0.1745329252f)) continue;
      e.kind = ANGLE;
    }
    else if (msg.id == 0x406U + offset && canDecodeCurrentLimit(msg.data, msg.length, &e.value))
      e.kind = 7;
    else if (msg.id == 0x408U + offset && canDecodeHoming(msg.data, msg.length))
      e.kind = INITIALIZING;
    else
      continue;
    if (rx_write - rx_read >= RX_SIZE) {
      rx_fault = true;
      continue;
    }
    rx[rx_write & (RX_SIZE - 1)] = e;
    __DMB();
    rx_write++;
  }
}
void HAL_FDCAN_ErrorStatusCallback(FDCAN_HandleTypeDef * h, uint32_t flags)
{
  if (h == &hfdcan1 && (flags & FDCAN_IT_BUS_OFF) && (h->Instance->PSR & FDCAN_PSR_BO)) rx_fault = true;
}
static void interruptHoming(uint16_t detail)
{
  if (init_state == IN_PROGRESS) {
    startupSequenceCancel();
    init_state = INTERRUPTED;
    detail_code = detail;
  }
}
static void apply(rx_entry_t e, uint32_t now)
{
  if (now - e.at >= TIMEOUT_MS) return;
  if (e.kind == 7) {
    current_limit = e.value;
    drv8231SetCurrentLimitVrefMv((uint16_t)(e.value * STEERING_CURRENT_VREF_MV_PER_A + 0.5f));
    if (current_limit == 0) {
      interruptHoming(3);
      stopOutput();
      clearCommands();
    }
    return;
  }
  if (e.kind == DUTY) {
    duty_at = e.at;
    duty_value = e.value;
    duty_valid = true;
    interruptHoming(1);
    return;
  }
  if (e.kind == ANGLE) {
    angle_at = e.at;
    angle_value = e.value;
    angle_valid = true;
    return;
  }
  if (init_state == IN_PROGRESS || fresh(duty_valid, duty_at, now) || current_limit == 0) return;
  if (!ma732CorrectionFlashValid()) {
    detail_code = 5;
    fail(ERR_CALIBRATION, 0);
    return;
  }
  stopOutput();
  reference_valid = false;
  init_state = IN_PROGRESS;
  detail_code = 0;
  mode = INITIALIZING;
  motorEnable();
  startupSequenceStart(now);
}
static void checkSensors(uint32_t now)
{
  if (mode == MAINTENANCE || mode == FAULT || mode == UPDATING) return;
  if (now - initialized_at >= STEERING_SENSOR_STALE_MS && (!ma_valid || now - ma_at >= STEERING_SENSOR_STALE_MS)) {
    fail(ERR_SENSOR_STALE, (float)(now - ma_at));
    return;
  }
  if (!STEERING_MISMATCH_ENABLED) return;
  if (!ma_valid || compare_at == ma_at) return;
  compare_at = ma_at;
  float predicted = motorControlAngleFromCount(magnetic_count);
  if (!compare_valid) {
    compare_offset = difference(magnetic - predicted);
    compare_valid = true;
  }
  float error = difference(magnetic - predicted - compare_offset);
  if (fabsf(error) > STEERING_MISMATCH_RAD) {
    if (!mismatch) {
      mismatch = true;
      mismatch_at = now;
    } else if (now - mismatch_at >= STEERING_MISMATCH_MS)
      fail(ERR_ENCODER_MISMATCH, error);
  } else
    mismatch = false;
}
void canControlTick(void)
{
  if (!ready) return;
  uint32_t now = HAL_GetTick();
  motorSpeedLimitTick(now);
  maintenanceTick();
  if (fwUpdateIsPending()) {
    interruptHoming(3);
    stopOutput();
    clearCommands();
    mode = UPDATING;
  }
  uint32_t fault_mask = lock();
  bool receive_fault = rx_fault;
  rx_fault = false;
  unlock(fault_mask);
  if (mode != MAINTENANCE && mode != FAULT && mode != UPDATING) {
    if (receive_fault || (hfdcan1.Instance->PSR & FDCAN_PSR_BO))
      fail(ERR_CAN, 1);
    else if (mode != IDLE && now - last_tick > STEERING_CONTROL_DELAY_MS)
      fail(ERR_CONTROL_DELAY, (float)(now - last_tick));
  }
  last_tick = now;
  checkSensors(now);
  if (mode != MAINTENANCE && mode != FAULT && mode != UPDATING) {
    for (unsigned i = 0; i < RX_SIZE && rx_read != rx_write; i++) {
      uint32_t m = lock();
      rx_entry_t e = rx[rx_read & (RX_SIZE - 1)];
      rx_read++;
      unlock(m);
      apply(e, now);
      if (mode == FAULT) break;
    }
    if (mode != FAULT && current_limit > 0) {
      if (fresh(duty_valid, duty_at, now)) {
        if (mode != DUTY) motorControlStop();
        mode = DUTY;
        motorEnable();
        float d = duty_value;
        if (d > STEERING_DEBUG_DUTY_LIMIT) d = STEERING_DEBUG_DUTY_LIMIT;
        if (d < -STEERING_DEBUG_DUTY_LIMIT) d = -STEERING_DEBUG_DUTY_LIMIT;
        motorPwmSetDutyPermille((int32_t)(d * 1000.0f));
      } else {
        if (mode == INITIALIZING) {
          homing_result_t result = startupSequenceTick(now);
          detail_code = startupSequenceDetail();
          if (!reference_valid && startupSequenceReferenceFound()) {
            if (!ma_valid || now - ma_at >= STEERING_SENSOR_STALE_MS)
              fail(ERR_SENSOR_STALE, STEERING_SENSOR_STALE_MS);
            else {
              float r = -PI2 / deviceSettingsGet()->counts_per_turn;
              int32_t end = startupSequenceReferenceCount();
              float end_magnetic = wrap(magnetic + (float)(int32_t)((uint32_t)end - (uint32_t)magnetic_count) * r);
              float basis = end_magnetic + roundf(((deviceSettingsGet()->range_measured ? deviceSettingsGet()->right_end_rad + deviceSettingsGet()->zero_trim_rad : STEERING_ENDPOINT_RAD) - end_magnetic) / PI2) * PI2;
              motorControlSetReference(end, basis);
              reference_valid = true;
              compare_offset = 0;
              compare_valid = true;
              mismatch = false;
            }
          }
          if (mode != FAULT && result == HOMING_FAILED)
            fail(ERR_HOMING, (float)detail_code);
          else if (mode != FAULT && result == HOMING_DONE) {
            stopOutput();
            init_state = COMPLETE;
            detail_code = 0;
          }
        }
        if (mode != FAULT && reference_valid && fresh(angle_valid, angle_at, now)) {
          if (init_state == IN_PROGRESS) {
            startupSequenceCancel();
            init_state = INTERRUPTED;
            detail_code = 4;
          }
          if (mode != ANGLE) {
            motorControlStop();
            mode = ANGLE;
            motorEnable();
            motorControlSetTarget(angle_value);
            motorControlStart();
          } else
            motorControlSetTarget(angle_value);
          motorControlUpdate1kHz();
        } else if (mode == DUTY || mode == ANGLE)
          stopOutput();
      }
    }
  }
  adc_inputs_t adc;
  uint8_t av = adcPollFreshInputs(&adc);
  feedback.count = motorEncoderGetCount();
  feedback.angle = canControlGetAngleRad();
  feedback.current = (av & ADC_INPUT_VALID_CURRENT) ? adc.motor_current_raw * (CAN_ADC_VDDA_VOLTS / 4095.0f) / (CAN_CURRENT_IPROPI_AMPS_PER_AMP * CAN_CURRENT_RIPROPI_OHMS) : NAN;
  feedback.voltage = (av & ADC_INPUT_VALID_BATTERY) ? adc.battery_voltage_raw * (CAN_ADC_VDDA_VOLTS / 4095.0f) * CAN_VOLTAGE_DIVIDER_RATIO : NAN;
  feedback.magnetic = ma_valid && now - ma_at < STEERING_SENSOR_STALE_MS ? magnetic : NAN;
  feedback.mode = mode;
  feedback.init = init_state;
  feedback.error = error_code;
  feedback.detail = detail_code;
  feedback.flags = (canControlPwmAllowed() ? 1 : 0) | (error_code != ERR_ENCODER_MISMATCH ? 2 : 0) | (isfinite(feedback.magnetic) ? 4 : 0) | (isfinite(feedback.current) ? 8 : 0) |
                   (isfinite(feedback.voltage) ? 16 : 0) | (ma732CorrectionFlashValid() ? 64 : 0) | (reference_valid ? 128 : 0);
}
static void put16(uint8_t * p, uint16_t v)
{
  p[0] = (uint8_t)v;
  p[1] = (uint8_t)(v >> 8);
}
static void send(uint16_t id, const void * data, uint8_t n)
{
  unsigned slot = id == 0x40c ? 0 : id == 0x40b ? 1 : id == 0x404 ? 2 : id == 0x403 ? 3 : id == 0x401 ? 4 : 5;
  tx_slot_t * s = &tx_slots[slot];
  s->id = id + offset;
  memcpy(s->data, data, n);
  s->length = n;
  s->at = HAL_GetTick();
  s->pending = true;
}
static void drainTx(uint32_t now)
{
  for (unsigned i = 0; i < 6; i++) {
    tx_slot_t * s = &tx_slots[i];
    if (!s->pending) continue;
    if (now - s->at >= (i >= 4 ? 2U : 100U)) {
      s->pending = false;
      continue;
    }
    if (!canSendStd(s->id, s->data, s->length)) break;
    s->pending = false;
  }
}
void canControlProcess(void)
{
  if (!ready) return;
  uint32_t now = HAL_GetTick();
  /* SPIはmain専有。1 msに1回取得し、値と同時点のモーターcountを公開する。 */
  if (now - sampled_at >= 1) {
    sampled_at = now;
    uint16_t raw;
    if (mode != MAINTENANCE && ma732ReadRaw(&raw)) {
      int32_t count = motorEncoderGetCount();
      float angle = wrap((float)ma732CorrectRaw(raw) * (PI2 / 65536.0f) * (float)deviceSettingsGet()->magnetic_direction + deviceSettingsZeroTrimRad());
      uint32_t m = lock();
      magnetic = angle;
      magnetic_count = count;
      ma_at = HAL_GetTick();
      ma_valid = true;
      unlock(m);
    }
  }
  if (hfdcan1.Instance->PSR & FDCAN_PSR_BO) {
    if (!recovering) {
      HAL_FDCAN_AbortTxRequest(&hfdcan1, hfdcan1.Instance->TXBRP);
      CLEAR_BIT(hfdcan1.Instance->CCCR, FDCAN_CCCR_INIT);
      recovering = true;
    }
    return;
  }
  recovering = false;
  uint32_t m = lock();
  feedback_t f = feedback;
  unlock(m);
  if (now - sent_fast >= 1) {
    uint8_t data[8];
    memcpy(data, &f.current, 4);
    memcpy(data + 4, &f.count, 4);
    send(0x401, data, 8);
    memcpy(data, &f.magnetic, 4);
    memcpy(data + 4, &f.angle, 4);
    send(0x402, data, 8);
    sent_fast = now;
  }
  if (now - sent_voltage >= 10) {
    send(0x403, &f.voltage, 4);
    sent_voltage = now;
  }
  if (now - sent_status >= 100) {
    uint8_t data[8] = {f.mode, f.init, f.init == IN_PROGRESS ? 1 : 0, f.flags};
    put16(data + 4, f.error);
    put16(data + 6, f.detail);
    send(0x40b, data, 8);
    float temp = NAN;
    send(0x404, &temp, 4);
    sent_status = now;
  }
  if (f.error && now - sent_error >= 100) {
    uint8_t data[8];
    put16(data, offset / 16);
    put16(data + 2, f.error);
    memcpy(data + 4, &error_value, 4);
    send(0x40c, data, 8);
    sent_error = now;
  }
  drainTx(now);
  setLedGreen(f.mode != FAULT);
  setLedRed(f.mode == FAULT);
}
/* 同期UARTは1 kHz SPI/CANを阻害するため、通常運転では出力しない。 */
void canControlPrintDiagnostics(void)
{
}
