/* PWM-spanning ADC block sums and a bounded 20 ms current display average. */
#ifndef DUAL_CURRENT_AVERAGE_H
#define DUAL_CURRENT_AVERAGE_H
#include <stdint.h>
#define DUAL_CURRENT_PHASES 16U
#define DUAL_CURRENT_PWM_PER_FRAME 10U
#define DUAL_CURRENT_SAMPLES (DUAL_CURRENT_PHASES * DUAL_CURRENT_PWM_PER_FRAME)
#define DUAL_CURRENT_RANKS 3U
#define DUAL_CURRENT_HALF_WORDS (DUAL_CURRENT_SAMPLES * DUAL_CURRENT_RANKS)
#define DUAL_CURRENT_RING_WORDS (2U * DUAL_CURRENT_HALF_WORDS)
#define DUAL_CURRENT_DISPLAY_FRAMES 40U
typedef struct {
  uint32_t history[DUAL_CURRENT_DISPLAY_FRAMES][2], total[2];
  unsigned count, next;
} dual_current_average_t;
void dualCurrentSum(const volatile uint16_t * samples, uint32_t sum[3]);
void dualCurrentAverageReset(dual_current_average_t * average);
void dualCurrentAveragePush(dual_current_average_t * average, const uint32_t sum[3]);
#endif
