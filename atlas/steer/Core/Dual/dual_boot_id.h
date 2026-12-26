/* 起動時だけシルク0/1を判定し、CAN初期化前に保存済みの基板IDを確定する。 */
#ifndef DUAL_BOOT_ID_H
#define DUAL_BOOT_ID_H
#include "dual_settings.h"

enum { DUAL_BOOT_SAMPLES = 5 };
static inline const char *dualBootSelectId(const uint8_t samples[DUAL_BOOT_SAMPLES])
{
  unsigned keys = samples[0] & 3U;
  for (unsigned i = 1; i < DUAL_BOOT_SAMPLES; i++) {
    if ((samples[i] & 3U) != keys) return "unstable";
  }
  if (!keys) return "keep";
  if (keys == 3U) return "both";
  uint32_t id = keys - 1U;
  if (dualSettingsBoardId() == id) return "same";

  dual_settings_t candidate = *dualSettingsGet();
  candidate.board_id = id;
  if (!dualSettingsStage(&candidate)) return "failed";
  bool saved = dualSettingsSave();
  /* 失敗時もステージした値を破棄し、起動用IDと設定本体をFlashからそろえて読み戻す。 */
  dualSettingsInit();
  return saved && dualSettingsBoardId() == id ? "saved" : "failed";
}
#endif
