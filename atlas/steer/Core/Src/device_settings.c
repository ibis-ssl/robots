/* 個体設定をCRC・世代・最終確定語で検証し、停止中にA/Bへ交互保存する。 */
#include "device_settings.h"
#include "steering_config.h"

#include <math.h>
#include <string.h>
#ifndef DEVICE_SETTINGS_HOST_TEST
#include "stm32g4xx_hal.h"
#endif
static device_settings_t current;
static uint32_t generation, active_address;
static uint16_t boot_offset;
uint32_t deviceSettingsCrc(const void * data, size_t size)
{
  const uint8_t * p = data;
  uint32_t crc = 0xffffffffU;
  while (size--) {
    crc ^= *p++;
    for (unsigned i = 0; i < 8; i++) crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320U : 0);
  }
  return crc ^ 0xffffffffU;
}
bool deviceSettingsValidate(const device_settings_t * s)
{
  if (
    !s || (s->can_offset != 0 && s->can_offset != 16) || !isfinite(s->zero_trim_rad) || fabsf(s->zero_trim_rad) > 6.283185307f || !isfinite(s->counts_per_turn) || s->counts_per_turn < 300000.0f ||
    s->counts_per_turn > 500000.0f || (s->magnetic_direction != 1 && s->magnetic_direction != -1) || s->calibrated > 1 || s->reserved != 0)
    return false;
  if (!isfinite(s->mechanical_zero_rad) || fabsf(s->mechanical_zero_rad) > 6.283185307f ||
      !isfinite(s->left_end_rad) || !isfinite(s->right_end_rad) || s->range_measured > 1U) return false;
  if (s->range_measured && (s->left_end_rad >= 0.0f || s->right_end_rad <= 0.0f ||
      s->left_end_rad < -11.344640f || s->right_end_rad > 11.344640f)) return false;
  for (unsigned i = 0; i < 256; i++) {
    int32_t delta = (int32_t)s->lut[(i + 1) & 255] - s->lut[i];
    if (s->lut[i] < -8192 || s->lut[i] > 8192 || delta <= -256 || delta > 1024) return false;
  }
  return true;
}
/* V1 keeps its original CRC/commit offsets. Decode into V2 before validation. */
bool deviceSettingsRecordDecode(const void * record, device_settings_t * settings)
{
  if (!record) return false;
  const uint8_t * bytes = record;
  uint32_t header[4], crc, reserved;
  uint64_t commit;
  memcpy(header, bytes, sizeof(header));
  size_t size = header[1] == 1U ? 536U : sizeof(device_settings_t);
  if (header[0] != DEVICE_SETTINGS_MAGIC || (header[1] != 1U && header[1] != 2U) || header[3] != size) return false;
  memcpy(&crc, bytes + 16U + size, 4);
  memcpy(&reserved, bytes + 20U + size, 4);
  memcpy(&commit, bytes + 24U + size, 8);
  if (reserved || commit != DEVICE_SETTINGS_COMMIT || crc != deviceSettingsCrc(bytes, 16U + size)) return false;
  device_settings_t decoded = {0};
  memcpy(&decoded, bytes + 16U, size);
  if (!deviceSettingsValidate(&decoded)) return false;
  if (settings) *settings = decoded;
  return true;
}
bool deviceSettingsRecordValid(const device_settings_record_t * r)
{
  return deviceSettingsRecordDecode(r, NULL);
}
int deviceSettingsSelectRecord(const device_settings_record_t * a, const device_settings_record_t * b)
{
  bool av = deviceSettingsRecordValid(a), bv = deviceSettingsRecordValid(b);
  if (av && (!bv || (int32_t)(a->generation - b->generation) > 0)) return 0;
  return bv ? 1 : -1;
}
void deviceSettingsInit(void)
{
  memset(&current, 0, sizeof(current));
  current.counts_per_turn = STEERING_DEFAULT_COUNTS_PER_TURN;
  current.magnetic_direction = 1;
  generation = 0;
  active_address = 0;
#ifndef DEVICE_SETTINGS_HOST_TEST
  const device_settings_record_t *a = (const void *)DEVICE_SETTINGS_A, *b = (const void *)DEVICE_SETTINGS_B, *chosen = NULL;
  int selected = deviceSettingsSelectRecord(a, b);
  if (selected == 0) {
    chosen = a;
    active_address = DEVICE_SETTINGS_A;
  } else if (selected == 1) {
    chosen = b;
    active_address = DEVICE_SETTINGS_B;
  }
  if (chosen) {
    (void)deviceSettingsRecordDecode(chosen, &current);
    generation = chosen->generation;
  }
#endif
  boot_offset = (uint16_t)current.can_offset;
}
const device_settings_t * deviceSettingsGet(void)
{
  return &current;
}
bool deviceSettingsStage(const device_settings_t * s)
{
  if (!deviceSettingsValidate(s)) return false;
#ifndef DEVICE_SETTINGS_HOST_TEST
  uint32_t irq = __get_PRIMASK();
  __disable_irq();
#endif
  current = *s;
#ifndef DEVICE_SETTINGS_HOST_TEST
  __set_PRIMASK(irq);
#endif
  return true;
}
uint16_t deviceSettingsCanOffset(void)
{
  return boot_offset;
}
float deviceSettingsZeroTrimRad(void)
{
  return current.mechanical_zero_rad + current.zero_trim_rad;
}
bool deviceSettingsStoredValid(void)
{
  return active_address != 0;
}
bool deviceSettingsSave(void)
{
#ifndef DEVICE_SETTINGS_HOST_TEST
  device_settings_record_t record;
  memset(&record, 0, sizeof(record));
  record.magic = DEVICE_SETTINGS_MAGIC;
  record.version = 2;
  record.generation = generation + 1;
  record.payload_size = sizeof(current);
  record.payload = current;
  record.crc = deviceSettingsCrc(&record, offsetof(device_settings_record_t, crc));
  record.commit = DEVICE_SETTINGS_COMMIT;
  if (!deviceSettingsValidate(&current)) return false;
  uint32_t address = active_address == DEVICE_SETTINGS_A ? DEVICE_SETTINGS_B : DEVICE_SETTINGS_A;
  uint32_t page_size = FLASH_PAGE_SIZE, bank = FLASH_BANK_1, bank_base = FLASH_BASE;
#if defined(FLASH_OPTR_DBANK)
  if ((FLASH->OPTR & FLASH_OPTR_DBANK) == 0)
    page_size = FLASH_PAGE_SIZE_128_BITS;
  else if (address >= FLASH_BASE + FLASH_BANK_SIZE) {
    bank = FLASH_BANK_2;
    bank_base += FLASH_BANK_SIZE;
  }
#endif
  FLASH_EraseInitTypeDef erase = {0};
  erase.TypeErase = FLASH_TYPEERASE_PAGES;
  erase.Banks = bank;
  erase.Page = (address - bank_base) / page_size;
  erase.NbPages = DEVICE_SETTINGS_SLOT_SIZE / page_size;
  uint32_t error = 0;
  bool ok = false;
  if ((FLASH_SIZE != 0x20000UL && FLASH_SIZE != 0x40000UL) || HAL_FLASH_Unlock() != HAL_OK) return false;
  if (HAL_FLASHEx_Erase(&erase, &error) == HAL_OK) {
    ok = true;
    for (size_t offset = 0; offset < offsetof(device_settings_record_t, commit); offset += 8) {
      uint64_t word;
      memcpy(&word, (const uint8_t *)&record + offset, 8);
      if (HAL_FLASH_Program(FLASH_TYPEPROGRAM_DOUBLEWORD, address + offset, word) != HAL_OK) {
        ok = false;
        break;
      }
    }
    if (ok && memcmp((const void *)address, &record, offsetof(device_settings_record_t, commit)) != 0) ok = false;
    if (ok && HAL_FLASH_Program(FLASH_TYPEPROGRAM_DOUBLEWORD, address + offsetof(device_settings_record_t, commit), record.commit) != HAL_OK) ok = false;
  }
  (void)HAL_FLASH_Lock();
  /* Commit is the final doubleword: power loss leaves the previous slot valid. */
  if (ok && deviceSettingsRecordValid((const void *)address)) {
    active_address = address;
    generation = record.generation;
    return true;
  }
#endif
  return false;
}
