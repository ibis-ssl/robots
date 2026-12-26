/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    tim.c
  * @brief   Configures TIM4/TIM8 and provides motor PWM/encoder helpers.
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
#include "tim.h"
#include "can_control.h"
#include "motor_speed_limit.h"

/* USER CODE BEGIN 0 */
static int32_t motor_pwm_signed_duty = 0;
static int32_t motor_pwm_requested_duty = 0;
static int32_t motor_speed_count = 0;
static uint32_t motor_speed_at = 0;
static volatile float motor_speed_rpm = 0.0f;
static volatile bool motor_speed_limited = false;
static uint32_t motor_current_sample_phase = MOTOR_CURRENT_SAMPLE_INITIAL_PHASE_COUNTS;
static uint16_t motor_encoder_prev_count = 0;
static int32_t motor_encoder_extended_count = 0;
static int32_t motor_encoder_delta_since_read = 0;

/* USER CODE END 0 */

TIM_HandleTypeDef htim4;
TIM_HandleTypeDef htim8;

/* TIM4 init function */
void MX_TIM4_Init(void)
{

  /* USER CODE BEGIN TIM4_Init 0 */

  /* USER CODE END TIM4_Init 0 */

  TIM_Encoder_InitTypeDef sConfig = {0};
  TIM_MasterConfigTypeDef sMasterConfig = {0};

  /* USER CODE BEGIN TIM4_Init 1 */

  /* USER CODE END TIM4_Init 1 */
  htim4.Instance = TIM4;
  htim4.Init.Prescaler = 0;
  htim4.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim4.Init.Period = 65535;
  htim4.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim4.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  sConfig.EncoderMode = TIM_ENCODERMODE_TI12;
  sConfig.IC1Polarity = TIM_ICPOLARITY_RISING;
  sConfig.IC1Selection = TIM_ICSELECTION_DIRECTTI;
  sConfig.IC1Prescaler = TIM_ICPSC_DIV1;
  /* ICxF=6: fDTS/4、6サンプル。168 MHz/4で約143 ns、高速AB相を維持する。 */
  sConfig.IC1Filter = 6;
  sConfig.IC2Polarity = TIM_ICPOLARITY_RISING;
  sConfig.IC2Selection = TIM_ICSELECTION_DIRECTTI;
  sConfig.IC2Prescaler = TIM_ICPSC_DIV1;
  sConfig.IC2Filter = 6;
  if (HAL_TIM_Encoder_Init(&htim4, &sConfig) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim4, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM4_Init 2 */

  /* USER CODE END TIM4_Init 2 */

}
/* TIM8 init function */
void MX_TIM8_Init(void)
{

  /* USER CODE BEGIN TIM8_Init 0 */

  /* USER CODE END TIM8_Init 0 */

  TIM_MasterConfigTypeDef sMasterConfig = {0};
  TIM_OC_InitTypeDef sConfigOC = {0};
  TIM_BreakDeadTimeConfigTypeDef sBreakDeadTimeConfig = {0};

  /* USER CODE BEGIN TIM8_Init 1 */

  /* USER CODE END TIM8_Init 1 */
  htim8.Instance = TIM8;
  htim8.Init.Prescaler = 0;
  htim8.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim8.Init.Period = 65535;
  htim8.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim8.Init.RepetitionCounter = 0;
  htim8.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  if (HAL_TIM_PWM_Init(&htim8) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterOutputTrigger2 = TIM_TRGO2_OC4REF;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim8, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  sConfigOC.OCMode = TIM_OCMODE_PWM1;
  sConfigOC.Pulse = 0;
  sConfigOC.OCPolarity = TIM_OCPOLARITY_LOW;
  sConfigOC.OCNPolarity = TIM_OCNPOLARITY_LOW;
  sConfigOC.OCFastMode = TIM_OCFAST_DISABLE;
  sConfigOC.OCIdleState = TIM_OCIDLESTATE_RESET;
  sConfigOC.OCNIdleState = TIM_OCNIDLESTATE_RESET;
  if (HAL_TIM_PWM_ConfigChannel(&htim8, &sConfigOC, TIM_CHANNEL_2) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_TIM_PWM_ConfigChannel(&htim8, &sConfigOC, TIM_CHANNEL_3) != HAL_OK)
  {
    Error_Handler();
  }
  /* CH4はピン出力せず、PWM周期内のADC2電流サンプルトリガだけを生成する。 */
  sConfigOC.OCMode = TIM_OCMODE_PWM2;
  sConfigOC.Pulse = MOTOR_CURRENT_SAMPLE_INITIAL_PHASE_COUNTS;
  sConfigOC.OCPolarity = TIM_OCPOLARITY_HIGH;
  if (HAL_TIM_PWM_ConfigChannel(&htim8, &sConfigOC, TIM_CHANNEL_4) != HAL_OK)
  {
    Error_Handler();
  }
  sBreakDeadTimeConfig.OffStateRunMode = TIM_OSSR_DISABLE;
  sBreakDeadTimeConfig.OffStateIDLEMode = TIM_OSSI_DISABLE;
  sBreakDeadTimeConfig.LockLevel = TIM_LOCKLEVEL_OFF;
  sBreakDeadTimeConfig.DeadTime = 0;
  sBreakDeadTimeConfig.BreakState = TIM_BREAK_DISABLE;
  sBreakDeadTimeConfig.BreakPolarity = TIM_BREAKPOLARITY_HIGH;
  sBreakDeadTimeConfig.BreakFilter = 0;
  sBreakDeadTimeConfig.BreakAFMode = TIM_BREAK_AFMODE_INPUT;
  sBreakDeadTimeConfig.Break2State = TIM_BREAK2_DISABLE;
  sBreakDeadTimeConfig.Break2Polarity = TIM_BREAK2POLARITY_HIGH;
  sBreakDeadTimeConfig.Break2Filter = 0;
  sBreakDeadTimeConfig.Break2AFMode = TIM_BREAK_AFMODE_INPUT;
  sBreakDeadTimeConfig.AutomaticOutput = TIM_AUTOMATICOUTPUT_DISABLE;
  if (HAL_TIMEx_ConfigBreakDeadTime(&htim8, &sBreakDeadTimeConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM8_Init 2 */
  __HAL_TIM_SET_AUTORELOAD(&htim8, MOTOR_PWM_PERIOD_COUNTS);
  __HAL_TIM_SET_COMPARE(&htim8, TIM_CHANNEL_2, 0U);
  __HAL_TIM_SET_COMPARE(&htim8, TIM_CHANNEL_3, 0U);
  __HAL_TIM_SET_COMPARE(&htim8, TIM_CHANNEL_4,
                        MOTOR_CURRENT_SAMPLE_INITIAL_PHASE_COUNTS);

  /* USER CODE END TIM8_Init 2 */
  HAL_TIM_MspPostInit(&htim8);

}

void HAL_TIM_Encoder_MspInit(TIM_HandleTypeDef* tim_encoderHandle)
{

  GPIO_InitTypeDef GPIO_InitStruct = {0};
  if(tim_encoderHandle->Instance==TIM4)
  {
  /* USER CODE BEGIN TIM4_MspInit 0 */

  /* USER CODE END TIM4_MspInit 0 */
    /* TIM4 clock enable */
    __HAL_RCC_TIM4_CLK_ENABLE();

    __HAL_RCC_GPIOB_CLK_ENABLE();
    /**TIM4 GPIO Configuration
    PB6     ------> TIM4_CH1
    PB7     ------> TIM4_CH2
    */
    GPIO_InitStruct.Pin = GPIO_PIN_6|GPIO_PIN_7;
    GPIO_InitStruct.Mode = GPIO_MODE_AF_PP;
    GPIO_InitStruct.Pull = GPIO_NOPULL;
    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
    GPIO_InitStruct.Alternate = GPIO_AF2_TIM4;
    HAL_GPIO_Init(GPIOB, &GPIO_InitStruct);

  /* USER CODE BEGIN TIM4_MspInit 1 */

  /* USER CODE END TIM4_MspInit 1 */
  }
}

void HAL_TIM_PWM_MspInit(TIM_HandleTypeDef* tim_pwmHandle)
{

  if(tim_pwmHandle->Instance==TIM8)
  {
  /* USER CODE BEGIN TIM8_MspInit 0 */

  /* USER CODE END TIM8_MspInit 0 */
    /* TIM8 clock enable */
    __HAL_RCC_TIM8_CLK_ENABLE();
  /* USER CODE BEGIN TIM8_MspInit 1 */

  /* USER CODE END TIM8_MspInit 1 */
  }
}
void HAL_TIM_MspPostInit(TIM_HandleTypeDef* timHandle)
{

  GPIO_InitTypeDef GPIO_InitStruct = {0};
  if(timHandle->Instance==TIM8)
  {
  /* USER CODE BEGIN TIM8_MspPostInit 0 */

  /* USER CODE END TIM8_MspPostInit 0 */

    __HAL_RCC_GPIOB_CLK_ENABLE();
    /**TIM8 GPIO Configuration
    PB8-BOOT0     ------> TIM8_CH2
    PB9     ------> TIM8_CH3
    */
    GPIO_InitStruct.Pin = GPIO_PIN_8|GPIO_PIN_9;
    GPIO_InitStruct.Mode = GPIO_MODE_AF_PP;
    GPIO_InitStruct.Pull = GPIO_NOPULL;
    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
    GPIO_InitStruct.Alternate = GPIO_AF10_TIM8;
    HAL_GPIO_Init(GPIOB, &GPIO_InitStruct);

  /* USER CODE BEGIN TIM8_MspPostInit 1 */

  /* USER CODE END TIM8_MspPostInit 1 */
  }

}

void HAL_TIM_Encoder_MspDeInit(TIM_HandleTypeDef* tim_encoderHandle)
{

  if(tim_encoderHandle->Instance==TIM4)
  {
  /* USER CODE BEGIN TIM4_MspDeInit 0 */

  /* USER CODE END TIM4_MspDeInit 0 */
    /* Peripheral clock disable */
    __HAL_RCC_TIM4_CLK_DISABLE();

    /**TIM4 GPIO Configuration
    PB6     ------> TIM4_CH1
    PB7     ------> TIM4_CH2
    */
    HAL_GPIO_DeInit(GPIOB, GPIO_PIN_6|GPIO_PIN_7);

  /* USER CODE BEGIN TIM4_MspDeInit 1 */

  /* USER CODE END TIM4_MspDeInit 1 */
  }
}

void HAL_TIM_PWM_MspDeInit(TIM_HandleTypeDef* tim_pwmHandle)
{

  if(tim_pwmHandle->Instance==TIM8)
  {
  /* USER CODE BEGIN TIM8_MspDeInit 0 */

  /* USER CODE END TIM8_MspDeInit 0 */
    /* Peripheral clock disable */
    __HAL_RCC_TIM8_CLK_DISABLE();
  /* USER CODE BEGIN TIM8_MspDeInit 1 */

  /* USER CODE END TIM8_MspDeInit 1 */
  }
}

/* USER CODE BEGIN 1 */
static uint32_t motorPwmClampDuty(int32_t duty)
{
  if (duty < 0) {
    duty = -duty;
  }
  if (duty > (int32_t)MOTOR_PWM_DUTY_MAX) {
    return MOTOR_PWM_DUTY_MAX;
  }
  return (uint32_t)duty;
}

static uint32_t motorPwmCurrentSamplePhase(uint32_t duty)
{
  const uint32_t inactive_counts = MOTOR_PWM_DUTY_MAX - duty;

  /* 通常運転（最大80%）ではslow-decay区間中央を選び、両端から離す。 */
  if (inactive_counts >= 2U * MOTOR_CURRENT_SAMPLE_EDGE_MARGIN_COUNTS) {
    return duty + inactive_counts / 2U;
  }
  /* 100%近傍ではinactive区間が短いため、active区間中央へ退避する。 */
  return duty / 2U;
}

static void motorPwmSetCurrentSamplePhase(uint32_t duty)
{
  motor_current_sample_phase = motorPwmCurrentSamplePhase(duty);
  htim8.Instance->CCR4 = motor_current_sample_phase;
}

static void motorEncoderSync(void)
{
  const uint16_t current = (uint16_t)htim4.Instance->CNT;
  const int32_t delta = (int16_t)(current - motor_encoder_prev_count);

  if (delta == 0) {
    return;
  }

  motor_encoder_prev_count = current;
  motor_encoder_extended_count = (int32_t)((uint32_t)motor_encoder_extended_count + (uint32_t)delta);
  motor_encoder_delta_since_read += delta;
}

void motorPwmStart(void)
{
  __HAL_TIM_SET_AUTORELOAD(&htim8, MOTOR_PWM_PERIOD_COUNTS);
  __HAL_TIM_SET_COMPARE(&htim8, TIM_CHANNEL_2, 0U);
  __HAL_TIM_SET_COMPARE(&htim8, TIM_CHANNEL_3, 0U);
  __HAL_TIM_SET_COMPARE(&htim8, TIM_CHANNEL_4,
                        MOTOR_CURRENT_SAMPLE_INITIAL_PHASE_COUNTS);
  (void)HAL_TIM_PWM_Start(&htim8, TIM_CHANNEL_2);
  (void)HAL_TIM_PWM_Start(&htim8, TIM_CHANNEL_3);
  (void)HAL_TIM_PWM_Start(&htim8, TIM_CHANNEL_4);
  motor_pwm_signed_duty = 0;
  motor_pwm_requested_duty = 0;
  motor_speed_limited = false;
  motor_current_sample_phase = MOTOR_CURRENT_SAMPLE_INITIAL_PHASE_COUNTS;
}

void motorPwmCoast(void)
{
  htim8.Instance->CCR2 = 0U;
  htim8.Instance->CCR3 = 0U;
  motorPwmSetCurrentSamplePhase(0U);
  motor_pwm_signed_duty = 0;
  motor_pwm_requested_duty = 0;
  motor_speed_limited = false;
}

void motorPwmBrake(void)
{
  const uint32_t mask = __get_PRIMASK();
  __disable_irq();
  if (!canControlPwmAllowed()) { __set_PRIMASK(mask); return; }
  htim8.Instance->CCR2 = MOTOR_PWM_DUTY_MAX;
  htim8.Instance->CCR3 = MOTOR_PWM_DUTY_MAX;
  motorPwmSetCurrentSamplePhase(MOTOR_PWM_DUTY_MAX);
  motor_pwm_signed_duty = 0;
  motor_pwm_requested_duty = 0;
  motor_speed_limited = false;
  __set_PRIMASK(mask);
}

static void motorPwmApplyRequested(void)
{
  if (!canControlPwmAllowed()) { motorPwmCoast(); return; }
  int32_t signed_duty = motorSpeedLimitedDuty(motor_pwm_requested_duty, motor_speed_rpm,
      (int32_t)(MOTOR_PWM_DUTY_MAX * MOTOR_PWM_HARD_LIMIT_PERMILLE / 1000));
  motor_speed_limited = signed_duty != motor_pwm_requested_duty;
  const uint32_t duty = motorPwmClampDuty(signed_duty);
  motorPwmSetCurrentSamplePhase(duty);
  htim8.Instance->CCR2 = signed_duty > 0 ? duty : 0U;
  htim8.Instance->CCR3 = signed_duty < 0 ? duty : 0U;
  motor_pwm_signed_duty = signed_duty;
}

void motorPwmSetDuty(int32_t signed_duty)
{
  const uint32_t mask = __get_PRIMASK();
  __disable_irq();
  const int32_t max_duty = (int32_t)(MOTOR_PWM_DUTY_MAX * MOTOR_PWM_HARD_LIMIT_PERMILLE / 1000);
  if (signed_duty > max_duty) signed_duty = max_duty;
  if (signed_duty < -max_duty) signed_duty = -max_duty;
  motor_pwm_requested_duty = signed_duty;
  motorPwmApplyRequested();
  __set_PRIMASK(mask);
}

void motorSpeedLimitTick(uint32_t now)
{
  const uint32_t mask = __get_PRIMASK();
  __disable_irq();
  uint32_t elapsed = now - motor_speed_at;
  if (elapsed) {
    int32_t count = motorEncoderGetCount();
    int32_t delta = (int32_t)((uint32_t)count - (uint32_t)motor_speed_count);
    motor_speed_rpm = motorSpeedRpm(delta, elapsed);
    motor_speed_count = count;
    motor_speed_at = now;
    if (motor_pwm_requested_duty) motorPwmApplyRequested();
  }
  __set_PRIMASK(mask);
}

float motorSpeedGetRpm(void) { return motor_speed_rpm; }
bool motorSpeedIsLimited(void) { return motor_speed_limited; }

void motorPwmSetDutyPermille(int32_t signed_permille)
{
  if (signed_permille > MOTOR_PWM_HARD_LIMIT_PERMILLE) {
    signed_permille = MOTOR_PWM_HARD_LIMIT_PERMILLE;
  } else if (signed_permille < -MOTOR_PWM_HARD_LIMIT_PERMILLE) {
    signed_permille = -MOTOR_PWM_HARD_LIMIT_PERMILLE;
  }

  motorPwmSetDuty((signed_permille * (int32_t)MOTOR_PWM_DUTY_MAX) / 1000);
}

void motorPwmSetDutyNormalized(float signed_duty)
{
  float absolute_duty;
  float output_duty;

  if (signed_duty > 1.0f) {
    signed_duty = 1.0f;
  } else if (signed_duty < -1.0f) {
    signed_duty = -1.0f;
  }

  absolute_duty = (signed_duty < 0.0f) ? -signed_duty : signed_duty;
  if (absolute_duty <= MOTOR_PWM_COMMAND_DEADBAND_NORMALIZED) {
    motorPwmSetDutyPermille(0);
    return;
  }

  output_duty = MOTOR_PWM_BREAKAWAY_OFFSET_COMMAND +
    ((absolute_duty - MOTOR_PWM_COMMAND_DEADBAND_NORMALIZED) /
     (1.0f - MOTOR_PWM_COMMAND_DEADBAND_NORMALIZED)) *
    (1.0f - MOTOR_PWM_BREAKAWAY_OFFSET_COMMAND);
  output_duty *= MOTOR_PWM_CONTROL_LIMIT_NORMALIZED;
  if (signed_duty < 0.0f) {
    output_duty = -output_duty;
  }
  motorPwmSetDutyPermille((int32_t)(output_duty * 1000.0f));
}

int32_t motorPwmGetDuty(void)
{
  return motor_pwm_signed_duty;
}

uint32_t motorPwmGetCurrentSamplePhase(void)
{
  return motor_current_sample_phase;
}

void motorEncoderStart(void)
{
  __HAL_TIM_SET_COUNTER(&htim4, 0U);
  motor_encoder_prev_count = 0U;
  motor_encoder_extended_count = 0;
  motor_encoder_delta_since_read = 0;
  motor_speed_count = 0;
  motor_speed_at = HAL_GetTick();
  motor_speed_rpm = 0.0f;
  (void)HAL_TIM_Encoder_Start(&htim4, TIM_CHANNEL_ALL);
}

void motorEncoderReset(void)
{
  __HAL_TIM_SET_COUNTER(&htim4, 0U);
  motor_encoder_prev_count = 0U;
  motor_encoder_extended_count = 0;
  motor_encoder_delta_since_read = 0;
  motor_speed_count = 0;
  motor_speed_at = HAL_GetTick();
  motor_speed_rpm = 0.0f;
}

int32_t motorEncoderGetCount(void)
{
  const uint32_t mask = __get_PRIMASK();
  __disable_irq();
  motorEncoderSync();
  const int32_t count = motor_encoder_extended_count;
  __set_PRIMASK(mask);
  return count;
}

int32_t motorEncoderGetDelta(void)
{
  int32_t delta;

  motorEncoderSync();
  delta = motor_encoder_delta_since_read;
  motor_encoder_delta_since_read = 0;
  return delta;
}

/* USER CODE END 1 */

