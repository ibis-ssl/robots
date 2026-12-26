/* V4設定の検証・保存とV3軸設定の読込み。旧更新offsetからboard_idを推定しない。 */
#include "dual_settings.h"

#include <math.h>
#include <string.h>
#ifndef DUAL_HOST_TEST
#include "stm32g4xx_hal.h"
#endif
static dual_settings_t current;
static uint32_t generation, active_address;
static uint16_t boot_offset;
static uint32_t boot_board_id;
static bool migration;
static const dual_steering_t steering_default = {5.0f, 0, .1f, 10, 16, 0};
static const dual_steering_t steering_low = {.5f, 0, .01f, 1, 0, 0};
static const dual_steering_t steering_high = {25.0f, 0, .5f, 50, 40, 0};
uint32_t dualCrc(const void * data, size_t size)
{
  const uint8_t * p = data;
  uint32_t crc = ~0U;
  while (size--) {
    crc ^= *p++;
    for (unsigned i = 0; i < 8; i++) crc = (crc >> 1) ^ ((0U - (crc & 1U)) & 0xedb88320U);
  }
  return ~crc;
}
void dualSettingsDefaults(dual_settings_t * s)
{
  memset(s, 0, sizeof(*s));
  s->hardware = DUAL_HW;
  s->board_id = DUAL_BOARD_UNASSIGNED;
  for (unsigned i = 0; i < 2; i++) {
    s->steering[i] = steering_default;
    dual_axis_settings_t * a = &s->axis[i];
    a->counts_per_turn = 387286.0f;
    a->magnetic_direction = a->encoder_direction = a->motor_direction = 1;
    a->kp = 5.0f;
    a->kd = 0.025f;
    a->left_end = -6.63225116f;
    a->right_end = 6.63225116f;
  }
}
static bool signValid(int32_t v)
{
  return v == 1 || v == -1;
}
bool dualSteeringValid(const dual_steering_t *s)
{
  return s->kp >= steering_low.kp && s->kp <= steering_high.kp && s->ki == 0 &&
         s->kd >= steering_low.kd && s->kd <= steering_high.kd &&
         s->deadband >= steering_low.deadband && s->deadband <= steering_high.deadband &&
         s->min_duty <= steering_high.min_duty && !s->reserved;
}
static void restoreSteeringDefaults(dual_steering_t *s)
{
  if (!(s->kp >= steering_low.kp && s->kp <= steering_high.kp)) s->kp=steering_default.kp;
  if (s->ki != 0) s->ki=steering_default.ki;
  if (!(s->kd >= steering_low.kd && s->kd <= steering_high.kd)) s->kd=steering_default.kd;
  if (s->deadband < steering_low.deadband || s->deadband > steering_high.deadband) s->deadband=steering_default.deadband;
  if (s->min_duty > steering_high.min_duty) s->min_duty=steering_default.min_duty;
  s->reserved=0;
}
void dualSettingsSetSteering(const dual_steering_t *settings)
{
  current.steering[0] = current.steering[1] = *settings;
}
bool dualSettingsValidate(const dual_settings_t * s)
{
  if (!s || s->hardware != DUAL_HW || (s->can_offset != 0 && s->can_offset != 16) || s->enabled_mask > 3 || s->commissioned > 1 ||
      (s->board_id > 1 && s->board_id != DUAL_BOARD_UNASSIGNED) || s->board_reserved) return false;
  for (unsigned i = 0; i < 2; i++) {
    if (!dualSteeringValid(&s->steering[i])) return false;
    const dual_axis_settings_t * a = &s->axis[i];
    if (
      !isfinite(a->counts_per_turn) || a->counts_per_turn < 300000 || a->counts_per_turn > 500000 || !isfinite(a->zero_trim) || fabsf(a->zero_trim) > 6.283186f || !isfinite(a->mechanical_zero) ||
      fabsf(a->mechanical_zero) > 6.283186f || !isfinite(a->left_end) || !isfinite(a->right_end) || a->left_end >= 0 || a->right_end <= 0 || a->left_end < -11.34464f || a->right_end > 11.34464f ||
      !signValid(a->magnetic_direction) || !signValid(a->encoder_direction) || !signValid(a->motor_direction) || a->calibrated > 1 || a->range_measured > 1 || !isfinite(a->kp) || a->kp < 0 ||
      a->kp > 100 || !isfinite(a->ki) || a->ki < 0 || a->ki > 100 || !isfinite(a->kd) || a->kd < 0 || a->kd > 10 || !isfinite(a->current_limit) || a->current_limit < 0 || a->current_limit > 2.0f)
      return false;
    for (unsigned j = 0; j < 256; j++) {
      int32_t d = (int32_t)a->lut[(j + 1) & 255] - a->lut[j];
      if (a->lut[j] < -8192 || a->lut[j] > 8192 || d <= -256 || d > 1024) return false;
    }
  }
  return true;
}
bool dualSettingsDecode(const void * record, dual_settings_t * s, uint32_t * gen)
{
  const dual_settings_record_t * r = record;
  /* V3/V4には既定値を補い、V5の固定小数点ゲインをfloatへ移行する。 */
  if(r && r->magic==DUAL_SETTINGS_MAGIC &&
     ((r->version==3 && r->size==1152) || (r->version==4 && r->size==1160) ||
      (r->version==5 && r->size==1176))) {
    const uint8_t *p=record;uint32_t crc,reserved;uint64_t commit;
    size_t end=16+r->size;
    memcpy(&crc,p+end,4);memcpy(&reserved,p+end+4,4);memcpy(&commit,p+end+8,8);
    if(reserved || commit!=DUAL_SETTINGS_COMMIT || crc!=dualCrc(p,end)) return false;
    dual_settings_t candidate;dualSettingsDefaults(&candidate);
    memcpy(&candidate,p+16,r->version==3?1152:1160);
    if(r->version==5) {
      for(unsigned i=0;i<2;i++) {
        const uint8_t *old=p+16+1160+8*i;
        uint16_t gains[3];
        memcpy(gains,old,sizeof gains);
        if(gains[0]>=1 && gains[0]<=5000 && gains[1]<=2000 && gains[2]<=1000 &&
           old[6]>=1 && old[6]<=100 && old[7]<=40) {
          candidate.steering[i]=(dual_steering_t){gains[0]/1000.0f,gains[1]/1000.0f,gains[2]/1000.0f,old[6],old[7],0};
          restoreSteeringDefaults(&candidate.steering[i]);
        }
      }
    }
    if(!dualSettingsValidate(&candidate)) return false;
    if(s)*s=candidate;
    if(gen)*gen=r->generation;
    return true;
  }
  if (
    !r || r->magic != DUAL_SETTINGS_MAGIC || r->version != DUAL_SETTINGS_VERSION || r->size != sizeof(r->payload) || r->reserved || r->commit != DUAL_SETTINGS_COMMIT ||
    r->crc != dualCrc(r, offsetof(dual_settings_record_t, crc)))
    return false;
  dual_settings_t candidate=r->payload;
  for(unsigned i=0;i<2;i++) restoreSteeringDefaults(&candidate.steering[i]);
  if(!dualSettingsValidate(&candidate)) return false;
  if (s) *s = candidate;
  if (gen) *gen = r->generation;
  return true;
}
bool dualSettingsLegacyOffset(const void * record, uint16_t * offset, uint32_t * gen)
{
  const uint8_t * p = record;
  uint32_t h[4], crc, reserved, off;
  uint64_t commit;
  if (!p) return false;
  memcpy(h, p, 16);
  unsigned size = h[1] == 1 ? 536 : 552;
  if (h[0] != DUAL_SETTINGS_MAGIC || (h[1] != 1 && h[1] != 2) || h[3] != size) return false;
  memcpy(&crc, p + 16 + size, 4);
  memcpy(&reserved, p + 20 + size, 4);
  memcpy(&commit, p + 24 + size, 8);
  memcpy(&off, p + 16, 4);
  if (reserved || commit != DUAL_SETTINGS_COMMIT || crc != dualCrc(p, 16 + size) || (off != 0 && off != 16)) return false;
  if (offset) *offset = (uint16_t)off;
  if (gen) *gen = h[2];
  return true;
}
bool dualSettingsPageDecode(const void *page,dual_settings_t *s,uint32_t *gen) {
  uint32_t prefix_gen;
  if(!dualSettingsDecode(page,NULL,&prefix_gen)) return false;
  const dual_settings_record_t *tail=(const void *)((const uint8_t *)page+DUAL_SETTINGS_EXTENDED_OFFSET);
  uint32_t tail_gen;
  if(tail->version>=4 && dualSettingsDecode(tail,s,&tail_gen) && tail_gen==prefix_gen &&
     !memcmp((const uint8_t *)page+16,&tail->payload,1152)) {
    if(gen)*gen=tail_gen;
    return true;
  }
  /* 旧V3アプリが保存したページでは追加領域を採用せず、IDを未設定に戻す。 */
  return dualSettingsDecode(page,s,gen);
}
void dualSettingsInit(void)
{
  dualSettingsDefaults(&current);
  generation = active_address = 0;
  migration = false;
#ifndef DUAL_HOST_TEST
  uint32_t ga = 0, gb = 0;
  const void *a = (const void *)DUAL_SETTINGS_A, *b = (const void *)DUAL_SETTINGS_B;
  bool av = dualSettingsPageDecode(a, NULL, &ga), bv = dualSettingsPageDecode(b, NULL, &gb);
  if (av || bv) {
    active_address = av && (!bv || (int32_t)(ga - gb) > 0) ? DUAL_SETTINGS_A : DUAL_SETTINGS_B;
    (void)dualSettingsPageDecode((const void *)active_address, &current, &generation);
  } else {
    uint16_t oa = 0, ob = 0;
    av = dualSettingsLegacyOffset(a, &oa, &ga);
    bv = dualSettingsLegacyOffset(b, &ob, &gb);
    if (av || bv) {
      bool use_a = av && (!bv || (int32_t)(ga - gb) > 0);
      current.can_offset = use_a ? oa : ob;
      generation = use_a ? ga : gb;
      active_address = use_a ? DUAL_SETTINGS_A : DUAL_SETTINGS_B;
      migration = true;
    }
  }
#endif
  boot_offset = (uint16_t)current.can_offset;
  boot_board_id = current.board_id;
}
const dual_settings_t * dualSettingsGet(void)
{
  return &current;
}
bool dualSettingsStage(const dual_settings_t * s)
{
  if (!dualSettingsValidate(s)) return false;
  current = *s;
  return true;
}
uint16_t dualSettingsOffset(void)
{
  return boot_offset;
}
uint32_t dualSettingsBoardId(void) { return boot_board_id; }
bool dualSettingsStored(void)
{
  return active_address != 0 && !migration;
}
bool dualSettingsMigrationRequired(void)
{
  return migration;
}
bool dualSettingsSave(void)
{
#ifndef DUAL_HOST_TEST
  dual_settings_record_t r = {0};
  r.magic = DUAL_SETTINGS_MAGIC;
  r.version = DUAL_SETTINGS_VERSION;
  r.generation = generation + 1;
  r.size = sizeof(current);
  r.payload = current;
  r.crc = dualCrc(&r, offsetof(dual_settings_record_t, crc));
  r.commit = DUAL_SETTINGS_COMMIT;
  /* 旧ブートが読む先頭V3レコードは最後にcommitし、V4末尾と同時に確定する。 */
  uint64_t shadow_words[148]={0};uint8_t *shadow=(void *)shadow_words;
  uint32_t header[4]={DUAL_SETTINGS_MAGIC,3,r.generation,1152};
  memcpy(shadow,header,16);memcpy(shadow+16,&current,1152);
  uint32_t shadow_crc=dualCrc(shadow,1168);memcpy(shadow+1168,&shadow_crc,4);
  if (!dualSettingsValidate(&current)) return false;
  uint32_t address = active_address == DUAL_SETTINGS_A ? DUAL_SETTINGS_B : DUAL_SETTINGS_A;
  uint32_t page_size = FLASH_PAGE_SIZE, bank = FLASH_BANK_1, base = FLASH_BASE;
  if (!(FLASH->OPTR & FLASH_OPTR_DBANK))
    page_size = FLASH_PAGE_SIZE_128_BITS;
  else if (address >= FLASH_BASE + FLASH_BANK_SIZE) {
    bank = FLASH_BANK_2;
    base += FLASH_BANK_SIZE;
  }
  FLASH_EraseInitTypeDef e = {0};
  e.TypeErase = FLASH_TYPEERASE_PAGES;
  e.Banks = bank;
  e.Page = (address - base) / page_size;
  e.NbPages = 4096 / page_size;
  uint32_t error;
  bool ok = false;
  if ((FLASH_SIZE != 0x20000 && FLASH_SIZE != 0x40000) || HAL_FLASH_Unlock() != HAL_OK) return false;
  if (HAL_FLASHEx_Erase(&e, &error) == HAL_OK) {
    ok = true;
    for (size_t i = 0; i < 1176; i += 8) {
      uint64_t v;
      memcpy(&v, shadow + i, 8);
      if (HAL_FLASH_Program(FLASH_TYPEPROGRAM_DOUBLEWORD, address + i, v) != HAL_OK) {
        ok = false;
        break;
      }
    }
    for(size_t i=0;ok && i<sizeof r;i+=8) {
      uint64_t v;memcpy(&v,(const uint8_t *)&r+i,8);
      if(HAL_FLASH_Program(FLASH_TYPEPROGRAM_DOUBLEWORD,address+DUAL_SETTINGS_EXTENDED_OFFSET+i,v)!=HAL_OK) ok=false;
    }
    if(ok && (memcmp((const void *)address,shadow,1176) ||
       memcmp((const void *)(address+DUAL_SETTINGS_EXTENDED_OFFSET),&r,sizeof r))) ok=false;
    if(ok && HAL_FLASH_Program(FLASH_TYPEPROGRAM_DOUBLEWORD,address+1176,r.commit)!=HAL_OK) ok=false;
  }
  HAL_FLASH_Lock();
  if (ok && !memcmp((const void *)(address+DUAL_SETTINGS_EXTENDED_OFFSET),&r,sizeof r) &&
      dualSettingsPageDecode((const void *)address, NULL, NULL)) {
    active_address = address;
    generation = r.generation;
    migration = false;
    return true;
  }
#endif
  return false;
}
