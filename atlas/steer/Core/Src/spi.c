/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    spi.c
  * @brief   Configures SPI1 and provides MA732 angle sensor access.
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
/* Includes ------------------------------------------------------------------*/
#include "spi.h"

/* USER CODE BEGIN 0 */
#include "ma732_correction.h"
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>

#define MA732_SPI_TIMEOUT_LOOP (1000U) /* 故障時もmainの1 kHz処理を長時間占有しない。 */
#define MA732_READ_REGISTER_CMD (0x2U)
#define MA732_WRITE_REGISTER_CMD (0x4U)
#define MA732_REGISTER_ADDRESS_MASK (0x1FU)
#define MA732_NSS_PIN (GPIO_PIN_0)
#define MA732_NSS_GPIO GPIOB
#define MA732_TWO_PI (2.0f * (float)M_PI)

ma732_t ma732 = {
  .diff_min = INT16_MAX,
};

/* USER CODE END 0 */

SPI_HandleTypeDef hspi1;

/* SPI1 init function */
void MX_SPI1_Init(void)
{

  /* USER CODE BEGIN SPI1_Init 0 */

  /* USER CODE END SPI1_Init 0 */

  /* USER CODE BEGIN SPI1_Init 1 */

  /* USER CODE END SPI1_Init 1 */
  hspi1.Instance = SPI1;
  hspi1.Init.Mode = SPI_MODE_MASTER;
  hspi1.Init.Direction = SPI_DIRECTION_2LINES;
  hspi1.Init.DataSize = SPI_DATASIZE_16BIT;
  hspi1.Init.CLKPolarity = SPI_POLARITY_HIGH;
  hspi1.Init.CLKPhase = SPI_PHASE_2EDGE;
  hspi1.Init.NSS = SPI_NSS_SOFT;
  hspi1.Init.BaudRatePrescaler = SPI_BAUDRATEPRESCALER_16;
  hspi1.Init.FirstBit = SPI_FIRSTBIT_MSB;
  hspi1.Init.TIMode = SPI_TIMODE_DISABLE;
  hspi1.Init.CRCCalculation = SPI_CRCCALCULATION_DISABLE;
  hspi1.Init.CRCPolynomial = 7;
  hspi1.Init.CRCLength = SPI_CRC_LENGTH_DATASIZE;
  hspi1.Init.NSSPMode = SPI_NSS_PULSE_DISABLE;
  if (HAL_SPI_Init(&hspi1) != HAL_OK)
  {
    Error_Handler();
  }
  __HAL_SPI_ENABLE(&hspi1);
  /* USER CODE BEGIN SPI1_Init 2 */

  /* USER CODE END SPI1_Init 2 */

}

void HAL_SPI_MspInit(SPI_HandleTypeDef* spiHandle)
{

  GPIO_InitTypeDef GPIO_InitStruct = {0};
  if(spiHandle->Instance==SPI1)
  {
  /* USER CODE BEGIN SPI1_MspInit 0 */

  /* USER CODE END SPI1_MspInit 0 */
    /* SPI1 clock enable */
    __HAL_RCC_SPI1_CLK_ENABLE();

    __HAL_RCC_GPIOA_CLK_ENABLE();
    /**SPI1 GPIO Configuration
    PA5     ------> SPI1_SCK
    PA6     ------> SPI1_MISO
    PA7     ------> SPI1_MOSI
    */
    GPIO_InitStruct.Pin = GPIO_PIN_5|GPIO_PIN_6|GPIO_PIN_7;
    GPIO_InitStruct.Mode = GPIO_MODE_AF_PP;
    GPIO_InitStruct.Pull = GPIO_NOPULL;
    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;
    GPIO_InitStruct.Alternate = GPIO_AF5_SPI1;
    HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);

  /* USER CODE BEGIN SPI1_MspInit 1 */

  /* USER CODE END SPI1_MspInit 1 */
  }
}

void HAL_SPI_MspDeInit(SPI_HandleTypeDef* spiHandle)
{

  if(spiHandle->Instance==SPI1)
  {
  /* USER CODE BEGIN SPI1_MspDeInit 0 */

  /* USER CODE END SPI1_MspDeInit 0 */
    /* Peripheral clock disable */
    __HAL_RCC_SPI1_CLK_DISABLE();

    /**SPI1 GPIO Configuration
    PA5     ------> SPI1_SCK
    PA6     ------> SPI1_MISO
    PA7     ------> SPI1_MOSI
    */
    HAL_GPIO_DeInit(GPIOA, GPIO_PIN_5|GPIO_PIN_6|GPIO_PIN_7);

  /* USER CODE BEGIN SPI1_MspDeInit 1 */

  /* USER CODE END SPI1_MspDeInit 1 */
  }
}

/* USER CODE BEGIN 1 */
static bool ma732WaitFlag(uint32_t flag, FlagStatus state)
{
  uint32_t timeout = MA732_SPI_TIMEOUT_LOOP;

  while (__HAL_SPI_GET_FLAG(&hspi1, flag) != state) {
    if (--timeout == 0U) {
      ma732.transfer_error_count++;
      return false;
    }
  }

  return true;
}

static bool ma732Transfer16(uint16_t tx, uint16_t *rx)
{
  uint16_t received;

  if ((hspi1.Instance->CR1 & SPI_CR1_SPE) == 0U) {
    __HAL_SPI_ENABLE(&hspi1);
  }

  MA732_NSS_GPIO->BSRR = (uint32_t)MA732_NSS_PIN << 16U;

  if (!ma732WaitFlag(SPI_FLAG_TXE, SET)) {
    MA732_NSS_GPIO->BSRR = MA732_NSS_PIN;
    return false;
  }
  hspi1.Instance->DR = tx;

  if (!ma732WaitFlag(SPI_FLAG_RXNE, SET)) {
    MA732_NSS_GPIO->BSRR = MA732_NSS_PIN;
    return false;
  }
  received = (uint16_t)hspi1.Instance->DR;

  if (!ma732WaitFlag(SPI_FLAG_BSY, RESET)) {
    MA732_NSS_GPIO->BSRR = MA732_NSS_PIN;
    return false;
  }

  MA732_NSS_GPIO->BSRR = MA732_NSS_PIN;

  if (__HAL_SPI_GET_FLAG(&hspi1, SPI_FLAG_OVR) != RESET) {
    __HAL_SPI_CLEAR_OVRFLAG(&hspi1);
    ma732.transfer_error_count++;
    return false;
  }

  if (rx != NULL) {
    *rx = received;
  }

  return true;
}

static void ma732UpdateDiff(void)
{
  int32_t diff = (int32_t)ma732.previous_raw - (int32_t)ma732.raw;

  if (diff < -((int32_t)MA732_ANGLE_MAX / 2)) {
    diff += (int32_t)MA732_ANGLE_MAX;
  } else if (diff > ((int32_t)MA732_ANGLE_MAX / 2)) {
    diff -= (int32_t)MA732_ANGLE_MAX;
  }

  ma732.delta = (int16_t)diff;

  if (abs((int)ma732.diff_max) < abs((int)ma732.delta)) {
    ma732.diff_max = ma732.delta;
    ma732.diff_max_raw = ma732.raw;
  }
  if (abs((int)ma732.diff_min) > abs((int)ma732.delta)) {
    ma732.diff_min = ma732.delta;
    ma732.diff_min_raw = ma732.raw;
  }
}

bool ma732ReadRaw(uint16_t *raw)
{
  uint16_t value = 0U;

  if (raw == NULL) {
    return false;
  }

  if (!ma732Transfer16(0x0000U, &value)) {
    return false;
  }

  *raw = value;
  return true;
}

bool ma732Update(void)
{
  uint16_t raw = 0U;

  if (!ma732ReadRaw(&raw)) {
    return false;
  }

  if (ma732.successful_update_count == 0U) {
    ma732.previous_raw = raw;
    ma732.raw = raw;
  } else {
    ma732.previous_raw = ma732.raw;
    ma732.raw = raw;
  }
  ma732.corrected_raw = ma732CorrectRaw(ma732.raw);
  ma732.electrical_raw = (uint16_t)(MA732_ELECTRICAL_COUNT - ((uint32_t)ma732.corrected_raw % MA732_ELECTRICAL_COUNT));
  if (ma732.electrical_raw >= MA732_ELECTRICAL_COUNT) {
    ma732.electrical_raw = 0U;
  }
  ma732.output_radian = (float)ma732.electrical_raw * (MA732_TWO_PI / (float)MA732_ELECTRICAL_COUNT);
  if (ma732.successful_update_count == 0U) {
    ma732.delta = 0;
  } else {
    ma732UpdateDiff();
  }
  ma732.successful_update_count++;
  return true;
}

uint16_t ma732GetRaw(void)
{
  return ma732.raw;
}

uint16_t ma732GetCorrectedRaw(void)
{
  return ma732.corrected_raw;
}

int16_t ma732GetDelta(void)
{
  return ma732.delta;
}

uint16_t ma732GetElectricalRaw(void)
{
  return ma732.electrical_raw;
}

float ma732GetAngleRad(void)
{
  return ma732.output_radian;
}

uint8_t ma732ReadRegister(uint8_t address)
{
  uint16_t response = 0U;
  const uint16_t command = (uint16_t)((MA732_READ_REGISTER_CMD << 13U) |
                                     ((uint16_t)(address & MA732_REGISTER_ADDRESS_MASK) << 8U));

  if (!ma732Transfer16(command, NULL)) {
    return 0U;
  }
  if (!ma732Transfer16(0x0000U, &response)) {
    return 0U;
  }

  return (uint8_t)(response >> 8U);
}

uint8_t ma732WriteRegister(uint8_t address, uint8_t value)
{
  uint16_t response = 0U;
  const uint16_t command = (uint16_t)((MA732_WRITE_REGISTER_CMD << 13U) |
                                     ((uint16_t)(address & MA732_REGISTER_ADDRESS_MASK) << 8U) |
                                     value);

  if (!ma732Transfer16(command, NULL)) {
    return 0U;
  }
  HAL_Delay(20U);
  if (!ma732Transfer16(0x0000U, &response)) {
    return 0U;
  }

  return (uint8_t)(response >> 8U);
}

void ma732ResetDiffStats(void)
{
  ma732.delta = 0;
  ma732.diff_min = INT16_MAX;
  ma732.diff_max = 0;
  ma732.diff_min_raw = ma732.raw;
  ma732.diff_max_raw = ma732.raw;
}

/* USER CODE END 1 */

