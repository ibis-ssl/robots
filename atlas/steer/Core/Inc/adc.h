/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    adc.h
  * @brief   This file contains all the function prototypes for
  *          the adc.c file
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Define to prevent recursive inclusion -------------------------------------*/
#ifndef __ADC_H__
#define __ADC_H__

#ifdef __cplusplus
extern "C" {
#endif

/* Includes ------------------------------------------------------------------*/
#include "main.h"

/* USER CODE BEGIN Includes */
#include <stdbool.h>
#include <stdint.h>

/* USER CODE END Includes */

extern ADC_HandleTypeDef hadc1;
extern ADC_HandleTypeDef hadc2;
extern DMA_HandleTypeDef hdma_adc1;
extern DMA_HandleTypeDef hdma_adc2;

/* USER CODE BEGIN Private defines */
#define ADC_SLOW_INPUT_COUNT (2U)
#define ADC_CURRENT_INPUT_COUNT (1U)
#define ADC_INPUT_VALID_BATTERY (1U << 0)
#define ADC_INPUT_VALID_CURRENT (1U << 1)
#define ADC_INPUT_VALID_TEMPERATURE (1U << 2)

/* USER CODE END Private defines */

void MX_ADC1_Init(void);
void MX_ADC2_Init(void);

/* USER CODE BEGIN Prototypes */
typedef struct
{
  uint16_t battery_voltage_raw;
  uint16_t motor_current_raw;
  uint16_t motor_temperature_raw;
} adc_inputs_t;
bool adcStartDma(void);
bool adcReadInputs(adc_inputs_t *inputs);
uint8_t adcPollFreshInputs(adc_inputs_t *inputs);

/* USER CODE END Prototypes */

#ifdef __cplusplus
}
#endif

#endif /* __ADC_H__ */

