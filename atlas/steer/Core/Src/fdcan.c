/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    fdcan.c
  * @brief   Configures FDCAN1 and provides polling CAN send/receive helpers.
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
#include "fdcan.h"
#include "can_control.h"
#include "device_settings.h"

/* USER CODE BEGIN 0 */
#include <string.h>

/* USER CODE END 0 */

FDCAN_HandleTypeDef hfdcan1;

/* FDCAN1 init function */
void MX_FDCAN1_Init(void)
{

  /* USER CODE BEGIN FDCAN1_Init 0 */

  /* USER CODE END FDCAN1_Init 0 */

  /* USER CODE BEGIN FDCAN1_Init 1 */

  /* USER CODE END FDCAN1_Init 1 */
  hfdcan1.Instance = FDCAN1;
  hfdcan1.Init.ClockDivider = FDCAN_CLOCK_DIV1;
  hfdcan1.Init.FrameFormat = FDCAN_FRAME_CLASSIC;
  hfdcan1.Init.Mode = FDCAN_MODE_NORMAL;
  hfdcan1.Init.AutoRetransmission = DISABLE;
  hfdcan1.Init.TransmitPause = DISABLE;
  hfdcan1.Init.ProtocolException = DISABLE;
  hfdcan1.Init.NominalPrescaler = 4;
  hfdcan1.Init.NominalSyncJumpWidth = 1;
  hfdcan1.Init.NominalTimeSeg1 = 20;
  hfdcan1.Init.NominalTimeSeg2 = 21;
  hfdcan1.Init.DataPrescaler = 2;
  hfdcan1.Init.DataSyncJumpWidth = 1;
  hfdcan1.Init.DataTimeSeg1 = 3;
  hfdcan1.Init.DataTimeSeg2 = 4;
  hfdcan1.Init.StdFiltersNbr = 2;
  hfdcan1.Init.ExtFiltersNbr = 0;
  hfdcan1.Init.TxFifoQueueMode = FDCAN_TX_FIFO_OPERATION;
  if (HAL_FDCAN_Init(&hfdcan1) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN FDCAN1_Init 2 */

  /* USER CODE END FDCAN1_Init 2 */

}

void HAL_FDCAN_MspInit(FDCAN_HandleTypeDef* fdcanHandle)
{

  GPIO_InitTypeDef GPIO_InitStruct = {0};
  RCC_PeriphCLKInitTypeDef PeriphClkInit = {0};
  if(fdcanHandle->Instance==FDCAN1)
  {
  /* USER CODE BEGIN FDCAN1_MspInit 0 */

  /* USER CODE END FDCAN1_MspInit 0 */

  /** Initializes the peripherals clocks
  */
    PeriphClkInit.PeriphClockSelection = RCC_PERIPHCLK_FDCAN;
    PeriphClkInit.FdcanClockSelection = RCC_FDCANCLKSOURCE_PCLK1;
    if (HAL_RCCEx_PeriphCLKConfig(&PeriphClkInit) != HAL_OK)
    {
      Error_Handler();
    }

    /* FDCAN1 clock enable */
    __HAL_RCC_FDCAN_CLK_ENABLE();

    __HAL_RCC_GPIOA_CLK_ENABLE();
    /**FDCAN1 GPIO Configuration
    PA11     ------> FDCAN1_RX
    PA12     ------> FDCAN1_TX
    */
    GPIO_InitStruct.Pin = GPIO_PIN_11|GPIO_PIN_12;
    GPIO_InitStruct.Mode = GPIO_MODE_AF_PP;
    GPIO_InitStruct.Pull = GPIO_NOPULL;
    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
    GPIO_InitStruct.Alternate = GPIO_AF9_FDCAN1;
    HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);

  /* USER CODE BEGIN FDCAN1_MspInit 1 */

  /* USER CODE END FDCAN1_MspInit 1 */
  }
}

void HAL_FDCAN_MspDeInit(FDCAN_HandleTypeDef* fdcanHandle)
{

  if(fdcanHandle->Instance==FDCAN1)
  {
  /* USER CODE BEGIN FDCAN1_MspDeInit 0 */

  /* USER CODE END FDCAN1_MspDeInit 0 */
    /* Peripheral clock disable */
    __HAL_RCC_FDCAN_CLK_DISABLE();

    /**FDCAN1 GPIO Configuration
    PA11     ------> FDCAN1_RX
    PA12     ------> FDCAN1_TX
    */
    HAL_GPIO_DeInit(GPIOA, GPIO_PIN_11|GPIO_PIN_12);

  /* USER CODE BEGIN FDCAN1_MspDeInit 1 */

  /* USER CODE END FDCAN1_MspDeInit 1 */
  }
}

/* USER CODE BEGIN 1 */
static uint32_t canLengthToDlc(uint8_t length)
{
  if (length > CAN_MAX_DATA_LENGTH) {
    length = CAN_MAX_DATA_LENGTH;
  }
  return (uint32_t)length;
}

static uint8_t canDlcToLength(uint32_t dlc)
{
  if (dlc > FDCAN_DLC_BYTES_8) {
    return CAN_MAX_DATA_LENGTH;
  }
  return (uint8_t)dlc;
}

bool canStart(void)
{
  FDCAN_FilterTypeDef filter = {0};
  filter.IdType = FDCAN_STANDARD_ID;
  filter.FilterIndex = 0U;
  filter.FilterType = FDCAN_FILTER_RANGE;
  filter.FilterConfig = FDCAN_FILTER_TO_RXFIFO0;
  filter.FilterID1 = CAN_CONTROL_BASE_ID + deviceSettingsCanOffset();
  filter.FilterID2 = CAN_ANGLE_COMMAND_ID + deviceSettingsCanOffset();
  if (HAL_FDCAN_ConfigFilter(&hfdcan1, &filter) != HAL_OK) return false;
  filter.FilterIndex = 1U;
  filter.FilterID1 = 0x600U + deviceSettingsCanOffset();
  filter.FilterID2 = 0x601U + deviceSettingsCanOffset();
  if (HAL_FDCAN_ConfigFilter(&hfdcan1, &filter) != HAL_OK) return false;
  if (HAL_FDCAN_ConfigGlobalFilter(&hfdcan1,
                                   FDCAN_REJECT,
                                   FDCAN_REJECT,
                                   FDCAN_REJECT_REMOTE,
                                   FDCAN_REJECT_REMOTE) != HAL_OK) {
    return false;
  }

  if (HAL_FDCAN_ActivateNotification(&hfdcan1, FDCAN_IT_RX_FIFO0_NEW_MESSAGE |
      FDCAN_IT_RX_FIFO0_MESSAGE_LOST | FDCAN_IT_BUS_OFF, 0U) != HAL_OK) return false;
  HAL_NVIC_SetPriority(FDCAN1_IT0_IRQn, 2U, 0U);
  HAL_NVIC_EnableIRQ(FDCAN1_IT0_IRQn);
  return HAL_FDCAN_Start(&hfdcan1) == HAL_OK;
}

bool canSend(const can_message_t *message)
{
  FDCAN_TxHeaderTypeDef tx_header = {0};
  uint8_t tx_data[CAN_MAX_DATA_LENGTH] = {0};

  if (message == NULL || message->length > CAN_MAX_DATA_LENGTH) {
    return false;
  }

  tx_header.Identifier = message->id;
  tx_header.IdType = message->is_extended ? FDCAN_EXTENDED_ID : FDCAN_STANDARD_ID;
  tx_header.TxFrameType = FDCAN_DATA_FRAME;
  tx_header.DataLength = canLengthToDlc(message->length);
  tx_header.ErrorStateIndicator = FDCAN_ESI_ACTIVE;
  tx_header.BitRateSwitch = FDCAN_BRS_OFF;
  tx_header.FDFormat = FDCAN_CLASSIC_CAN;
  tx_header.TxEventFifoControl = FDCAN_NO_TX_EVENTS;
  tx_header.MessageMarker = 0U;

  if (message->length > 0U) {
    memcpy(tx_data, message->data, message->length);
  }

  return HAL_FDCAN_AddMessageToTxFifoQ(&hfdcan1, &tx_header, tx_data) == HAL_OK;
}

bool canSendStd(uint16_t id, const uint8_t *data, uint8_t length)
{
  can_message_t message = {0};

  if (length > CAN_MAX_DATA_LENGTH || (length > 0U && data == NULL)) {
    return false;
  }

  message.id = (uint32_t)(id & 0x7FFU);
  message.is_extended = false;
  message.length = length;
  if (length > 0U) {
    memcpy(message.data, data, length);
  }

  return canSend(&message);
}

uint32_t canRxPending(void)
{
  return HAL_FDCAN_GetRxFifoFillLevel(&hfdcan1, FDCAN_RX_FIFO0);
}

bool canReceive(can_message_t *message)
{
  FDCAN_RxHeaderTypeDef rx_header = {0};
  /* HAL copies DLC bytes before format validation; leave room even for rejected FD frames. */
  uint8_t rx_data[64] = {0};

  if (message == NULL || canRxPending() == 0U) {
    return false;
  }

  if (HAL_FDCAN_GetRxMessage(&hfdcan1, FDCAN_RX_FIFO0, &rx_header, rx_data) != HAL_OK) {
    return false;
  }

  message->id = rx_header.Identifier;
  message->is_extended = (rx_header.IdType == FDCAN_EXTENDED_ID);
  message->length = canDlcToLength(rx_header.DataLength);
  memset(message->data, 0, sizeof(message->data));
  if (message->length > 0U) {
    memcpy(message->data, rx_data, message->length);
  }

  return rx_header.RxFrameType == FDCAN_DATA_FRAME &&
         rx_header.FDFormat == FDCAN_CLASSIC_CAN && rx_header.DataLength <= FDCAN_DLC_BYTES_8;
}

/* USER CODE END 1 */

