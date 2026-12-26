/* J4/J10のNXFT15XH103FAを12 bit ADC値から摂氏に換算する。 */
#ifndef DUAL_THERMISTOR_H
#define DUAL_THERMISTOR_H
#include <math.h>
#include <stdint.h>

static inline float dualThermistorC(uint16_t raw)
{
  /* Murata R44E NXFT15XH103、−40～125 ℃、5 ℃刻み。
     10 kΩプルアップの分圧値 round(4095 * Rntc / (10000 + Rntc))。 */
  static const uint16_t adc[] = {
    3898, 3838, 3766, 3679, 3576, 3457, 3321, 3168, 3001, 2822, 2633, 2438,
    2242, 2048, 1858, 1678, 1507, 1349, 1203, 1070, 951, 843, 747, 662,
    587, 520, 461, 410, 364, 324, 289, 258, 231, 207
  };
  unsigned lo = 0, hi = sizeof adc / sizeof adc[0] - 1;
  if (raw > adc[lo] || raw < adc[hi]) return NAN;
  while (hi - lo > 1) {
    unsigned mid = (lo + hi) / 2;
    if (raw > adc[mid]) hi = mid;
    else lo = mid;
  }
  return -40.0f + 5.0f * (lo + (float)(adc[lo] - raw) / (adc[lo] - adc[hi]));
}
#endif
