/* V4 hardware: TIM1/15 PWM, TIM4/3 AB, SPI2 MA732 x2, ADC DMA, DAC x2, USART3 and I2C1. */
#include "dual_board.h"
#include "dual_switches.h"
#include "dual_thermistor.h"
#include "dual_boot_id.h"
#include "dual_pwm_config.h"
#include "dual_spi_wait.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "dual_build_config.h"
FDCAN_HandleTypeDef dual_can;
static ADC_HandleTypeDef adc[2];
static DMA_HandleTypeDef dma[2];
static DAC_HandleTypeDef dac;
static UART_HandleTypeDef uart;

static volatile uint16_t adc_ring[DUAL_CURRENT_RING_WORDS], temp_ring[4];
static dual_current_average_t current_average;
static volatile uint32_t adc_frame_us;
typedef struct {
  uint16_t raw[2];
  float current[2], display[2], battery;
} adc_result_t;
static adc_result_t adc_result;
static uint32_t adc_consumed;
static volatile bool adc_fault;
volatile uint32_t dual_adc_frames, dual_adc_errors, dual_adc_discarded, dual_adc_skipped;
volatile uint32_t dual_adc_period_us, dual_adc_min_period_us = UINT32_MAX, dual_adc_max_period_us;
volatile uint32_t dual_adc_max_cycles;
volatile uint32_t dual_adc_cycle_total;
static uint16_t encoder_last[2];
static int32_t encoder_count[2];
static uint32_t spi_errors[2], adc_last_at;
dual_spi_diagnostic_t dual_spi_diagnostic[2];
static volatile bool adc_received;
volatile uint32_t dual_isr_cycles, dual_isr_max_cycles, dual_isr_overruns;
volatile uint32_t dual_led_status;
float dual_battery = NAN;
extern void Error_Handler(void);
static void check(HAL_StatusTypeDef r)
{
  if (r != HAL_OK) Error_Handler();
}
static void gpio(GPIO_TypeDef * port, uint32_t pins, uint32_t mode, uint32_t pull, uint32_t af)
{
  GPIO_InitTypeDef g = {0};
  g.Pin = pins;
  g.Mode = mode;
  g.Pull = pull;
  g.Alternate = af;
  g.Speed = GPIO_SPEED_FREQ_HIGH;
  HAL_GPIO_Init(port, &g);
}
static void spiConfigure(void)
{
  SPI2->CR2=15U<<SPI_CR2_DS_Pos;
  SPI2->CR1=SPI_CR1_MSTR|SPI_CR1_SSM|SPI_CR1_SSI|SPI_CR1_CPOL|SPI_CR1_CPHA|(4U<<SPI_CR1_BR_Pos)|SPI_CR1_SPE;
}
void dualBoardSafe(void)
{
  /* No HAL waits: also used by faults before clocks/peripherals have been initialized. */
  RCC->AHB2ENR |= RCC_AHB2ENR_GPIOAEN | RCC_AHB2ENR_GPIOBEN;
  (void)RCC->AHB2ENR;
  GPIOA->BSRR = (GPIO_PIN_2 | GPIO_PIN_3 | GPIO_PIN_8 | GPIO_PIN_9) << 16;
  GPIOB->BSRR = GPIO_PIN_1 | GPIO_PIN_12;
  const uint32_t mask = (3U << 4) | (3U << 6) | (3U << 16) | (3U << 18);
  GPIOA->MODER = (GPIOA->MODER & ~mask) | (1U << 4) | (1U << 6) | (1U << 16) | (1U << 18);
  GPIOB->MODER = (GPIOB->MODER & ~((3U << 2) | (3U << 24))) | (1U << 2) | (1U << 24);
  __DSB();
}
void dualBoardClock(void)
{
  RCC_OscInitTypeDef o = {0};
  RCC_ClkInitTypeDef c = {0};
  check(HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1_BOOST));
  o.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  o.HSEState = RCC_HSE_ON;
  o.PLL.PLLState = RCC_PLL_ON;
  o.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  o.PLL.PLLM = RCC_PLLM_DIV1;
  o.PLL.PLLN = 42;
  o.PLL.PLLP = RCC_PLLP_DIV2;
  o.PLL.PLLQ = RCC_PLLQ_DIV2;
  o.PLL.PLLR = RCC_PLLR_DIV2;
  check(HAL_RCC_OscConfig(&o));
  c.ClockType = RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
  c.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  c.AHBCLKDivider = RCC_SYSCLK_DIV1;
  c.APB1CLKDivider = RCC_HCLK_DIV1;
  c.APB2CLKDivider = RCC_HCLK_DIV1;
  check(HAL_RCC_ClockConfig(&c, FLASH_LATENCY_4));
  HAL_NVIC_SetPriority(SysTick_IRQn, 0, 0); /* millisecond timebase precedes control */
}
static void encoderInit(TIM_TypeDef * t)
{
  t->CR1 = 0;
  t->PSC = 0;
  t->ARR = 65535;
  t->CNT = 0;
  /* Match the verified single-axis filter: fDTS/4, six consecutive samples.
     At 168 MHz this rejects ~143 ns pulses while retaining 4096-count/turn at 30 krpm. */
  t->CCMR1 = TIM_CCMR1_CC1S_0 | TIM_CCMR1_CC2S_0 | (6U << TIM_CCMR1_IC1F_Pos) | (6U << TIM_CCMR1_IC2F_Pos);
  t->CCER = 0;
  t->SMCR = TIM_SMCR_SMS_0 | TIM_SMCR_SMS_1;
  t->CR1 = TIM_CR1_CEN;
}
static void pwmInit(TIM_TypeDef * t)
{
  t->CR1 = 0;
  t->PSC = 0;
  t->ARR = DUAL_PWM_PERIOD_COUNTS - 1U;
  t->CCR1 = t->CCR2 = DUAL_PWM_PERIOD_COUNTS;
  /* PWM2: CCR=0 is high, CCR=ARR+1 is low. Drive at the beginning of each
     period, brake during PWM off-time; explicit stop remains low/low coast. */
  t->CCMR1 = (7U << TIM_CCMR1_OC1M_Pos) | TIM_CCMR1_OC1PE | (7U << TIM_CCMR1_OC2M_Pos) | TIM_CCMR1_OC2PE;
  t->CCER = TIM_CCER_CC1E | TIM_CCER_CC2E;
  t->BDTR = TIM_BDTR_MOE;
  t->EGR = TIM_EGR_UG;
  t->CR1 = TIM_CR1_ARPE;
}
static void adcInit(void)
{
  __HAL_RCC_ADC12_CLK_ENABLE();
  __HAL_RCC_DMA1_CLK_ENABLE();
  __HAL_RCC_DMAMUX1_CLK_ENABLE();
  RCC_PeriphCLKInitTypeDef clk = {0};
  clk.PeriphClockSelection = RCC_PERIPHCLK_ADC12;
  clk.Adc12ClockSelection = RCC_ADC12CLKSOURCE_SYSCLK;
  check(HAL_RCCEx_PeriphCLKConfig(&clk));
  for (unsigned i = 0; i < 2; i++) {
    adc[i].Instance = i ? ADC2 : ADC1;
    adc[i].Init.ClockPrescaler = ADC_CLOCK_ASYNC_DIV4;
    adc[i].Init.Resolution = ADC_RESOLUTION_12B;
    adc[i].Init.DataAlign = ADC_DATAALIGN_RIGHT;
    adc[i].Init.ScanConvMode = ADC_SCAN_ENABLE;
    adc[i].Init.EOCSelection = ADC_EOC_SEQ_CONV;
    adc[i].Init.NbrOfConversion = i ? 2 : 3;
    adc[i].Init.ContinuousConvMode = i ? ENABLE : DISABLE;
    adc[i].Init.ExternalTrigConv = i ? ADC_SOFTWARE_START : ADC_EXTERNALTRIG_T8_TRGO2;
    adc[i].Init.ExternalTrigConvEdge = i ? ADC_EXTERNALTRIGCONVEDGE_NONE : ADC_EXTERNALTRIGCONVEDGE_RISING;
    adc[i].Init.DMAContinuousRequests = ENABLE;
    adc[i].Init.Overrun = ADC_OVR_DATA_OVERWRITTEN;
    if (i) {
      adc[i].Init.OversamplingMode = ENABLE;
      adc[i].Init.Oversampling.Ratio = ADC_OVERSAMPLING_RATIO_256;
      adc[i].Init.Oversampling.RightBitShift = ADC_RIGHTBITSHIFT_8;
      adc[i].Init.Oversampling.TriggeredMode = ADC_TRIGGEREDMODE_SINGLE_TRIGGER;
      adc[i].Init.Oversampling.OversamplingStopReset = ADC_REGOVERSAMPLING_CONTINUED_MODE;
    }
    check(HAL_ADC_Init(&adc[i]));
    if (!i) {
      ADC_MultiModeTypeDef multi = {0};
      multi.Mode = ADC_MODE_INDEPENDENT;
      check(HAL_ADCEx_MultiModeConfigChannel(&adc[i], &multi));
    }
    const uint32_t channels[2][3] = {{ADC_CHANNEL_2, ADC_CHANNEL_1, ADC_CHANNEL_15}, {ADC_CHANNEL_3, ADC_CHANNEL_4, 0}};
    const uint32_t ranks[3] = {ADC_REGULAR_RANK_1, ADC_REGULAR_RANK_2, ADC_REGULAR_RANK_3};
    for (unsigned j = 0; j < (i ? 2U : 3U); j++) {
      ADC_ChannelConfTypeDef cfg = {0};
      cfg.Channel = channels[i][j];
      cfg.Rank = ranks[j];
      cfg.SamplingTime = i ? ADC_SAMPLETIME_247CYCLES_5 : ADC_SAMPLETIME_12CYCLES_5;
      cfg.SingleDiff = ADC_SINGLE_ENDED;
      cfg.OffsetNumber = ADC_OFFSET_NONE;
      check(HAL_ADC_ConfigChannel(&adc[i], &cfg));
    }
    dma[i].Instance = i ? DMA1_Channel2 : DMA1_Channel1;
    dma[i].Init.Request = i ? DMA_REQUEST_ADC2 : DMA_REQUEST_ADC1;
    dma[i].Init.Direction = DMA_PERIPH_TO_MEMORY;
    dma[i].Init.PeriphInc = DMA_PINC_DISABLE;
    dma[i].Init.MemInc = DMA_MINC_ENABLE;
    dma[i].Init.PeriphDataAlignment = DMA_PDATAALIGN_HALFWORD;
    dma[i].Init.MemDataAlignment = DMA_MDATAALIGN_HALFWORD;
    dma[i].Init.Mode = DMA_CIRCULAR;
    dma[i].Init.Priority = DMA_PRIORITY_HIGH;
    check(HAL_DMA_Init(&dma[i]));
    __HAL_LINKDMA(&adc[i], DMA_Handle, dma[i]);
    check(HAL_ADCEx_Calibration_Start(&adc[i], ADC_SINGLE_ENDED));
    check(HAL_ADC_Start_DMA(&adc[i], (uint32_t *)(i ? temp_ring : adc_ring), i ? 4 : DUAL_CURRENT_RING_WORDS));
    __HAL_DMA_DISABLE_IT(&dma[i], DMA_IT_HT | DMA_IT_TC); /* consume flags at 2 kHz, no sample ISR */
  }
}
static bool ledWrite(uint8_t reg, uint8_t value)
{
  uint32_t start = HAL_GetTick();
  I2C1->ICR = 0xffffffff;
  I2C1->CR2 = (0x2C << 1) | (2U << I2C_CR2_NBYTES_Pos) | I2C_CR2_AUTOEND | I2C_CR2_START;
  for (unsigned i = 0; i < 2; i++) {
    while (!(I2C1->ISR & I2C_ISR_TXIS)) {
      if ((I2C1->ISR & (I2C_ISR_NACKF | I2C_ISR_BERR | I2C_ISR_ARLO)) || HAL_GetTick() - start >= 2) goto failed;
    }
    I2C1->TXDR = i ? value : reg;
  }
  while (!(I2C1->ISR & I2C_ISR_STOPF))
    if (HAL_GetTick() - start >= 2) goto failed;
  I2C1->ICR = 0xffffffff;
  return true;
failed:
  I2C1->CR1 = 0;
  I2C1->CR1 = I2C_CR1_PE;
  dual_led_status = 0x80;
  return false;
}
bool dualBoardLed(uint8_t mask)
{
  if (dual_led_status != 3 || mask > 15) return false;
  /* 初期値は全消灯。変化した出力だけを書き、通常CAN送信の待ち時間を抑える。 */
  static uint8_t previous;
  for (unsigned i = 0; i < 4; i++) {
    if (((mask ^ previous) & (1U << i)) && !ledWrite((uint8_t)(0x18 + i), (mask & (1U << i)) ? 64 : 0)) return false;
  }
  previous = mask;
  return true;
}
const char *dualBoardBootId(void)
{
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOC_CLK_ENABLE();
  gpio(GPIOC, GPIO_PIN_13 | GPIO_PIN_14 | GPIO_PIN_15, GPIO_MODE_INPUT, GPIO_PULLUP, 0);
  gpio(GPIOA, GPIO_PIN_10, GPIO_MODE_INPUT, GPIO_PULLUP, 0);
  uint8_t samples[DUAL_BOOT_SAMPLES];
  for (unsigned i = 0; i < DUAL_BOOT_SAMPLES; i++) {
    HAL_Delay(i == 0 ? 1 : 10);
    samples[i] = dualSwitchMask(GPIOC->IDR, GPIOA->IDR);
  }
  return dualBootSelectId(samples);
}
void dualBoardInit(void)
{
  dualBoardInitMotorDirection(HAL_GetUIDw0(), HAL_GetUIDw1(), HAL_GetUIDw2());
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOB_CLK_ENABLE();
  gpio(GPIOA, GPIO_PIN_0 | GPIO_PIN_1 | GPIO_PIN_4 | GPIO_PIN_5 | GPIO_PIN_6 | GPIO_PIN_7, GPIO_MODE_ANALOG, GPIO_NOPULL, 0);
  gpio(GPIOB, GPIO_PIN_0, GPIO_MODE_ANALOG, GPIO_NOPULL, 0);
  __HAL_RCC_TIM1_CLK_ENABLE();
  __HAL_RCC_TIM15_CLK_ENABLE();
  __HAL_RCC_TIM8_CLK_ENABLE();
  __HAL_RCC_TIM3_CLK_ENABLE();
  __HAL_RCC_TIM4_CLK_ENABLE();
  encoderInit(TIM4);
  encoderInit(TIM3);
  gpio(GPIOB, GPIO_PIN_6 | GPIO_PIN_7, GPIO_MODE_AF_PP, GPIO_PULLDOWN, GPIO_AF2_TIM4);
  gpio(GPIOB, GPIO_PIN_4 | GPIO_PIN_5, GPIO_MODE_AF_PP, GPIO_PULLDOWN, GPIO_AF2_TIM3);
  pwmInit(TIM1);
  pwmInit(TIM15);
  TIM1->CR2 = 2U << TIM_CR2_MMS_Pos; /* update TRGO synchronizes both slaves */
  TIM15->SMCR = TIM_SMCR_SMS_2;                                   /* reset on ITR0 = TIM1_TRGO */
  TIM8->CR1 = 0;
  TIM8->PSC = 0;
  TIM8->ARR = DUAL_ADC_PERIOD_COUNTS - 1U;
  TIM8->CCR4 = DUAL_PWM_ADC_TRIGGER_COUNTS;
  TIM8->CCMR2 = (7U << TIM_CCMR2_OC4M_Pos) | TIM_CCMR2_OC4PE;
  TIM8->CR2 = 7U << TIM_CR2_MMS2_Pos; /* OC4REF rising only; reset falling is not a trigger */
  TIM8->SMCR = TIM_SMCR_SMS_2; /* reset on ITR0 = TIM1_TRGO */
  TIM8->BDTR = TIM_BDTR_MOE; /* internal compare only; no TIM8 GPIO/CC output enabled */
  TIM8->EGR = TIM_EGR_UG;
  TIM8->CR1 = TIM_CR1_ARPE;
  TIM1->EGR = TIM_EGR_UG;
  TIM15->EGR = TIM_EGR_UG;
  __HAL_RCC_DAC1_CLK_ENABLE();
  dac.Instance = DAC1;
  check(HAL_DAC_Init(&dac));
  DAC_ChannelConfTypeDef d = {0};
  d.DAC_HighFrequency = DAC_HIGH_FREQUENCY_INTERFACE_MODE_AUTOMATIC;
  d.DAC_SampleAndHold = DAC_SAMPLEANDHOLD_DISABLE;
  d.DAC_Trigger = DAC_TRIGGER_NONE;
  d.DAC_Trigger2 = DAC_TRIGGER_NONE;
  d.DAC_OutputBuffer = DAC_OUTPUTBUFFER_DISABLE;
  d.DAC_ConnectOnChipPeripheral = DAC_CHIPCONNECT_EXTERNAL;
  d.DAC_UserTrimming = DAC_TRIMMING_FACTORY;
  check(HAL_DAC_ConfigChannel(&dac, &d, DAC_CHANNEL_1));
  check(HAL_DAC_ConfigChannel(&dac, &d, DAC_CHANNEL_2));
  DAC1->DHR12R1 = DAC1->DHR12R2 = 0;
  check(HAL_DAC_Start(&dac, DAC_CHANNEL_1));
  check(HAL_DAC_Start(&dac, DAC_CHANNEL_2));
  __HAL_RCC_SPI2_CLK_ENABLE();
  gpio(GPIOB, GPIO_PIN_13 | GPIO_PIN_14 | GPIO_PIN_15, GPIO_MODE_AF_PP, GPIO_NOPULL, GPIO_AF5_SPI2);
  spiConfigure(); /* 16-bit mode 3, 5.25 MHz */
  adcInit();
  gpio(GPIOA, GPIO_PIN_8 | GPIO_PIN_9, GPIO_MODE_AF_PP, GPIO_NOPULL, GPIO_AF6_TIM1);
  gpio(GPIOA, GPIO_PIN_2 | GPIO_PIN_3, GPIO_MODE_AF_PP, GPIO_NOPULL, GPIO_AF9_TIM15);
  TIM15->CR1 |= TIM_CR1_CEN;
  TIM8->CR1 |= TIM_CR1_CEN;
  TIM1->CR1 |= TIM_CR1_CEN;
  __HAL_RCC_USART3_CLK_ENABLE();
  gpio(GPIOB, GPIO_PIN_10 | GPIO_PIN_11, GPIO_MODE_AF_PP, GPIO_PULLUP, GPIO_AF7_USART3);
  uart.Instance = USART3;
  uart.Init.BaudRate = 2000000;
  uart.Init.WordLength = UART_WORDLENGTH_8B;
  uart.Init.StopBits = UART_STOPBITS_1;
  uart.Init.Parity = UART_PARITY_NONE;
  uart.Init.Mode = UART_MODE_TX_RX;
  uart.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  uart.Init.OverSampling = UART_OVERSAMPLING_16;
  check(HAL_UART_Init(&uart));
  __HAL_RCC_I2C1_CLK_ENABLE();
  gpio(GPIOB, GPIO_PIN_8 | GPIO_PIN_9, GPIO_MODE_AF_OD, GPIO_NOPULL, GPIO_AF4_I2C1);
  I2C1->CR1 = 0;
  I2C1->TIMINGR = 0xF0423134;
  I2C1->CR1 = I2C_CR1_PE;
  /* Address-only probe, bounded to 2 ms, no bus scan or configuration of external devices. */
  I2C1->ICR = 0xffffffff;
  I2C1->CR2 = (0x2C << 1) | I2C_CR2_AUTOEND | I2C_CR2_START;
  uint32_t probe_at = HAL_GetTick();
  while (!(I2C1->ISR & (I2C_ISR_STOPF | I2C_ISR_NACKF)) && HAL_GetTick() - probe_at < 2) {
  }
  dual_led_status = (I2C1->ISR & I2C_ISR_STOPF) && !(I2C1->ISR & I2C_ISR_NACKF);
  I2C1->ICR = 0xffffffff;
  __HAL_RCC_TIM2_CLK_ENABLE();
  TIM2->PSC = 167;
  TIM2->ARR = 0xffffffff;
  TIM2->EGR = TIM_EGR_UG;
  TIM2->CR1 = TIM_CR1_CEN;
  /* Only block-completion notifications (2 kHz), never per-sample interrupts.
     Priority 0 lets an epoch change preempt the control-side block reader. */
  DMA1->IFCR = DMA_IFCR_CHTIF1 | DMA_IFCR_CTCIF1 | DMA_IFCR_CTEIF1;
  __HAL_DMA_ENABLE_IT(&dma[0], DMA_IT_HT | DMA_IT_TC | DMA_IT_TE);
  HAL_NVIC_SetPriority(DMA1_Channel1_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(DMA1_Channel1_IRQn);
  __HAL_RCC_TIM6_CLK_ENABLE();
  TIM6->PSC = 167;
  TIM6->ARR = 499;
  TIM6->EGR = TIM_EGR_UG;
  TIM6->SR = 0;
  TIM6->DIER = TIM_DIER_UIE;
  HAL_NVIC_SetPriority(TIM6_DAC_IRQn, 1, 0);
  HAL_NVIC_EnableIRQ(TIM6_DAC_IRQn);
  CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
  DWT->CYCCNT = 0;
  DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
}
uint32_t dualBoardMicros(void)
{
  return TIM2->CNT;
}
void DMA1_Channel1_IRQHandler(void)
{
  uint32_t start = DWT->CYCCNT;
  uint32_t flags = DMA1->ISR;
  DMA1->IFCR = flags & (DMA_IFCR_CHTIF1 | DMA_IFCR_CTCIF1 | DMA_IFCR_CTEIF1);
  if (flags & DMA_ISR_TEIF1) { adc_fault = true; dual_adc_errors++; }
  uint32_t completed = flags & (DMA_ISR_HTIF1 | DMA_ISR_TCIF1);
  if (!completed) return;
  uint32_t now = TIM2->CNT;
  bool gap = dual_adc_frames && now - adc_frame_us >= 1000U;
  if (dual_adc_frames) {
    uint32_t elapsed = now - adc_frame_us;
    dual_adc_period_us = elapsed;
    if (elapsed < dual_adc_min_period_us) dual_adc_min_period_us = elapsed;
    if (elapsed > dual_adc_max_period_us) dual_adc_max_period_us = elapsed;
  }
  if (completed == (DMA_ISR_HTIF1 | DMA_ISR_TCIF1)) dual_adc_discarded++;
  uint32_t remaining = DMA1_Channel1->CNDTR;
  uint32_t base = remaining > DUAL_CURRENT_HALF_WORDS ? DUAL_CURRENT_HALF_WORDS : 0;
  uint32_t sum[3];
  dualCurrentSum(adc_ring + base, sum);
  __DMB();
  uint32_t after = DMA1_Channel1->CNDTR;
  bool intact = dual_adc_frames && !gap && !adc_fault && !(ADC1->ISR & ADC_ISR_OVR) &&
                (remaining > DUAL_CURRENT_HALF_WORDS) == (after > DUAL_CURRENT_HALF_WORDS);
  if (intact) {
    if (!adc_received || completed == (DMA_ISR_HTIF1 | DMA_ISR_TCIF1))
      dualCurrentAverageReset(&current_average);
    dualCurrentAveragePush(&current_average, sum);
    adc_result.battery = (float)sum[2] * (3.3f * 11.0f / (4095.0f * DUAL_CURRENT_SAMPLES));
    float display_scale = (3.3f / (4095.0f * 1.5f * DUAL_CURRENT_SAMPLES)) / (float)current_average.count;
    for (unsigned i = 0; i < 2; i++) {
      adc_result.raw[i] = (uint16_t)(sum[i] / DUAL_CURRENT_SAMPLES);
      adc_result.current[i] = (float)sum[i] * (3.3f / (4095.0f * 1.5f * DUAL_CURRENT_SAMPLES));
      adc_result.display[i] = (float)current_average.total[i] * display_scale;
    }
    adc_received = true;
  } else {
    dual_adc_discarded++;
    adc_received = false;
  }
  adc_frame_us = now;
  __DMB();
  dual_adc_frames += completed == (DMA_ISR_HTIF1 | DMA_ISR_TCIF1) ? 2U : 1U;
  uint32_t cycles = DWT->CYCCNT - start;
  dual_adc_cycle_total+=cycles;
  if (cycles > dual_adc_max_cycles) dual_adc_max_cycles = cycles;
}
void dualBoardTimer(bool enable)
{
  uint32_t irq = __get_PRIMASK();
  __disable_irq();
  if (enable) {
    TIM6->CNT = 0;
    TIM6->SR = 0;
    TIM6->CR1 = TIM_CR1_CEN;
  } else {
    TIM6->CR1 = 0;
    TIM6->SR = 0;
    NVIC_ClearPendingIRQ(TIM6_DAC_IRQn);
    __DSB();
  }
  __set_PRIMASK(irq);
}
static bool magneticRead(unsigned i, uint16_t * raw)
{
  GPIOB->BSRR = GPIO_PIN_1 | GPIO_PIN_12;
  /* Steering axis CS mapping: M0=PB1, M1=PB12. */
  uint32_t pin = i ? GPIO_PIN_12 : GPIO_PIN_1, start = DWT->CYCCNT;
  uint32_t adc_cycles=dual_adc_cycle_total,start_sr=SPI2->SR;
  for(unsigned n=0;n<4 && (SPI2->SR & SPI_SR_RXNE);n++) {
    volatile uint16_t discard = *(volatile uint16_t *)&SPI2->DR;
    (void)discard;
  }
  GPIOB->BSRR = pin << 16;
  __DSB();
  bool ok = dualSpiWait(SPI_SR_TXE, true);
  uint32_t stage=1;
  if (ok) {
    *(volatile uint16_t *)&SPI2->DR = 0;
    stage=2;
    ok = dualSpiWait(SPI_SR_RXNE, true);
  }
  if (ok) {
    *raw = *(volatile uint16_t *)&SPI2->DR;
    stage=3;
    ok = dualSpiWait(SPI_SR_BSY, false);
  }
  GPIOB->BSRR = GPIO_PIN_1 | GPIO_PIN_12;
  if (!ok) {
    dual_spi_diagnostic_t *d=&dual_spi_diagnostic[i];
    d->last_fail_sr=SPI2->SR;d->last_fail_cr1=SPI2->CR1;
    d->last_fail_cycles=DWT->CYCCNT-start;d->last_fail_ms=HAL_GetTick();d->last_fail_stage=stage;
    d->last_start_sr=start_sr;d->last_adc_cycles=dual_adc_cycle_total-adc_cycles;
    if(!d->consecutive_failures) {
      d->first_fail_ms=d->last_fail_ms;d->first_fail_sr=d->last_fail_sr;d->first_fail_cycles=d->last_fail_cycles;
      d->first_adc_cycles=d->last_adc_cycles;d->first_start_sr=start_sr;
    }
    d->consecutive_failures++;
    if(d->consecutive_failures>d->max_failures)d->max_failures=d->consecutive_failures;
    spi_errors[i]++;
    /* CS is inactive. Reset the peripheral, not just SPE, so a timed-out
       frame and queued RX/TX data cannot leak into the next axis transfer. */
    __HAL_RCC_SPI2_FORCE_RESET();
    __HAL_RCC_SPI2_RELEASE_RESET();
    spiConfigure();
  } else dual_spi_diagnostic[i].consecutive_failures=0;
  /* CS high >= 1 us between shared bus transactions. */
  uint32_t end = DWT->CYCCNT;
  while (DWT->CYCCNT - end < 168U) {
    __NOP();
  }
  return ok;
}
void dualBoardAcquire(dual_input_t in[2], const dual_settings_t * s, uint32_t now)
{
  for (unsigned i = 0; i < 2; i++) {
    uint16_t n = (uint16_t)(i ? TIM3->CNT : TIM4->CNT);
    int32_t step = (int16_t)(uint16_t)(n - encoder_last[i]);
    encoder_last[i] = n;
    /* M1 A/B timer channels are reversed on the PCB. */
    step *= i ? -s->axis[i].encoder_direction : s->axis[i].encoder_direction;
    encoder_count[i] = (int32_t)((uint32_t)encoder_count[i] + (uint32_t)step);
    in[i].count = encoder_count[i];
    uint16_t raw;
    if (magneticRead(i, &raw)) {
      in[i].raw = raw;
      in[i].magnetic = dualCorrectAngle(&s->axis[i], raw);
      in[i].magnetic_at = now;
      in[i].magnetic_valid = true;
    }
    in[i].spi_errors = spi_errors[i];
  }
  /* Averaging continues while RPC pauses TIM6; copy one coherent result. */
  uint32_t irq = __get_PRIMASK();
  __disable_irq();
  adc_result_t result = adc_result;
  uint32_t sequence = dual_adc_frames, frame_us = adc_frame_us;
  bool received = adc_received;
  __set_PRIMASK(irq);
  bool current_adc_valid = received && TIM2->CNT - frame_us < 2000U && !adc_fault &&
                           !(ADC1->ISR & ADC_ISR_OVR) && HAL_ADC_GetError(&adc[0]) == HAL_ADC_ERROR_NONE;
  if (sequence != adc_consumed) {
    if (adc_consumed) dual_adc_skipped += sequence - adc_consumed - 1U;
    adc_consumed = sequence;
    adc_last_at = now;
  }
  dual_battery = current_adc_valid ? result.battery : NAN;
  for (unsigned i = 0; i < 2; i++) {
    /* Continuously report IPROPI samples, including low duty and output changes.
       Valid means fresh ADC data, not guaranteed winding-current accuracy. */
    in[i].current_raw = result.raw[i];
    in[i].adc_at = adc_last_at;
    in[i].adc_sequence = sequence;
    in[i].adc_us = frame_us;
    in[i].current_valid = current_adc_valid;
    in[i].current = current_adc_valid ? result.current[i] : NAN;
    in[i].current_display = current_adc_valid ? result.display[i] : NAN;
  }
}
void dualBoardSlow(uint32_t now, dual_input_t in[2])
{
  static uint32_t at;
  if (now - at < 10) return;
  at = now;
  /* ADC2は256回平均、4ワードの循環DMA。前回以降に一巡した場合のみ採用する。 */
  uint32_t flags = DMA1->ISR;
  DMA1->IFCR = DMA_IFCR_CTCIF2 | DMA_IFCR_CHTIF2;
  bool fresh = (flags & DMA_ISR_TCIF2) && !(flags & DMA_ISR_TEIF2) &&
               !(ADC2->ISR & ADC_ISR_OVR) && HAL_ADC_GetError(&adc[1]) == HAL_ADC_ERROR_NONE;
  for (unsigned i = 0; i < 2; i++) {
    uint16_t raw = temp_ring[i];
    in[i].temperature_raw = raw;
    in[i].temperature = fresh ? dualThermistorC(raw) : NAN;
  }
  if (dual_led_status == 1) {
    /* Manual mode, 25.5 mA range and DC=5: about 0.5 mA peak per LED. */
    bool ok = ledWrite(0x00, 1);
    if (ok) {
      HAL_Delay(1);
      ok = ledWrite(0x01, 0) && ledWrite(0x02, 15) && ledWrite(0x04, 0);
    }
    for (unsigned i = 0; i < 4 && ok; i++) ok = ledWrite((uint8_t)(0x14 + i), 5) && ledWrite((uint8_t)(0x18 + i), 0);
    if (ok) ok = ledWrite(0x0f, 0x55);
    dual_led_status = ok ? 3 : 0x80;
  }
}
void dualBoardCan(bool active, uint16_t offset)
{
#if DUAL_NO_MOTOR_TEST
  active = false;
#endif
  if (dual_can.Instance) {
    (void)HAL_FDCAN_Stop(&dual_can);
    (void)HAL_FDCAN_DeInit(&dual_can);
  }
  __HAL_RCC_FDCAN_CLK_ENABLE();
  gpio(GPIOA, GPIO_PIN_11 | GPIO_PIN_12, GPIO_MODE_AF_PP, GPIO_NOPULL, GPIO_AF9_FDCAN1);
  RCC_PeriphCLKInitTypeDef clk = {0};
  clk.PeriphClockSelection = RCC_PERIPHCLK_FDCAN;
  clk.FdcanClockSelection = RCC_FDCANCLKSOURCE_PCLK1;
  check(HAL_RCCEx_PeriphCLKConfig(&clk));
  memset(&dual_can, 0, sizeof dual_can);
  dual_can.Instance = FDCAN1;
  dual_can.Init.ClockDivider = FDCAN_CLOCK_DIV1;
  dual_can.Init.FrameFormat = FDCAN_FRAME_CLASSIC;
  /* 送信枠を占有しないよう、必要な通知だけをソフトウェアで再試行する。 */
  dual_can.Init.AutoRetransmission = DISABLE;
  /* The command-inhibited application still ACKs valid frames. Otherwise a
     CANRush + this board alone cannot deliver the first discovery request.
     No periodic traffic or legacy control is enabled by this hardware mode. */
  dual_can.Init.Mode = DUAL_NO_MOTOR_TEST ? FDCAN_MODE_BUS_MONITORING : FDCAN_MODE_NORMAL;
  dual_can.Init.NominalPrescaler = 4;
  dual_can.Init.NominalSyncJumpWidth = 4;
  dual_can.Init.NominalTimeSeg1 = 33;
  dual_can.Init.NominalTimeSeg2 = 8;
  dual_can.Init.DataPrescaler = 1;
  dual_can.Init.DataSyncJumpWidth = 1;
  dual_can.Init.DataTimeSeg1 = 1;
  dual_can.Init.DataTimeSeg2 = 1;
  dual_can.Init.StdFiltersNbr = 5;
  dual_can.Init.TxFifoQueueMode = FDCAN_TX_FIFO_OPERATION;
  check(HAL_FDCAN_Init(&dual_can));
  FDCAN_FilterTypeDef f = {0};
  f.IdType = FDCAN_STANDARD_ID;
  f.FilterType = FDCAN_FILTER_RANGE;
  f.FilterConfig = FDCAN_FILTER_TO_RXFIFO0;
  uint32_t first=dualSettingsBoardId()<=1?dualSettingsBoardId()*2:0;
  for(unsigned i=0;i<5;i++) {
    f.FilterIndex=i;f.FilterType=FDCAN_FILTER_DUAL;
    if(i==0) { f.FilterID1=0x120U+first;f.FilterID2=0x130U+first; }
    else if(i==1) { f.FilterID1=0;f.FilterID2=0x350U+first; }
    else if(i==2) { f.FilterType=FDCAN_FILTER_RANGE;f.FilterID1=0x600U+offset;f.FilterID2=0x601U+offset; }
    else if(i==4) { f.FilterID1=0x600;f.FilterID2=0x611; }
    else { f.FilterID1=f.FilterID2=0x5d0U+offset; }
    check(HAL_FDCAN_ConfigFilter(&dual_can,&f));
  }
  if (!active) {
    /* Route all standard/extended/remote observations to passive diagnostic counters. */
    FDCAN_FilterTypeDef all = {0};
    all.IdType = FDCAN_STANDARD_ID;
    all.FilterIndex = 0;
    all.FilterType = FDCAN_FILTER_RANGE;
    all.FilterConfig = FDCAN_FILTER_TO_RXFIFO0;
    all.FilterID1 = 0;
    all.FilterID2 = 0x7ff;
    check(HAL_FDCAN_ConfigFilter(&dual_can, &all));
    check(HAL_FDCAN_ConfigGlobalFilter(&dual_can, FDCAN_ACCEPT_IN_RX_FIFO0, FDCAN_ACCEPT_IN_RX_FIFO0, FDCAN_FILTER_REMOTE, FDCAN_FILTER_REMOTE));
  } else {
    check(HAL_FDCAN_ConfigGlobalFilter(&dual_can, FDCAN_REJECT, FDCAN_REJECT, FDCAN_REJECT_REMOTE, FDCAN_REJECT_REMOTE));
  }
  check(HAL_FDCAN_ActivateNotification(&dual_can, FDCAN_IT_RX_FIFO0_NEW_MESSAGE | FDCAN_IT_RX_FIFO0_MESSAGE_LOST | FDCAN_IT_BUS_OFF, 0));
  HAL_NVIC_SetPriority(FDCAN1_IT0_IRQn, 2, 0);
  HAL_NVIC_EnableIRQ(FDCAN1_IT0_IRQn);
  check(HAL_FDCAN_Start(&dual_can));
}
