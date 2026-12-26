/* RTT分割受信・重複・CRC・書込み確定・通信断の実装をホストで検証する。 */
#include "maintenance.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "device_settings.h"
#include "spi.h"
#define deviceSettingsSave testRealSettingsSave
#include "../Core/Src/device_settings.c"
#undef deviceSettingsSave
static uint8_t input[4096], output[4096];
static unsigned input_size, input_read, output_size;
static uint32_t ticks, save_calls;
static bool active, busy, emergency;
static int32_t drive;
static uint8_t streamed[32];
static unsigned stream_attempts, stream_writes;
static bool stream_full, spi_failed;
static uint32_t stream32(unsigned offset)
{
  uint32_t value;
  memcpy(&value,streamed+offset,4);
  return value;
}
bool rttTransportWriteMaintenanceSample(const uint8_t sample[32])
{
  stream_attempts++;
  if(stream_full) return false;
  memcpy(streamed,sample,32);
  stream_writes++;
  return true;
}
bool deviceSettingsSave(void)
{
  save_calls++;
  return true;
}
ma732_t ma732;
uint32_t HAL_GetTick(void)
{
  return ticks;
}
uint32_t HAL_GetUIDw0(void)
{
  return 1;
}
uint32_t HAL_GetUIDw1(void)
{
  return 2;
}
uint32_t HAL_GetUIDw2(void)
{
  return 3;
}
uint32_t __get_PRIMASK(void)
{
  return 0;
}
void __disable_irq(void)
{
}
void __set_PRIMASK(uint32_t mask)
{
  (void)mask;
}
bool ma732Update(void)
{
  if(spi_failed) return false;
  ma732.successful_update_count++;
  ma732.raw++;
  return true;
}
int32_t motorEncoderGetCount(void)
{
  return 123;
}
bool canControlSetMaintenance(bool enabled)
{
  if (enabled && busy) return false;
  active = enabled;
  if(!enabled) drive=0;
  return true;
}
bool fwUpdateIsPending(void) { return false; }
bool canControlCalibrationDrive(int32_t duty) { drive=duty; return active; }
bool canControlCalibrationSetCurrentLimit(float amps) { return active && amps>=0 && amps<=2.2f; }
bool rttTransportTakeEmergencyStop(void) { bool e=emergency; emergency=false; return e; }
bool canControlIsStopped(void)
{
  return true;
}
void rttTransportInit(void)
{
}
bool rttTransportReadByte(uint8_t * byte)
{
  if (input_read == input_size) return false;
  *byte = input[input_read++];
  return true;
}
bool rttTransportWrite(const uint8_t * data, uint32_t size)
{
  memcpy(output + output_size, data, size);
  output_size += size;
  return true;
}
static unsigned make(uint8_t * dst, uint8_t op, uint16_t seq, const void * payload, unsigned size)
{
  dst[0] = 'S';
  dst[1] = 'M';
  dst[2] = 1;
  dst[3] = op;
  dst[4] = (uint8_t)seq;
  dst[5] = (uint8_t)(seq >> 8);
  dst[6] = (uint8_t)size;
  dst[7] = 0;
  if (size) memcpy(dst + 8, payload, size);
  uint32_t crc = deviceSettingsCrc(dst, size + 8);
  memcpy(dst + 8 + size, &crc, 4);
  return size + 12;
}
static uint8_t request(uint8_t op, uint16_t seq, const void * data, unsigned size)
{
  input_size = make(input, op, seq, data, size);
  input_read = 0;
  output_size = 0;
  maintenanceProcess();
  assert(output_size >= 13);
  return output[8];
}
int main(void)
{
  deviceSettingsInit();
  maintenanceInit();
  busy = true;
  assert(request(2, 0, NULL, 0) == 2 && !active);
  busy = false;
  assert(request(2, 1, NULL, 0) == 0 && active);
  device_settings_t candidate = *deviceSettingsGet();
  candidate.can_offset = 16;
  uint8_t chunk[62];
  chunk[0] = 0;
  chunk[1] = 0;
  memcpy(chunk + 2, &candidate, 60);
  assert(request(6, 2, chunk, 62) == 0);
  assert(request(7, 3, NULL, 0) == 1);
  assert(deviceSettingsGet()->can_offset == 0);
  uint16_t seq = 4;
  for (unsigned i = 60; i < sizeof(candidate); i += 60) {
    unsigned n = sizeof(candidate) - i;
    if (n > 60) n = 60;
    chunk[0] = (uint8_t)i;
    chunk[1] = (uint8_t)(i >> 8);
    memcpy(chunk + 2, (const uint8_t *)&candidate + i, n);
    assert(request(6, seq++, chunk, n + 2) == 0);
  }
  assert(request(7, seq++, NULL, 0) == 0);
  assert(deviceSettingsGet()->can_offset == 16);
  uint16_t save_sequence = seq++;
  assert(request(8, save_sequence, NULL, 0) == 0 && save_calls == 1);
  assert(request(8, save_sequence, NULL, 0) == 0 && save_calls == 1);
  ticks = 5;
  assert(request(9, seq++, NULL, 0) == 0);
  assert(ma732.successful_update_count == 1);
  /* CRC failure produces no response and cannot keep the lease alive. */
  input_size = make(input, 4, seq++, NULL, 0);
  input[input_size - 1] ^= 1;
  input_read = 0;
  output_size = 0;
  ticks = 504;
  maintenanceProcess();
  assert(active && output_size == 0);
  ticks = 505;
  maintenanceProcess();
  assert(!active);
  /* Replay cached sample neither re-enters nor renews the expired lease. */
  assert(request(9, seq - 2, NULL, 0) == 0);
  assert(!active);
  assert(request(4, seq++, NULL, 0) == 2);
  assert(request(2, seq++, NULL, 0) == 0);
  assert(active);
  /* Partial packet timeout discards its suffix. */
  uint8_t frame[16];
  unsigned n = make(frame, 3, seq++, NULL, 0);
  memcpy(input, frame, 5);
  input_size = 5;
  input_read = 0;
  output_size = 0;
  maintenanceProcess();
  ticks += 200;
  memcpy(input, frame + 5, n - 5);
  input_size = n - 5;
  input_read = 0;
  maintenanceProcess();
  assert(active);
  assert(request(3, seq++, NULL, 0) == 0 && !active);
  assert(request(10,seq++,NULL,0)==2);
  assert(request(2,seq++,NULL,0)==0);
  assert(request(10,seq++,NULL,0)==0);
  maintenanceTick();
  assert(active);
  emergency=true; maintenanceTick();
  assert(!active && drive==0);
  assert(request(11,seq++,NULL,0)==2);
  assert(request(2,seq++,NULL,0)==0);
  assert(request(10,seq++,NULL,0)==0);
  ticks+=500; maintenanceTick();
  assert(!active && drive==0);
  /* Main-loop acquisition is limited to 1 kHz and only runs during the lease. */
  unsigned attempts=stream_attempts;
  uint32_t updates=ma732.successful_update_count;
  ticks++;
  maintenanceProcess();
  assert(stream_attempts==attempts && ma732.successful_update_count==updates);
  assert(request(2,seq++,NULL,0)==0);
  ticks++;
  ma732.corrected_raw=4321;
  ma732.transfer_error_count=7;
  maintenanceProcess();
  assert(stream_attempts==attempts+1);
  assert(memcmp(streamed,"SCS1",4)==0);
  assert(streamed[9]==0 && streamed[10]==0 && streamed[11]==0);
  assert(stream32(12)==ticks && stream32(16)==123);
  assert((streamed[20]|(streamed[21]<<8))==ma732.raw);
  assert((streamed[22]|(streamed[23]<<8))==4321);
  assert(stream32(24)==updates+1 && stream32(28)==7);
  uint32_t sample_seq=stream32(4);
  maintenanceProcess();
  assert(stream_attempts==attempts+1);
  /* Overflow drops one complete acquisition without replay on the next pass. */
  stream_full=true;
  unsigned writes=stream_writes;
  ticks++;
  maintenanceProcess();
  assert(stream_attempts==attempts+2 && stream_writes==writes);
  stream_full=false;
  maintenanceProcess();
  assert(stream_attempts==attempts+2);
  ticks++;
  maintenanceProcess();
  assert(stream32(4)==sample_seq+2 && stream_writes==writes+1);
  spi_failed=true;
  ticks++;
  maintenanceProcess();
  assert(stream_attempts==attempts+3);
  spi_failed=false;
  ticks++;
  maintenanceProcess();
  assert(stream32(4)==sample_seq+3);
  assert(request(3,seq++,NULL,0)==0);
  attempts=stream_attempts;
  ticks++;
  maintenanceProcess();
  assert(stream_attempts==attempts);
  puts("maintenance: all tests passed");
  return 0;
}
