/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    tim.h
  * @brief   This file contains all the function prototypes for
  *          the tim.c file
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
#ifndef __TIM_H__
#define __TIM_H__

#ifdef __cplusplus
extern "C" {
#endif

/* Includes ------------------------------------------------------------------*/
#include "main.h"

/* USER CODE BEGIN Includes */
#include <stdbool.h>
#include <stdint.h>

/* USER CODE END Includes */

extern TIM_HandleTypeDef htim4;

extern TIM_HandleTypeDef htim8;

/* USER CODE BEGIN Private defines */
#define MOTOR_PWM_PERIOD_COUNTS (2099U)
#define MOTOR_PWM_DUTY_MAX (MOTOR_PWM_PERIOD_COUNTS + 1U)
#define MOTOR_CURRENT_SAMPLE_INITIAL_PHASE_COUNTS (MOTOR_PWM_DUTY_MAX / 2U)
#define MOTOR_CURRENT_SAMPLE_EDGE_MARGIN_COUNTS (168U) /* スイッチング端から1.0 µs */
#define MOTOR_PWM_HARD_LIMIT_NORMALIZED (0.8f)
#define MOTOR_PWM_HARD_LIMIT_PERMILLE \
  ((int32_t)(MOTOR_PWM_HARD_LIMIT_NORMALIZED * 1000.0f))
#define MOTOR_PWM_CONTROL_LIMIT_NORMALIZED (0.4f)
#define MOTOR_PWM_COMMAND_DEADBAND_NORMALIZED (0.02f)
#define MOTOR_PWM_BREAKAWAY_OFFSET_COMMAND (0.40f)

/* USER CODE END Private defines */

void MX_TIM4_Init(void);
void MX_TIM8_Init(void);

void HAL_TIM_MspPostInit(TIM_HandleTypeDef *htim);

/* USER CODE BEGIN Prototypes */
void motorSpeedLimitTick(uint32_t now);
float motorSpeedGetRpm(void);
bool motorSpeedIsLimited(void);
void motorPwmStart(void);
void motorPwmCoast(void);
void motorPwmBrake(void);
void motorPwmSetDuty(int32_t signed_duty);
void motorPwmSetDutyPermille(int32_t signed_permille);
void motorPwmSetDutyNormalized(float signed_duty);
int32_t motorPwmGetDuty(void);
uint32_t motorPwmGetCurrentSamplePhase(void);
void motorEncoderStart(void);
void motorEncoderReset(void);
int32_t motorEncoderGetCount(void);
int32_t motorEncoderGetDelta(void);

/* USER CODE END Prototypes */

#ifdef __cplusplus
}
#endif

#endif /* __TIM_H__ */

