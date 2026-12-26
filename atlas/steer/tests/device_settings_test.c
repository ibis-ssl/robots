/* 設定選択の電源断・破損・世代周回と入力検証をホストで確認する。 */
#include "device_settings.h"

#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
static device_settings_record_t make(uint32_t generation)
{
  device_settings_record_t r;
  memset(&r, 0, sizeof(r));
  r.magic = DEVICE_SETTINGS_MAGIC;
  r.version = 2;
  r.generation = generation;
  r.payload_size = sizeof(r.payload);
  r.payload.counts_per_turn = 387286;
  r.payload.magnetic_direction = 1;
  r.commit = DEVICE_SETTINGS_COMMIT;
  r.crc = deviceSettingsCrc(&r, offsetof(device_settings_record_t, crc));
  return r;
}
int main(void)
{
  assert(deviceSettingsCrc("123456789", 9) == 0xcbf43926U);
  device_settings_record_t a = make(7), b = make(8), partial;
  assert(deviceSettingsSelectRecord(&a, &b) == 1);
  /* Every torn write prefix, including partial final commit, retains A. */
  for (size_t n = 0; n < sizeof(b); n++) {
    memset(&partial, 0xff, sizeof(partial));
    memcpy(&partial, &b, n);
    assert(deviceSettingsSelectRecord(&a, &partial) == 0);
  }
  for (size_t n = 0; n < sizeof(b); n++) {
    partial = b;
    ((uint8_t *)&partial)[n] ^= 1;
    assert(!deviceSettingsRecordValid(&partial));
    assert(deviceSettingsSelectRecord(&a, &partial) == 0);
  }
  a = make(0xffffffffU);
  b = make(0);
  assert(deviceSettingsSelectRecord(&a, &b) == 1);
  a = make(1);
  b = make(0xffffffffU);
  assert(deviceSettingsSelectRecord(&a, &b) == 0);
  memset(&a, 0xff, sizeof(a));
  memset(&b, 0xff, sizeof(b));
  assert(deviceSettingsSelectRecord(&a, &b) == -1);
  /* Mixed V1/V2 slots choose generation, preserving old zero and CAN identity. */
  a = make(10);
  uint8_t legacy[584] = {0};
  uint32_t header[] = {DEVICE_SETTINGS_MAGIC, 1, 11, 536};
  device_settings_t old = a.payload, decoded;
  old.can_offset = 16;
  old.zero_trim_rad = 0.4f;
  memcpy(legacy, header, 16);
  memcpy(legacy + 16, &old, 536);
  uint32_t crc = deviceSettingsCrc(legacy, 552);
  uint64_t commit = DEVICE_SETTINGS_COMMIT;
  memcpy(legacy + 552, &crc, 4);
  memcpy(legacy + 560, &commit, 8);
  assert(deviceSettingsRecordDecode(legacy, &decoded));
  assert(decoded.can_offset == 16 && decoded.zero_trim_rad == 0.4f);
  assert(decoded.mechanical_zero_rad == 0 && decoded.range_measured == 0);
  memcpy(&b, legacy, sizeof(b));
  assert(deviceSettingsSelectRecord(&a, &b) == 1);
  a = make(12);
  assert(deviceSettingsSelectRecord(&a, &b) == 0);
  deviceSettingsInit();
  device_settings_t settings = *deviceSettingsGet();
  assert(deviceSettingsValidate(&settings));
  settings.can_offset = 16;
  assert(deviceSettingsStage(&settings));
  assert(deviceSettingsCanOffset() == 0); /* Only reset changes bus identity. */
  settings.mechanical_zero_rad = 0.5f;
  settings.zero_trim_rad = 0.2f;
  settings.left_end_rad = -6.6f;
  settings.right_end_rad = 6.6f;
  settings.range_measured = 1;
  assert(deviceSettingsStage(&settings));
  assert(fabsf(deviceSettingsZeroTrimRad() - 0.7f) < 0.00001f);
  settings.left_end_rad = 0;
  assert(!deviceSettingsValidate(&settings));
  settings.left_end_rad = -6.6f;
  settings.zero_trim_rad = NAN;
  assert(!deviceSettingsValidate(&settings));
  settings.zero_trim_rad = 0;
  settings.lut[3] = -256;
  assert(!deviceSettingsValidate(&settings));
  settings.lut[3] = 0;
  settings.counts_per_turn = INFINITY;
  assert(!deviceSettingsValidate(&settings));
  puts("device settings: all tests passed");
  return 0;
}
