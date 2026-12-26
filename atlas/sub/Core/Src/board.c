/* STM32G431K6U6 clocks, pin mux, timer, ADC and bus drivers for Atlas V1. */
#include "board.h"

#include <string.h>
static ADC_HandleTypeDef adc;
#ifndef ATLAS_IR_DARK
static ADC_HandleTypeDef receiver;
#endif
static FDCAN_HandleTypeDef can;
static I2C_HandleTypeDef i2c;
static IWDG_HandleTypeDef dog;
static UART_HandleTypeDef debug, esc;
volatile bool rgb_ready;
unsigned esc_bias;
volatile uint32_t fault_line, can_commands;
#define CHECK(call)                \
  do {                             \
    if ((call) != HAL_OK) { fault_line = __LINE__; fault(); } \
  } while (0)

void fault(void)
{
  __disable_irq();
  if (__HAL_RCC_TIM1_IS_CLK_ENABLED()) TIM1->BDTR &= ~TIM_BDTR_MOE;
  if (__HAL_RCC_GPIOA_IS_CLK_ENABLED()) emit(-1);
  for (;;) __WFI();
}
void HardFault_Handler(void) { fault(); }
void NMI_Handler(void) { fault(); }
void SysTick_Handler(void) { HAL_IncTick(); }

static void clock_init(void)
{
  __HAL_RCC_PWR_CLK_ENABLE();
  __HAL_RCC_SYSCFG_CLK_ENABLE();
  SET_BIT(PWR->CR3, PWR_CR3_UCPD_DBDIS);
  CHECK(HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1_BOOST));
  RCC_OscInitTypeDef osc = {
    .OscillatorType = RCC_OSCILLATORTYPE_HSE | RCC_OSCILLATORTYPE_HSI,
    .HSEState = RCC_HSE_ON,
    .HSIState = RCC_HSI_ON,
    .HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT,
    .PLL = {.PLLState = RCC_PLL_ON, .PLLSource = RCC_PLLSOURCE_HSE, .PLLM = RCC_PLLM_DIV2, .PLLN = 80, .PLLP = RCC_PLLP_DIV2, .PLLQ = RCC_PLLQ_DIV2, .PLLR = RCC_PLLR_DIV2}};
  CHECK(HAL_RCC_OscConfig(&osc));
  RCC_ClkInitTypeDef clk = {
    .ClockType = RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2,
    .SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK,
    .AHBCLKDivider = RCC_SYSCLK_DIV1,
    .APB1CLKDivider = RCC_HCLK_DIV1,
    .APB2CLKDivider = RCC_HCLK_DIV1};
  CHECK(HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_4));
  if (SystemCoreClock != 160000000U) fault();
  RCC_PeriphCLKInitTypeDef per = {
    .PeriphClockSelection = RCC_PERIPHCLK_FDCAN | RCC_PERIPHCLK_I2C1 | RCC_PERIPHCLK_ADC12,
    .FdcanClockSelection = RCC_FDCANCLKSOURCE_PCLK1,
    .I2c1ClockSelection = RCC_I2C1CLKSOURCE_HSI,
    .Adc12ClockSelection = RCC_ADC12CLKSOURCE_SYSCLK};
  CHECK(HAL_RCCEx_PeriphCLKConfig(&per));
  HAL_RCC_EnableCSS();
}
static void pin(GPIO_TypeDef * port, uint16_t bits, uint32_t mode, uint32_t pull, uint32_t af)
{
  GPIO_InitTypeDef gpio = {.Pin = bits, .Mode = mode, .Pull = pull, .Speed = GPIO_SPEED_FREQ_HIGH, .Alternate = af};
  HAL_GPIO_Init(port, &gpio);
}

void emit(int channel)
{
#if defined(ATLAS_BENCH) || defined(ATLAS_MOTOR)
  channel = -1;
#endif
  const uint32_t mask = GPIO_PIN_4 | GPIO_PIN_6;
  uint32_t on = channel == 0 ? GPIO_PIN_4 : (channel == 1 ? GPIO_PIN_6 : 0);
  GPIOA->BSRR = on | ((mask ^ on) << 16);  // PA4/PA6 directly source IR LEDs via R3/R4.
}

static void gpio_init(void)
{
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOB_CLK_ENABLE();
  emit(-1);
  pin(GPIOA, GPIO_PIN_4 | GPIO_PIN_6, GPIO_MODE_OUTPUT_PP, GPIO_NOPULL, 0);
  pin(GPIOB, GPIO_PIN_6, GPIO_MODE_OUTPUT_PP, GPIO_NOPULL, 0);
  pin(GPIOB, GPIO_PIN_3 | GPIO_PIN_5, GPIO_MODE_INPUT, GPIO_PULLUP, 0);
  pin(GPIOA, GPIO_PIN_1, GPIO_MODE_ANALOG, GPIO_NOPULL, 0);
  pin(GPIOB, GPIO_PIN_0, GPIO_MODE_ANALOG, GPIO_NOPULL, 0);
#if defined(ATLAS_BENCH) || defined(ATLAS_MOTOR)
  pin(GPIOA, GPIO_PIN_12, GPIO_MODE_INPUT, GPIO_PULLUP, 0);
  pin(GPIOA, GPIO_PIN_9, GPIO_MODE_INPUT, GPIO_PULLDOWN, 0);
#else
  pin(GPIOA, GPIO_PIN_11 | GPIO_PIN_12, GPIO_MODE_AF_PP, GPIO_NOPULL, GPIO_AF9_FDCAN1);
#endif
  // Passive startup observation, never drive the ESC telemetry wire.
  pin(GPIOA, GPIO_PIN_10, GPIO_MODE_INPUT, GPIO_PULLDOWN, 0);
  HAL_Delay(1);
  esc_bias = (GPIOA->IDR >> 10) & 1U;
  pin(GPIOA, GPIO_PIN_10, GPIO_MODE_AF_PP, GPIO_PULLUP, GPIO_AF7_USART1);
  HAL_Delay(1);
  esc_bias |= ((GPIOA->IDR >> 10) & 1U) << 1;
  pin(GPIOA, GPIO_PIN_2 | GPIO_PIN_3, GPIO_MODE_AF_PP, GPIO_PULLUP, GPIO_AF7_USART2);
  pin(GPIOA, GPIO_PIN_15, GPIO_MODE_AF_OD, GPIO_NOPULL, GPIO_AF4_I2C1);
  pin(GPIOB, GPIO_PIN_7, GPIO_MODE_AF_OD, GPIO_NOPULL, GPIO_AF4_I2C1);
}

static void configure_adc(ADC_HandleTypeDef *h, ADC_TypeDef *instance, uint32_t channel)
{
  h->Instance = instance;
  h->Init = (ADC_InitTypeDef){
    .ClockPrescaler = ADC_CLOCK_ASYNC_DIV4,
    .Resolution = ADC_RESOLUTION_12B,
    .DataAlign = ADC_DATAALIGN_RIGHT,
    .EOCSelection = ADC_EOC_SINGLE_CONV,
#ifdef ATLAS_IR_DARK
    .ScanConvMode = ADC_SCAN_ENABLE,
    .NbrOfConversion = 2,
    .ExternalTrigConv = ADC_EXTERNALTRIG_T2_TRGO,
    .ExternalTrigConvEdge = ADC_EXTERNALTRIGCONVEDGE_RISING,
    .DMAContinuousRequests = ENABLE,
#else
    .ScanConvMode = ADC_SCAN_DISABLE,
    .NbrOfConversion = 1,
    .ContinuousConvMode = ENABLE,
    .ExternalTrigConv = ADC_SOFTWARE_START,
#endif
    .Overrun = ADC_OVR_DATA_OVERWRITTEN};
  CHECK(HAL_ADC_Init(h));
  ADC_ChannelConfTypeDef cfg = {.Channel = channel, .Rank = ADC_REGULAR_RANK_1,
    .SamplingTime = instance == ADC2 ? ADC_SAMPLETIME_92CYCLES_5 : ADC_SAMPLETIME_247CYCLES_5,
    .SingleDiff = ADC_SINGLE_ENDED, .OffsetNumber = ADC_OFFSET_NONE};
  CHECK(HAL_ADC_ConfigChannel(h, &cfg));
#ifdef ATLAS_IR_DARK
  cfg.Channel = ADC_CHANNEL_15;
  cfg.Rank = ADC_REGULAR_RANK_2;
  CHECK(HAL_ADC_ConfigChannel(h, &cfg));
#endif
  CHECK(HAL_ADCEx_Calibration_Start(h, ADC_SINGLE_ENDED));
}

static void enable_adc(ADC_TypeDef *unit)
{
  unit->ISR = ADC_ISR_ADRDY;
  unit->CR |= ADC_CR_ADEN;
  uint32_t start = HAL_GetTick();
  while (!(unit->ISR & ADC_ISR_ADRDY))
    if (HAL_GetTick() - start > 5) fault();
#ifndef ATLAS_IR_DARK
  unit->ISR = ADC_ISR_EOC | ADC_ISR_EOS | ADC_ISR_OVR;
  unit->CR |= ADC_CR_ADSTART;
  while (!(unit->ISR & ADC_ISR_EOC))
    if (HAL_GetTick() - start > 5) fault();
#endif
}

static void adc_init(void)
{
  __HAL_RCC_ADC12_CLK_ENABLE();
#ifdef ATLAS_IR_DARK
  configure_adc(&adc, ADC1, ADC_CHANNEL_2);
#else
  /* Orion Subと同じく電池と受光を独立して連続変換する。 */
  configure_adc(&adc, ADC1, ADC_CHANNEL_15);
  configure_adc(&receiver, ADC2, ADC_CHANNEL_2);
#endif
  HAL_Delay(1);
  enable_adc(ADC1);
#ifndef ATLAS_IR_DARK
  enable_adc(ADC2);
#endif
}

#ifdef ATLAS_IR_DARK
#include <stdio.h>
/* TIM2から20または16 µsごとにPA1、PB0を順次変換。DMAの完了したペアだけを読む。 */
static volatile uint16_t ring[256][2];
static uint16_t capture[4096][2];
static unsigned cursor(void) { return (256U - (DMA1_Channel1->CNDTR + 1U) / 2U) & 255U; }

static void start_dark_adc(void)
{
  __HAL_RCC_TIM2_CLK_ENABLE();
  __HAL_RCC_DMA1_CLK_ENABLE();
  __HAL_RCC_DMAMUX1_CLK_ENABLE();
  TIM2->ARR = 160000000U / DARK_RATE - 1U;
  TIM2->EGR = TIM_EGR_UG;
  TIM2->CR2 = TIM_CR2_MMS_1;
  DMAMUX1_Channel0->CCR = DMA_REQUEST_ADC1;
  DMA1_Channel1->CPAR = (uint32_t)&ADC1->DR;
  DMA1_Channel1->CMAR = (uint32_t)ring;
  DMA1_Channel1->CNDTR = 512;
  DMA1_Channel1->CCR = DMA_CCR_MINC | DMA_CCR_MSIZE_0 | DMA_CCR_PSIZE_0 | DMA_CCR_CIRC | DMA_CCR_EN;
  ADC1->CFGR |= ADC_CFGR_DMAEN | ADC_CFGR_DMACFG;
  ADC1->CR |= ADC_CR_ADSTART;
  TIM2->CR1 = TIM_CR1_CEN;
}

void sample(uint16_t *ball, uint16_t *batt)
{
  unsigned i = (cursor() - 1U) & 255U;
  *ball = ring[i][0];
  *batt = ring[i][1];
}

void dark_capture(uint32_t now)
{
  static unsigned block, read, used, sent;
  static uint32_t start, last;
  static bool ready, recording;
  bool green = (block % 4U) >= 2U;
  if (!ready) {
    if (!dark_rgb(green)) return;
    ready = true;
    start = now;
    return;
  }
  if (now - start < 200U) return;
  if (used < 4096U) {
    unsigned end = cursor();
    if (!recording || now - last >= 4U) {
      recording = true;
      read = end;
      used = 0;
    }
    last = now;
    while (read != end && used < 4096U) {
      capture[used][0] = ring[read][0];
      capture[used++][1] = ring[read][1];
      read = (read + 1U) & 255U;
    }
    return;
  }
  char line[112];
  int len = snprintf(line, sizeof line, "D,%u,%u,%u,%lu,", block, green, sent,
                     (unsigned long)(ADC1->ISR & ADC_ISR_OVR));
  for (unsigned i=0; i<8; ++i, ++sent)
    len += snprintf(line+len, sizeof line-len, "%04x%04x", capture[sent][0], capture[sent][1]);
  snprintf(line+len, sizeof line-len, "\r\n");
  debug_log(line);
  if (sent == 4096U) {
    sent = used = 0;
    ++block;
    recording = false;
    ready = false;
  }
}
#else
void sample(uint16_t * ball, uint16_t * batt)
{
  /* 読み出し間の上書きは正常。変換が停止したまま旧値を使わない。 */
  *ball = ADC2->DR;
  *batt = ADC1->DR;
  if (!(ADC2->CR & ADC_CR_ADSTART) || !(ADC1->CR & ADC_CR_ADSTART)) fault();
}
#endif

static void can_init(void)
{
  __HAL_RCC_FDCAN_CLK_ENABLE();
  can.Instance = FDCAN1;
  can.Init = (FDCAN_InitTypeDef){
    .ClockDivider = FDCAN_CLOCK_DIV2,
    .FrameFormat = FDCAN_FRAME_CLASSIC,
#if defined(ATLAS_BENCH) || defined(ATLAS_MOTOR)
    .Mode = FDCAN_MODE_INTERNAL_LOOPBACK,
#else
    .Mode = FDCAN_MODE_NORMAL,
#endif
    .AutoRetransmission = DISABLE,
    .NominalPrescaler = 5,
    .NominalSyncJumpWidth = 1,
    .NominalTimeSeg1 = 13,
    .NominalTimeSeg2 = 2,
    .DataPrescaler = 5,
    .DataSyncJumpWidth = 1,
    .DataTimeSeg1 = 13,
    .DataTimeSeg2 = 2,
    .StdFiltersNbr = 3,
    .TxFifoQueueMode = FDCAN_TX_FIFO_OPERATION};
  CHECK(HAL_FDCAN_Init(&can));
  FDCAN_FilterTypeDef f = {.IdType = FDCAN_STANDARD_ID, .FilterType = FDCAN_FILTER_MASK, .FilterConfig = FDCAN_FILTER_TO_RXFIFO0, .FilterID1 = CMD_ID, .FilterID2 = 0x7ff};
  CHECK(HAL_FDCAN_ConfigFilter(&can, &f));
#ifdef ATLAS_RESIDENT
  f.FilterIndex = 1;
  f.FilterID1 = 0x611;
  CHECK(HAL_FDCAN_ConfigFilter(&can, &f));
  f.FilterIndex = 2;
  f.FilterID1 = 0x600;
  CHECK(HAL_FDCAN_ConfigFilter(&can, &f));
#endif
  CHECK(HAL_FDCAN_ConfigGlobalFilter(&can, FDCAN_REJECT, FDCAN_REJECT, FDCAN_REJECT_REMOTE, FDCAN_REJECT_REMOTE));
  CHECK(HAL_FDCAN_Start(&can));
}

#include "boot_config.h"
#ifdef ATLAS_RESIDENT
#ifndef ATLAS_BUILD_ID
#error "Build via Script/build_can.py with an explicit ATLAS_BUILD_ID"
#endif
__attribute__((used, section(".fwver"))) const uint32_t version[4] = {0x52565746, ATLAS_BUILD_ID, ATLAS_MARKER, BOOT_APP_BASE};
volatile bool update_requested;
void enter_update(void)
{
  __disable_irq();
  TIM1->BDTR &= ~TIM_BDTR_MOE;
  emit(-1);
  ATLAS_REQUEST = ATLAS_REQUEST_MAGIC;
  __DSB();
  NVIC_SystemReset();
}
#endif
bool can_receive(Drive * drive, uint32_t now)
{
  bool off = (FDCAN1->PSR & FDCAN_PSR_BO) != 0;
  if (off) CLEAR_BIT(FDCAN1->CCCR, FDCAN_CCCR_INIT);
  for (int i = 0; i < 3 && HAL_FDCAN_GetRxFifoFillLevel(&can, FDCAN_RX_FIFO0); i++) {
    FDCAN_RxHeaderTypeDef h;
    uint8_t bytes[64];
    if (HAL_FDCAN_GetRxMessage(&can, FDCAN_RX_FIFO0, &h, bytes) != HAL_OK) return false;
#ifdef ATLAS_RESIDENT
    if (h.IdType == FDCAN_STANDARD_ID && h.RxFrameType == FDCAN_DATA_FRAME && h.FDFormat == FDCAN_CLASSIC_CAN && h.DataLength == FDCAN_DLC_BYTES_8) {
      if (h.Identifier == 0x611) {
        if (bytes[0] == ATLAS_NODE) {
          if (!memcmp(bytes + 1, ATLAS_ID_QUERY, 4)) {
            can_send(0x664, "ASB1APP1", 8);
            continue;
          }
          uint32_t reply[2] = {*(volatile uint32_t *)(BOOT_APP_BASE + 0x404), *(volatile uint32_t *)(BOOT_METADATA_BASE + 28)};
          can_send(0x664, reply, 8);
        }
        continue;
      }
      if (h.Identifier == 0x600) {
        if (!memcmp(bytes, "OFWUP", 5) && bytes[5] == 4) update_requested = true;
        continue;
      }
    }
#endif
    if (h.Identifier != CMD_ID || h.IdType != FDCAN_STANDARD_ID || h.RxFrameType != FDCAN_DATA_FRAME || h.FDFormat != FDCAN_CLASSIC_CAN || h.DataLength != FDCAN_DLC_BYTES_8)
      drive->live = false;
    else if (!off) {
      command(drive, now, bytes);
      if (drive->live) can_commands++;
    }
  }
  return !off;
}

// A completion during this tick must still be observable at the next poll.
// Do not reuse its FIFO slot, including for maintenance replies.
static uint32_t reserved;
void poll_reports(Reports *r)
{
  uint32_t pending = FDCAN1->TXBRP;
  report_complete(r, pending, FDCAN1->TXBTO);
  reserved = 0;
  for (unsigned i = 0; i < REPORT_COUNT; ++i) reserved |= r->tx[i].mask;
}

bool can_send(uint32_t id, const void * data, unsigned len)
{
  uint8_t bytes[8] = {0};
  if (len > 8 || !HAL_FDCAN_GetTxFifoFreeLevel(&can)) return false;
  unsigned put = (FDCAN1->TXFQS & FDCAN_TXFQS_TFQPI) >> FDCAN_TXFQS_TFQPI_Pos;
  if (reserved & (1U << put)) return false;
  memcpy(bytes, data, len);
  FDCAN_TxHeaderTypeDef h = {
    .Identifier = id,
    .IdType = FDCAN_STANDARD_ID,
    .TxFrameType = FDCAN_DATA_FRAME,
    .DataLength = FDCAN_DLC_BYTES_8,
    .FDFormat = FDCAN_CLASSIC_CAN,
    .BitRateSwitch = FDCAN_BRS_OFF,
    .ErrorStateIndicator = FDCAN_ESI_ACTIVE,
    .TxEventFifoControl = FDCAN_NO_TX_EVENTS};
  return HAL_FDCAN_AddMessageToTxFifoQ(&can, &h, bytes) == HAL_OK;
}

// Only TIM6 writes to the hardware FIFO during normal operation.
void send_reports(Reports *r)
{
  static const uint16_t ids[] = {BALL_ID, SPEED_ID, VOLT_ID};
  for (unsigned i = 0; i < REPORT_COUNT; ++i) {
    Report *t = &r->tx[i];
    if (t->mask && (t->obsolete || !t->remaining)) FDCAN1->TXBCR = t->mask;
    if (t->obsolete && t->remaining == 1) ++r->dropped;
    if (!report_due(t, i)) continue;
    const uint32_t words[2] = {t->payload, t->extra};
    if (can_send(ids[i], words, sizeof words)) {
      t->mask = can.LatestTxFifoQRequest;
      reserved |= t->mask;
    } else if (!t->remaining) ++r->dropped;
  }
}

static void serial_init(void)
{
  __HAL_RCC_USART1_CLK_ENABLE();
  __HAL_RCC_USART2_CLK_ENABLE();
  // Count intervals containing falling edges independently of the UART.
  // EXTI10 defaults to PA10. No NVIC interrupt is enabled for this line.
  EXTI->FTSR1 |= EXTI_FTSR1_FT10;
  EXTI->PR1 = EXTI_PR1_PIF10;
  EXTI->IMR1 |= EXTI_IMR1_IM10;
  esc.Instance = USART1;
  esc.Init = (UART_InitTypeDef){.BaudRate = 115200, .WordLength = UART_WORDLENGTH_8B, .StopBits = UART_STOPBITS_1, .Mode = UART_MODE_RX, .OverSampling = UART_OVERSAMPLING_16};
  CHECK(HAL_UART_Init(&esc));
  debug.Instance = USART2;
  debug.Init = esc.Init;
  debug.Init.Mode = UART_MODE_TX_RX;
#ifdef ATLAS_MOTOR
  debug.Init.BaudRate = 115200;
#else
  debug.Init.BaudRate = 2000000;
#endif
  CHECK(HAL_UART_Init(&debug));
}
void debug_log(const char * s) { HAL_UART_Transmit(&debug, (const uint8_t *)s, strlen(s), 18); }

static bool write_rgb(uint8_t reg, uint8_t value)
{
  uint8_t msg[] = {reg, value};
  return HAL_I2C_Master_Transmit(&i2c, 0x2c << 1, msg, 2, 3) == HAL_OK;
}
void lights(uint8_t r, uint8_t g, uint8_t b)
{
  if (!rgb_ready) {
    if (!write_rgb(0, 1)) return;
    HAL_Delay(1);
    if (!write_rgb(1, 0) || !write_rgb(2, 7) || !write_rgb(0x14, 25) || !write_rgb(0x15, 25) || !write_rgb(0x16, 25) || !write_rgb(0x0f, 0x55)) return;
    rgb_ready = true;
  }
  rgb_ready = write_rgb(0x18, r / 4) && write_rgb(0x19, g / 4) && write_rgb(0x1a, b / 4);
}

#ifdef ATLAS_IR_DARK
bool dark_rgb(bool green)
{
  if (!green) {
    rgb_ready = false;
    return write_rgb(0, 0);
  }
  lights(0,64,0);
  return rgb_ready;
}
#endif
void board_init(void)
{
  HAL_Init();
  clock_init();
  gpio_init();
  adc_init();
  serial_init();
  can_init();
  __HAL_RCC_I2C1_CLK_ENABLE();
  i2c.Instance = I2C1;
  i2c.Init.Timing = 0x30420F13;  // HSI16, standard mode
  i2c.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
  CHECK(HAL_I2C_Init(&i2c));
}

void start_control(void)
{
  dog.Instance = IWDG;
  dog.Init = (IWDG_InitTypeDef){.Prescaler = IWDG_PRESCALER_32, .Reload = 249, .Window = IWDG_WINDOW_DISABLE};
  CHECK(HAL_IWDG_Init(&dog));
  __HAL_RCC_TIM1_CLK_ENABLE();
  TIM1->PSC = 159;
  TIM1->ARR = 19999;
  TIM1->CCR2 = NEUTRAL_US;
  TIM1->CCMR1 = TIM_CCMR1_OC2M_2 | TIM_CCMR1_OC2M_1 | TIM_CCMR1_OC2PE;
  TIM1->CCER = TIM_CCER_CC2E;
  TIM1->EGR = TIM_EGR_UG;
#ifndef ATLAS_BENCH
  pin(GPIOA, GPIO_PIN_9, GPIO_MODE_AF_PP, GPIO_PULLDOWN, GPIO_AF6_TIM1);
  TIM1->BDTR = TIM_BDTR_MOE;
#endif
  TIM1->CR1 = TIM_CR1_CEN;
  HAL_NVIC_SetPriority(USART1_IRQn, 2, 0);
  HAL_NVIC_EnableIRQ(USART1_IRQn);
  USART1->CR1 |= USART_CR1_RXNEIE_RXFNEIE;
  __HAL_RCC_TIM6_CLK_ENABLE();
#ifdef ATLAS_IR_DARK
  start_dark_adc();
#endif
  TIM6->PSC = 159;
  TIM6->ARR = 499;
  TIM6->EGR = TIM_EGR_UG;
  TIM6->SR = 0;
  HAL_NVIC_SetPriority(TIM6_DAC_IRQn, 1, 0);
  HAL_NVIC_EnableIRQ(TIM6_DAC_IRQn);
  TIM6->DIER = TIM_DIER_UIE;
  TIM6->CR1 = TIM_CR1_CEN;
}
void watchdog(void) { HAL_IWDG_Refresh(&dog); }

