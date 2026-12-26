/*
 * dac.h
 * DAC1とDRV8231A VREF電流制限制御の公開インターフェースを定義する。
 */
#ifndef __DAC_H__
#define __DAC_H__

#include "main.h"
#include <stdbool.h>

#define DRV8231_VREF_MAX_MV     (3300U)
#define DRV8231_VREF_DEFAULT_MV (3300U)

extern DAC_HandleTypeDef hdac1;

void MX_DAC1_Init(void);
void drv8231SetCurrentLimitVrefMv(uint16_t vref_mv);
uint16_t drv8231GetCurrentLimitVrefMv(void);
void motorEnable(void);
void motorDisable(void);
bool motorIsEnabled(void);

#endif /* __DAC_H__ */
