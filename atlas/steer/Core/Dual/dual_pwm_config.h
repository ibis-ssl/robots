/* Fixed V4 PWM timing shared by timer setup and the final motor output boundary. */
#ifndef DUAL_PWM_CONFIG_H
#define DUAL_PWM_CONFIG_H
#define DUAL_PWM_TIMER_HZ 168000000U
#define DUAL_PWM_HZ 20000U
#define DUAL_PWM_PERIOD_COUNTS (DUAL_PWM_TIMER_HZ / DUAL_PWM_HZ)
#include "dual_current_average.h"
#define DUAL_ADC_PERIOD_COUNTS (DUAL_PWM_PERIOD_COUNTS / DUAL_CURRENT_PHASES)
#define DUAL_PWM_ADC_TRIGGER_COUNTS (DUAL_ADC_PERIOD_COUNTS / 2U)
_Static_assert(DUAL_PWM_PERIOD_COUNTS % DUAL_CURRENT_PHASES == 0, "uniform ADC phases");
_Static_assert(DUAL_PWM_HZ == DUAL_CURRENT_PWM_PER_FRAME * 2000U, "0.5 ms ADC frames");
_Static_assert(DUAL_PWM_TIMER_HZ % DUAL_PWM_HZ == 0, "exact PWM divider");
_Static_assert(DUAL_PWM_PERIOD_COUNTS <= 65535U, "16-bit PWM period and stopped CCR");
_Static_assert(DUAL_PWM_ADC_TRIGGER_COUNTS < DUAL_ADC_PERIOD_COUNTS, "ADC trigger within slot");
#endif
