/* V4設定はboard_idと旧更新offsetを別々に保持し、軸設定とA/B永続化を管理する。 */
#ifndef DUAL_SETTINGS_H
#define DUAL_SETTINGS_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
/* 設定形式はブートの設定読込みにも影響する。配置変更時は Boot/update_protocol.h
 * と Script/fw_image.py の設定退避範囲も照合する。 */
#define DUAL_HW 0x34444344UL
#define DUAL_SETTINGS_VERSION 6U
#define DUAL_BOARD_UNASSIGNED UINT32_MAX
#define DUAL_AXIS_COUNT 2U
#define DUAL_SETTINGS_A 0x0801D000UL
#define DUAL_SETTINGS_B 0x0801E000UL
#define DUAL_SETTINGS_MAGIC 0x53575432UL
#define DUAL_SETTINGS_COMMIT 0x434F4D4D49545445ULL
#define DUAL_SETTINGS_EXTENDED_OFFSET 2048U
typedef struct
{
  float counts_per_turn, zero_trim, mechanical_zero, left_end, right_end;
  int32_t magnetic_direction, encoder_direction, motor_direction;
  uint32_t calibrated, range_measured;
  float kp, ki, kd, current_limit;
  int16_t lut[256];
} dual_axis_settings_t;
/* ゲインは%Duty単位のfloat、不感帯は0.1°、最低Dutyは0.5%単位。 */
typedef struct {
  float kp, ki, kd;
  uint8_t deadband, min_duty;
  uint16_t reserved;
} dual_steering_t;
typedef struct
{
  uint32_t hardware, can_offset, enabled_mask, commissioned;
  dual_axis_settings_t axis[2];
  uint32_t board_id, board_reserved;
  dual_steering_t steering[2];
} dual_settings_t;
typedef struct
{
  uint32_t magic, version, generation, size;
  dual_settings_t payload;
  uint32_t crc, reserved;
  uint64_t commit;
} dual_settings_record_t;
_Static_assert(sizeof(dual_axis_settings_t) == 568, "axis settings wire layout");
_Static_assert(sizeof(dual_steering_t) == 16, "steering settings wire layout");
_Static_assert(offsetof(dual_settings_t, steering) == 1160, "legacy V4 payload prefix");
_Static_assert(sizeof(dual_settings_t) == 1192, "board settings wire layout");
_Static_assert(sizeof(dual_settings_record_t) == 1224, "record layout");
_Static_assert(offsetof(dual_settings_t, board_id) == 1152, "legacy V3 payload prefix");
_Static_assert(DUAL_SETTINGS_EXTENDED_OFFSET + sizeof(dual_settings_record_t) <= 4096, "settings page capacity");
_Static_assert(offsetof(dual_settings_record_t, commit) % 8 == 0, "commit alignment");
uint32_t dualCrc(const void * data, size_t size);
void dualSettingsDefaults(dual_settings_t * s);
bool dualSettingsValidate(const dual_settings_t * s);
bool dualSteeringValid(const dual_steering_t *settings);
/* 制御割込みを止めた状態でのみ呼ぶ。 */
void dualSettingsSetSteering(const dual_steering_t *settings);
bool dualSettingsDecode(const void * record, dual_settings_t * s, uint32_t * generation);
bool dualSettingsPageDecode(const void * page, dual_settings_t * s, uint32_t * generation);
bool dualSettingsLegacyOffset(const void * record, uint16_t * offset, uint32_t * generation);
void dualSettingsInit(void);
const dual_settings_t * dualSettingsGet(void);
/* Called only while control timer is stopped and all outputs are inhibited. */
bool dualSettingsStage(const dual_settings_t * s);
bool dualSettingsSave(void);
uint16_t dualSettingsOffset(void);
uint32_t dualSettingsBoardId(void);
bool dualSettingsStored(void);
bool dualSettingsMigrationRequired(void);
#endif
