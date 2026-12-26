/* Host registers for exercising the real V4 motor output boundary. */
#ifndef DUAL_OUTPUT_TEST_HAL_H
#define DUAL_OUTPUT_TEST_HAL_H
#include "dual_control.h"
typedef struct
{
  uint32_t CR1, CCR1, CCR2;
} TIM_TypeDef;
typedef struct
{
  uint32_t DHR12R1, DHR12R2;
} test_dac_t;
extern TIM_TypeDef test_tim1, test_tim15;
extern test_dac_t test_dac;
#define TIM1 (&test_tim1)
#define TIM15 (&test_tim15)
#define DAC1 (&test_dac)
#define TIM_CR1_UDIS 2U
uint32_t HAL_GetTick(void);
void dualBoardInitMotorDirection(uint32_t uid0, uint32_t uid1, uint32_t uid2);
void dualBoardOutput(const dual_control_t * c);
#endif
