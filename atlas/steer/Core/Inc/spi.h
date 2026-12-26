/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    spi.h
  * @brief   This file contains all the function prototypes for
  *          the spi.c file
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
#ifndef __SPI_H__
#define __SPI_H__

#ifdef __cplusplus
extern "C" {
#endif

/* Includes ------------------------------------------------------------------*/
#include "main.h"

/* USER CODE BEGIN Includes */
#include <stdbool.h>
#include <stdint.h>

/* USER CODE END Includes */

extern SPI_HandleTypeDef hspi1;

/* USER CODE BEGIN Private defines */
#define MA732_ANGLE_BITS (16U)
#define MA732_ANGLE_MAX (1UL << MA732_ANGLE_BITS)
#define MA732_ANGLE_MASK (MA732_ANGLE_MAX - 1UL)
#define MA732_ELECTRICAL_COUNT (5461U)

/* USER CODE END Private defines */

void MX_SPI1_Init(void);

/* USER CODE BEGIN Prototypes */
typedef struct
{
  uint16_t raw;
  uint16_t corrected_raw;
  uint16_t previous_raw;
  uint16_t electrical_raw;
  int16_t delta;
  int16_t diff_min;
  int16_t diff_max;
  uint16_t diff_min_raw;
  uint16_t diff_max_raw;
  float output_radian;
  uint32_t successful_update_count;
  uint32_t transfer_error_count;
} ma732_t;

extern ma732_t ma732;

bool ma732ReadRaw(uint16_t *raw);
bool ma732Update(void);
uint16_t ma732GetRaw(void);
uint16_t ma732GetCorrectedRaw(void);
int16_t ma732GetDelta(void);
uint16_t ma732GetElectricalRaw(void);
float ma732GetAngleRad(void);
uint8_t ma732ReadRegister(uint8_t address);
uint8_t ma732WriteRegister(uint8_t address, uint8_t value);
void ma732ResetDiffStats(void);

/* USER CODE END Prototypes */

#ifdef __cplusplus
}
#endif

#endif /* __SPI_H__ */

