/*
 * dac.c
 * PA4/DAC1_OUT1を初期化し、DRV8231AのVREF電圧と有効状態を制御する。
 */
#include "dac.h"

#define DAC_MAX_CODE (4095U)

DAC_HandleTypeDef hdac1;

static uint16_t current_limit_vref_mv = DRV8231_VREF_DEFAULT_MV;
static bool motor_enabled;

static uint32_t vrefMillivoltsToDacCode(uint16_t vref_mv)
{
  return (((uint32_t)vref_mv * DAC_MAX_CODE) + (DRV8231_VREF_MAX_MV / 2U)) /
         DRV8231_VREF_MAX_MV;
}

static void writeVrefMillivolts(uint16_t vref_mv)
{
  /* DAC起動後の更新はレジスタへ直接書き込み、HAL呼び出しのオーバーヘッドを避ける。 */
  DAC1->DHR12R1 = vrefMillivoltsToDacCode(vref_mv);
}

void MX_DAC1_Init(void)
{
  DAC_ChannelConfTypeDef sConfig = {0};

  hdac1.Instance = DAC1;
  if (HAL_DAC_Init(&hdac1) != HAL_OK)
  {
    Error_Handler();
  }

  sConfig.DAC_HighFrequency = DAC_HIGH_FREQUENCY_INTERFACE_MODE_AUTOMATIC;
  sConfig.DAC_DMADoubleDataMode = DISABLE;
  sConfig.DAC_SignedFormat = DISABLE;
  sConfig.DAC_SampleAndHold = DAC_SAMPLEANDHOLD_DISABLE;
  sConfig.DAC_Trigger = DAC_TRIGGER_NONE;
  sConfig.DAC_Trigger2 = DAC_TRIGGER_NONE;
  /* 0 Vで確実に電流制限を最小化し、VDDA近傍まで使うため外部バッファを無効化する。 */
  sConfig.DAC_OutputBuffer = DAC_OUTPUTBUFFER_DISABLE;
  sConfig.DAC_ConnectOnChipPeripheral = DAC_CHIPCONNECT_EXTERNAL;
  sConfig.DAC_UserTrimming = DAC_TRIMMING_FACTORY;
  if (HAL_DAC_ConfigChannel(&hdac1, &sConfig, DAC_CHANNEL_1) != HAL_OK)
  {
    Error_Handler();
  }

  if (HAL_DAC_SetValue(&hdac1, DAC_CHANNEL_1, DAC_ALIGN_12B_R, 0U) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_DAC_Start(&hdac1, DAC_CHANNEL_1) != HAL_OK)
  {
    Error_Handler();
  }
  motor_enabled = false;
}

void HAL_DAC_MspInit(DAC_HandleTypeDef *dacHandle)
{
  GPIO_InitTypeDef GPIO_InitStruct = {0};

  if (dacHandle->Instance == DAC1)
  {
    __HAL_RCC_DAC1_CLK_ENABLE();
    __HAL_RCC_GPIOA_CLK_ENABLE();

    /* PA4 ------> DAC1_OUT1 (DRV8231A VREF) */
    GPIO_InitStruct.Pin = GPIO_PIN_4;
    GPIO_InitStruct.Mode = GPIO_MODE_ANALOG;
    GPIO_InitStruct.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);
  }
}

void HAL_DAC_MspDeInit(DAC_HandleTypeDef *dacHandle)
{
  if (dacHandle->Instance == DAC1)
  {
    __HAL_RCC_DAC1_CLK_DISABLE();
    HAL_GPIO_DeInit(GPIOA, GPIO_PIN_4);
  }
}

void drv8231SetCurrentLimitVrefMv(uint16_t vref_mv)
{
  if (vref_mv > DRV8231_VREF_MAX_MV)
  {
    vref_mv = DRV8231_VREF_MAX_MV;
  }

  current_limit_vref_mv = vref_mv;
  if (motor_enabled)
  {
    writeVrefMillivolts(vref_mv);
  }
}

uint16_t drv8231GetCurrentLimitVrefMv(void)
{
  return current_limit_vref_mv;
}

void motorEnable(void)
{
  writeVrefMillivolts(current_limit_vref_mv);
  motor_enabled = true;
}

void motorDisable(void)
{
  writeVrefMillivolts(0U);
  motor_enabled = false;
}

bool motorIsEnabled(void)
{
  return motor_enabled;
}
