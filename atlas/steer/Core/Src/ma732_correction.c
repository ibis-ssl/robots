/* 個体設定の循環256点LUTで磁気角を補正する。Flashへ固定校正値を含めない。 */
#include "ma732_correction.h"

#include "device_settings.h"
void ma732CorrectionInit(void)
{
}
uint16_t ma732CorrectRaw(uint16_t raw)
{
  const device_settings_t * s = deviceSettingsGet();
  if (!s->calibrated) return raw;
  unsigned index = raw >> 8;
  int32_t a = s->lut[index], b = s->lut[(index + 1) & 255];
  return (uint16_t)((int32_t)raw + a + ((b - a) * (raw & 255)) / 256);
}
bool ma732CorrectionFlashValid(void)
{
  return deviceSettingsGet()->calibrated != 0;
}
uint32_t ma732CorrectionFlashCrc(void)
{
  return deviceSettingsCrc(deviceSettingsGet()->lut, 512);
}
