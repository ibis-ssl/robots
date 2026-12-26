/* Sum complete interleaved ADC frames and maintain an O(1) display moving average. */
#include "dual_current_average.h"
#include <string.h>
void dualCurrentSum(const volatile uint16_t * samples, uint32_t sum[3])
{
  uint32_t m0 = 0, m1 = 0, battery = 0;
  for (unsigned n = 0; n < DUAL_CURRENT_SAMPLES; n++) {
    m0 += samples[3U * n];
    m1 += samples[3U * n + 1U];
    battery += samples[3U * n + 2U];
  }
  sum[0] = m0; sum[1] = m1; sum[2] = battery;
}
void dualCurrentAverageReset(dual_current_average_t * average)
{
  memset(average, 0, sizeof *average);
}
void dualCurrentAveragePush(dual_current_average_t * average, const uint32_t sum[3])
{
  for (unsigned i = 0; i < 2; i++) {
    average->total[i] -= average->history[average->next][i];
    average->history[average->next][i] = sum[i];
    average->total[i] += sum[i];
  }
  if (average->count < DUAL_CURRENT_DISPLAY_FRAMES) average->count++;
  if (++average->next == DUAL_CURRENT_DISPLAY_FRAMES) average->next = 0;
}
