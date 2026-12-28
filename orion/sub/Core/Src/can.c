/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    can.c
  * @brief   This file provides code for the configuration
  *          of the CAN instances.
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2023 STMicroelectronics.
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
#include "can.h"

/* USER CODE BEGIN 0 */
#include <stdbool.h>
#include <string.h>

/* USER CODE END 0 */

CAN_HandleTypeDef hcan;

/* CAN init function */
void MX_CAN_Init(void)
{

  /* USER CODE BEGIN CAN_Init 0 */

  /* USER CODE END CAN_Init 0 */

  /* USER CODE BEGIN CAN_Init 1 */

  /* USER CODE END CAN_Init 1 */
  hcan.Instance = CAN;
  hcan.Init.Prescaler = 2;
  hcan.Init.Mode = CAN_MODE_NORMAL;
  hcan.Init.SyncJumpWidth = CAN_SJW_1TQ;
  hcan.Init.TimeSeg1 = CAN_BS1_9TQ;
  hcan.Init.TimeSeg2 = CAN_BS2_8TQ;
  hcan.Init.TimeTriggeredMode = DISABLE;
  hcan.Init.AutoBusOff = DISABLE;
  hcan.Init.AutoWakeUp = DISABLE;
  hcan.Init.AutoRetransmission = DISABLE;
  hcan.Init.ReceiveFifoLocked = DISABLE;
  hcan.Init.TransmitFifoPriority = DISABLE;
  if (HAL_CAN_Init(&hcan) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN CAN_Init 2 */

  /* USER CODE END CAN_Init 2 */

}

void HAL_CAN_MspInit(CAN_HandleTypeDef* canHandle)
{

  GPIO_InitTypeDef GPIO_InitStruct = {0};
  if(canHandle->Instance==CAN)
  {
  /* USER CODE BEGIN CAN_MspInit 0 */

  /* USER CODE END CAN_MspInit 0 */
    /* CAN clock enable */
    __HAL_RCC_CAN1_CLK_ENABLE();

    __HAL_RCC_GPIOA_CLK_ENABLE();
    /**CAN GPIO Configuration
    PA11     ------> CAN_RX
    PA12     ------> CAN_TX
    */
    GPIO_InitStruct.Pin = GPIO_PIN_11|GPIO_PIN_12;
    GPIO_InitStruct.Mode = GPIO_MODE_AF_PP;
    GPIO_InitStruct.Pull = GPIO_NOPULL;
    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;
    GPIO_InitStruct.Alternate = GPIO_AF9_CAN;
    HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);

    /* CAN interrupt Init */
    HAL_NVIC_SetPriority(USB_LP_CAN_RX0_IRQn, 0, 0);
    HAL_NVIC_EnableIRQ(USB_LP_CAN_RX0_IRQn);
  /* USER CODE BEGIN CAN_MspInit 1 */

  /* USER CODE END CAN_MspInit 1 */
  }
}

void HAL_CAN_MspDeInit(CAN_HandleTypeDef* canHandle)
{

  if(canHandle->Instance==CAN)
  {
  /* USER CODE BEGIN CAN_MspDeInit 0 */

  /* USER CODE END CAN_MspDeInit 0 */
    /* Peripheral clock disable */
    __HAL_RCC_CAN1_CLK_DISABLE();

    /**CAN GPIO Configuration
    PA11     ------> CAN_RX
    PA12     ------> CAN_TX
    */
    HAL_GPIO_DeInit(GPIOA, GPIO_PIN_11|GPIO_PIN_12);

    /* CAN interrupt Deinit */
    HAL_NVIC_DisableIRQ(USB_LP_CAN_RX0_IRQn);
  /* USER CODE BEGIN CAN_MspDeInit 1 */

  /* USER CODE END CAN_MspDeInit 1 */
  }
}

/* USER CODE BEGIN 1 */
void CAN_Filter_Init()
{
  CAN_FilterTypeDef sFilterConfig;
  //sFilterConfig.FilterMode = CAN_FILTERMODE_IDLIST;
  sFilterConfig.FilterMode = CAN_FILTERMODE_IDMASK;
  sFilterConfig.FilterScale = CAN_FILTERSCALE_16BIT;
  sFilterConfig.FilterBank = 0;

  sFilterConfig.FilterIdHigh = 0;
  sFilterConfig.FilterIdLow = 0;
  sFilterConfig.FilterMaskIdHigh = 0;
  sFilterConfig.FilterMaskIdLow = 0;
  /*
  sFilterConfig.FilterIdHigh = (0x104) << 5;
  sFilterConfig.FilterIdLow = (0x105) << 5;
  sFilterConfig.FilterMaskIdHigh = (0x100) << 5;
  sFilterConfig.FilterMaskIdLow = (0x101) << 5;*/
  sFilterConfig.FilterFIFOAssignment = CAN_RX_FIFO0;
  sFilterConfig.FilterActivation = ENABLE;
  sFilterConfig.SlaveStartFilterBank = 0;
  if (HAL_CAN_ConfigFilter(&hcan, &sFilterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_CAN_ActivateNotification(&hcan, CAN_IT_RX_FIFO0_MSG_PENDING) != HAL_OK)
  {
    Error_Handler();
  }
}

// bxCANは送信完了時にRQCPとTXOKをラッチする。メールボックスを固定して
// 古い通知の完了を新しい通知の成功と取り違えないようにする。
typedef struct {
  can_msg_buf_t data;
  uint8_t remaining;
  bool in_flight;
  uint32_t sent, retries, dropped;
} Report;

static Report ball_tx, speed_tx, version_tx;

// CAN RXとTIM17は同じ割り込み優先度。新しい要求を常に優先する。
static void schedule(Report *report, can_msg_buf_t data)
{
  report->data = data;
  report->remaining = 4;
  report->in_flight = false;
}

void can_version_reply(can_msg_buf_t msg)
{
  schedule(&version_tx, msg);
}

static void submit(unsigned slot, uint32_t id, can_msg_buf_t msg)
{
  CAN_TxMailBox_TypeDef *box = &hcan.Instance->sTxMailBox[slot];
  uint32_t words[2];
  memcpy(words, msg.data, sizeof words);
  hcan.Instance->TSR = CAN_TSR_RQCP0 << (8U * slot);
  box->TDTR = 8U;
  box->TDLR = words[0];
  box->TDHR = words[1];
  box->TIR = (id << CAN_TI0R_STID_Pos) | CAN_TI0R_TXRQ;
}

static void service(Report *r, unsigned slot, uint32_t id)
{
  uint32_t tsr = hcan.Instance->TSR;
  bool free = (tsr & (CAN_TSR_TME0 << slot)) != 0;
  if (r->in_flight && free) {
    r->in_flight = false;
    if (tsr & (CAN_TSR_TXOK0 << (8U * slot))) {
      r->sent++;
      r->remaining = 0;
    } else if (!r->remaining) {
      r->dropped++;
    }
  }
  if (!r->remaining) return;
  --r->remaining;
  if (!free) {
    if (!r->remaining && !r->in_flight) r->dropped++;
    return;
  }
  if (r->remaining < 3) ++r->retries;
  submit(slot, id, r->data);
  r->in_flight = true;
}

// TIM17ごとに一度。周期はHALのミリ秒時計で測り、再試行は当回を含む4回まで。
void can_reports(uint32_t now, uint16_t ball, const int16_t *speed, float voltage)
{
  static uint32_t last_ball, last_speed, last_voltage;
  static uint16_t previous;
  static bool started, speed_valid;
  if (!started || now - last_ball >= 15U || ball != previous) {
    if (!started || now - last_ball >= 15U) last_ball = now;
    previous = ball;
    can_msg_buf_t msg = {0};
    msg.data[0] = (uint8_t)ball;
    msg.data[1] = (uint8_t)(ball >> 8);
    schedule(&ball_tx, msg);
  }
  if (speed || (speed_valid && now - last_speed >= 100U)) {
    can_msg_buf_t msg = {0};
    msg.speed = speed ? (float)*speed : 0.0f;
    speed_valid = speed != NULL;
    last_speed = now;
    schedule(&speed_tx, msg);
  }
  service(&ball_tx, 0, 0x240);
  service(&speed_tx, 1, 0x204);
  service(&version_tx, 2, 0x664);
  // 電圧は版照会と共用。送信できなくても次の100 msまで再試行しない。
  if (!started || now - last_voltage >= 100U) {
    last_voltage = now;
    if (!version_tx.in_flight && !version_tx.remaining && (hcan.Instance->TSR & CAN_TSR_TME2)) {
      can_msg_buf_t msg = {0};
      msg.voltage = voltage;
      submit(2, 0x214, msg);
    }
  }
  started = true;
}
/* USER CODE END 1 */
