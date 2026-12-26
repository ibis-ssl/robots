/* RTT保守フレームを非同期処理し、設定の検証・保存・手動校正サンプルを提供する。 */
#include "maintenance.h"

#include <string.h>

#include "can_control.h"
#include "calibration_motion.h"
#include "fw_update.h"
#include "device_settings.h"
#include "main.h"
#include "rtt_transport.h"
#include "spi.h"
#include "tim.h"
#define MAX_PAYLOAD 64U
#define FRAME_MAX (12U + MAX_PAYLOAD)
static uint8_t rx[FRAME_MAX], cached[FRAME_MAX], staged_bytes[sizeof(device_settings_t)];
static uint8_t staged_written[sizeof(device_settings_t)];
static unsigned used, cached_length;
static uint32_t last_byte, last_crc, last_sample;
static volatile uint32_t last_request;
static uint16_t last_sequence;
static volatile bool entered;
static bool have_cache;
static calibration_motion_t motion;
static volatile bool stop_pending;
static uint32_t sensor_at, sensor_updates;
static uint8_t sample[20];
static uint32_t sample_sequence;
static uint16_t u16(const uint8_t * p)
{
  return (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
}
static void put16(uint8_t * p, uint16_t value)
{
  p[0] = (uint8_t)value;
  p[1] = (uint8_t)(value >> 8);
}
static void respond(uint8_t op, uint16_t seq, uint8_t status, const void * data, unsigned length)
{
  cached[0] = 'S';
  cached[1] = 'M';
  cached[2] = 1;
  cached[3] = op | 0x80;
  put16(cached + 4, seq);
  put16(cached + 6, (uint16_t)(length + 1));
  cached[8] = status;
  if (length) memcpy(cached + 9, data, length);
  uint32_t crc = deviceSettingsCrc(cached, 9 + length);
  memcpy(cached + 9 + length, &crc, 4);
  cached_length = 13 + length;
  have_cache = true;
  (void)rttTransportWrite(cached, cached_length);
}
static void command(uint8_t op, uint16_t seq, const uint8_t * p, unsigned n)
{
  uint8_t out[60];
  unsigned length = 0;
  uint8_t status = 0;
  if (op == 1 && n == 0) { /* identity and active offset */
    uint32_t uid[3] = {HAL_GetUIDw0(), HAL_GetUIDw1(), HAL_GetUIDw2()};
    memcpy(out, uid, 12);
    put16(out + 12, deviceSettingsCanOffset());
    put16(out + 14, sizeof(device_settings_t));
    out[16] = deviceSettingsStoredValid();
    out[17] = entered;
    length = 18;
  } else if (op == 2 && n == 0) { /* enter lease; never starts the motor */
    uint32_t irq=__get_PRIMASK(); __disable_irq();
    if (!entered && !stop_pending) { last_request=HAL_GetTick(); entered = canControlSetMaintenance(true); }
    if (!entered)
      status = 2;
    else {
      memset(staged_written, 0, sizeof(staged_written));
      last_request = HAL_GetTick();
    }
    __set_PRIMASK(irq);
  } else if (op == 3 && n == 0) {
    calibrationMotionAbort(&motion,1);
    if (entered) {
      (void)canControlSetMaintenance(false);
    }
    entered = false;
  } else if (op == 4 && n == 0) {
    if (!entered) status = 2;
  } else if (op == 5 && n == 3) { /* settings read chunk */
    unsigned offset = u16(p), count = p[2];
    if (count > 60 || offset + count > sizeof(device_settings_t))
      status = 1;
    else {
      memcpy(out, (const uint8_t *)deviceSettingsGet() + offset, count);
      length = count;
    }
  } else if (op == 6 && n >= 3) { /* staging write chunk */
    unsigned offset = u16(p), count = n - 2;
    if (!entered)
      status = 2;
    else if (calibrationMotionActive(&motion) || !canControlIsStopped())
      status = 2;
    else if (offset + count > sizeof(device_settings_t))
      status = 1;
    else {
      memcpy(staged_bytes + offset, p + 2, count);
      memset(staged_written + offset, 1, count);
    }
  } else if (op == 7 && n == 0) { /* atomic RAM apply */
    device_settings_t candidate;
    bool complete = true;
    for (unsigned i = 0; i < sizeof(staged_written); i++)
      if (!staged_written[i]) complete = false;
    memcpy(&candidate, staged_bytes, sizeof(candidate));
    if (!entered)
      status = 2;
    else if (calibrationMotionActive(&motion) || !canControlIsStopped())
      status = 2;
    else if (!complete || !deviceSettingsStage(&candidate))
      status = 1;
  } else if (op == 8 && n == 0) {
    if (!entered || calibrationMotionActive(&motion) || !canControlIsStopped())
      status = 2;
    else if (!deviceSettingsSave())
      status = 3;
  } else if (op == 9 && n == 0) { /* coherent sample; manually rotate, PWM remains disabled */
    if (!entered)
      status = 2;
    else {
      uint32_t irq = __get_PRIMASK();
      __disable_irq();
      memcpy(out,sample,sizeof(sample));
      __set_PRIMASK(irq);
      length = 20;
    }
  } else if ((op == 10 || op == 11) && n == 0) {
    uint32_t irq=__get_PRIMASK();
    __disable_irq();
    if (!entered || stop_pending || calibrationMotionActive(&motion) || !canControlCalibrationDrive(0) || !calibrationMotionStart(&motion,op==11,HAL_GetTick(),motorEncoderGetCount(),deviceSettingsGet()->counts_per_turn)) status=2;
    else { sensor_at=HAL_GetTick(); sensor_updates=ma732.successful_update_count; }
    __set_PRIMASK(irq);
  } else if (op == 14 && n == 4) {
    float amps; memcpy(&amps,p,4);
    if(!entered || calibrationMotionActive(&motion) || !canControlCalibrationSetCurrentLimit(amps)) status=2;
  } else if (op == 12 && n == 0) {
    uint32_t irq=__get_PRIMASK(); __disable_irq();
    calibrationMotionAbort(&motion,1);
    (void)canControlSetMaintenance(false); entered=false;
    __set_PRIMASK(irq);
  } else if (op == 13 && n == 0) {
    uint32_t irq=__get_PRIMASK(); __disable_irq();
    out[0]=motion.state; out[1]=motion.reason; put16(out+2,0);
    uint32_t elapsed=HAL_GetTick()-motion.started, phase_ms=HAL_GetTick()-motion.phase_at;
    memcpy(out+4,&elapsed,4); memcpy(out+8,&phase_ms,4);
    memcpy(out+12,&motion.count,4); memcpy(out+16,&motion.first,4); memcpy(out+20,&motion.second,4);
    memcpy(out+24,&motion.neutral,4); put16(out+28,motion.neutral_raw); put16(out+30,ma732.raw);
    memcpy(out+32,&ma732.successful_update_count,4); memcpy(out+36,&ma732.successful_update_count,4);
    memcpy(out+40,&motion.neutral_sample_count,4);
    __set_PRIMASK(irq); length=44;
  } else
    status = 1;
  respond(op, seq, status, out, length);
}
void maintenanceInit(void)
{
  rttTransportInit();
  used = 0;
  entered = false;
  have_cache = false;
  stop_pending=false;
  sample_sequence=0;
  last_sample=HAL_GetTick();
  memset(&motion,0,sizeof(motion));
}
/* Called from 1 kHz interrupt: emergency channel, lease and motion never wait for GUI replies. */
void maintenanceTick(void)
{
  uint32_t now=HAL_GetTick();
  bool emergency=rttTransportTakeEmergencyStop();
  if(emergency || (entered && (now-last_request>=500U || fwUpdateIsPending()))) {
    calibrationMotionAbort(&motion,emergency?1:2);
    (void)canControlSetMaintenance(false); entered=false; stop_pending=true;
    return;
  }
  if(!entered || !calibrationMotionActive(&motion)) return;
  if(ma732.successful_update_count!=sensor_updates) { sensor_updates=ma732.successful_update_count; sensor_at=now; }
  if(now-sensor_at>=50U) { calibrationMotionAbort(&motion,6); (void)canControlCalibrationDrive(0); return; }
  int32_t duty=calibrationMotionTick(&motion,now,motorEncoderGetCount(),ma732.raw);
  if(!canControlCalibrationDrive(duty)) calibrationMotionAbort(&motion,7);
}
void maintenanceProcess(void)
{
  uint32_t now = HAL_GetTick();
  if(stop_pending) { used=0; have_cache=false; stop_pending=false; }
  if (entered && (uint32_t)(now - last_sample) >= 1U) {
    last_sample = now;
    if(ma732Update()) {
      uint8_t frame[32] = {'S','C','S','1'};
      uint32_t irq=__get_PRIMASK(); __disable_irq();
      int32_t count=motorEncoderGetCount(); uint32_t time=HAL_GetTick();
      memcpy(sample,&time,4); memcpy(sample+4,&count,4);
      put16(sample+8,ma732.raw); put16(sample+10,ma732.corrected_raw);
      memcpy(sample+12,&ma732.successful_update_count,4); memcpy(sample+16,&ma732.transfer_error_count,4);
      memcpy(frame+4,&sample_sequence,4);
      sample_sequence++;
      frame[8]=motion.state;
      memcpy(frame+12,sample,sizeof(sample));
      __set_PRIMASK(irq);
      /* Each acquisition gets one non-blocking write; recovery belongs to the tool. */
      (void)rttTransportWriteMaintenanceSample(frame);
    }
  }
  if (entered && (uint32_t)(now - last_request) >= 500) {
    calibrationMotionAbort(&motion,2);
    (void)canControlSetMaintenance(false);
    entered = false;
  }
  if (used && (uint32_t)(now - last_byte) >= 200) used = 0;
  uint8_t byte;
  unsigned budget = 128;
  while (budget-- && rttTransportReadByte(&byte)) {
    last_byte = now;
    if (used == 0 && byte != 'S') continue;
    if (used == 1 && byte != 'M') {
      used = byte == 'S' ? 1 : 0;
      continue;
    }
    rx[used++] = byte;
    if (used < 8) continue;
    unsigned n = u16(rx + 6);
    if (rx[2] != 1 || n > MAX_PAYLOAD) {
      used = 0;
      continue;
    }
    if (used != 12 + n) continue;
    uint32_t crc;
    memcpy(&crc, rx + 8 + n, 4);
    used = 0;
    if (crc != deviceSettingsCrc(rx, 8 + n)) continue;
    uint16_t seq = u16(rx + 4);
    if (have_cache && seq == last_sequence && crc == last_crc) {
      /* Cached response cannot renew an expired maintenance lease. */
      (void)rttTransportWrite(cached, cached_length);
      continue;
    }
    last_sequence = seq;
    last_crc = crc;
    if (entered) last_request = now;
    command(rx[3], seq, rx + 8, n);
  }
}
