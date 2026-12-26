/* 個体設定の保存形式、検証と不揮発A/B保存API。 */
#ifndef DEVICE_SETTINGS_H
#define DEVICE_SETTINGS_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#define DEVICE_SETTINGS_A 0x0801D000UL
#define DEVICE_SETTINGS_B 0x0801E000UL
#define DEVICE_SETTINGS_SLOT_SIZE 4096U
#define DEVICE_SETTINGS_MAGIC 0x53575432UL
#define DEVICE_SETTINGS_COMMIT 0x434F4D4D49545445ULL
#define DEVICE_SETTINGS_LUT_POINTS 256U
typedef struct
{
  uint32_t can_offset;
  float zero_trim_rad;
  float counts_per_turn;
  int32_t magnetic_direction;
  uint32_t calibrated;
  int16_t lut[256];
  uint32_t reserved;
  float mechanical_zero_rad;
  float left_end_rad;
  float right_end_rad;
  uint32_t range_measured;
} device_settings_t;
typedef struct
{
  uint32_t magic, version, generation, payload_size;
  device_settings_t payload;
  uint32_t crc, reserved;
  uint64_t commit;
} device_settings_record_t;
_Static_assert(sizeof(device_settings_t) == 552U, "settings payload");
_Static_assert(sizeof(device_settings_record_t) == 584U, "settings record");
uint32_t deviceSettingsCrc(const void * data, size_t size);
bool deviceSettingsValidate(const device_settings_t * settings);
bool deviceSettingsRecordDecode(const void * record, device_settings_t * settings);
bool deviceSettingsRecordValid(const device_settings_record_t * record);
int deviceSettingsSelectRecord(const device_settings_record_t * a, const device_settings_record_t * b);
void deviceSettingsInit(void);
const device_settings_t * deviceSettingsGet(void);
bool deviceSettingsStage(const device_settings_t * settings);
bool deviceSettingsSave(void);
uint16_t deviceSettingsCanOffset(void);
float deviceSettingsZeroTrimRad(void);
bool deviceSettingsStoredValid(void);
#endif
