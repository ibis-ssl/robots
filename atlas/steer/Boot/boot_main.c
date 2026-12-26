/* 16 KiB独立ブート。出力を停止し、CAN受信・Flash更新・検証済みアプリ起動を担当する。 */
#include <string.h>

#include "dual_settings.h"
#include "fw_update.h"
#include "stm32g4xx_hal.h"
#include "ofw.h"
__attribute__((section(".hardware"), used)) const uint32_t boot_identity[4] = {UPDATE_HARDWARE_ID, UPDATE_FORMAT, 0x34425444UL, OFW_MARK};
static FDCAN_HandleTypeDef can;
static update_state_t state;
static ofw_state_t ofw;
static uint16_t node_offset;
static bool can_active;
static void fail(void)
{
  __disable_irq();
  for (;;) {
  }
}
void SysTick_Handler(void)
{
  HAL_IncTick();
}
void HAL_MspInit(void)
{
  __HAL_RCC_SYSCFG_CLK_ENABLE();
  __HAL_RCC_PWR_CLK_ENABLE();
}
static bool writable(uint32_t address, uint32_t length)
{
  return length != 0U && address >= UPDATE_APP_ADDRESS && address < UPDATE_SETTINGS_ADDRESS && length <= UPDATE_SETTINGS_ADDRESS - address;
}
static bool flashErase(uint32_t address, uint32_t length)
{
  if (!writable(address, length) || (address & 0xFFFU) != 0U || (length & 0xFFFU) != 0U) return false;
  uint32_t page_size = FLASH_PAGE_SIZE;
#if defined(FLASH_OPTR_DBANK)
  if ((FLASH->OPTR & FLASH_OPTR_DBANK) == 0U) page_size = FLASH_PAGE_SIZE_128_BITS;
#endif
  if ((FLASH_SIZE != 0x20000UL && FLASH_SIZE != 0x40000UL) || HAL_FLASH_Unlock() != HAL_OK) return false;
  bool ok = true;
  for (uint32_t at = address; at < address + length; at += page_size) {
    uint32_t base = FLASH_BASE, bank = FLASH_BANK_1, error = 0U;
#if defined(FLASH_OPTR_DBANK)
    if ((FLASH->OPTR & FLASH_OPTR_DBANK) != 0U && at >= FLASH_BASE + FLASH_BANK_SIZE) {
      base += FLASH_BANK_SIZE;
      bank = FLASH_BANK_2;
    }
#endif
    FLASH_EraseInitTypeDef e = {0};
    e.TypeErase = FLASH_TYPEERASE_PAGES;
    e.Banks = bank;
    e.Page = (at - base) / page_size;
    e.NbPages = 1U;
    if (HAL_FLASHEx_Erase(&e, &error) != HAL_OK) {
      ok = false;
      break;
    }
  }
  HAL_FLASH_Lock();
  return ok;
}
static bool flashWrite(uint32_t address, const uint8_t * data, uint32_t length)
{
  if (!writable(address, length) || ((address | length) & 7U) != 0U || HAL_FLASH_Unlock() != HAL_OK) return false;
  bool ok = true;
  for (uint32_t i = 0; i < length; i += 8U) {
    uint64_t word;
    memcpy(&word, data + i, 8U);
    if (HAL_FLASH_Program(FLASH_TYPEPROGRAM_DOUBLEWORD, address + i, word) != HAL_OK) {
      ok = false;
      break;
    }
  }
  HAL_FLASH_Lock();
  return ok;
}
static const uint8_t * flashRead(uint32_t address)
{
  return (const uint8_t *)address;
}
static void clockInit(void)
{
  RCC_OscInitTypeDef o = {0};
  RCC_ClkInitTypeDef c = {0};
  HAL_PWREx_ControlVoltageScaling(PWR_REGULATOR_VOLTAGE_SCALE1_BOOST);
  o.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  o.HSEState = RCC_HSE_ON;
  o.PLL.PLLState = RCC_PLL_ON;
  o.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  o.PLL.PLLM = RCC_PLLM_DIV1;
  o.PLL.PLLN = 42U;
  o.PLL.PLLP = RCC_PLLP_DIV2;
  o.PLL.PLLQ = RCC_PLLQ_DIV2;
  o.PLL.PLLR = RCC_PLLR_DIV2;
  if (HAL_RCC_OscConfig(&o) != HAL_OK) fail();
  c.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
  c.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  c.AHBCLKDivider = RCC_SYSCLK_DIV1;
  c.APB1CLKDivider = RCC_HCLK_DIV1;
  c.APB2CLKDivider = RCC_HCLK_DIV1;
  if (HAL_RCC_ClockConfig(&c, FLASH_LATENCY_4) != HAL_OK) fail();
}
void HAL_FDCAN_MspInit(FDCAN_HandleTypeDef * h)
{
  (void)h;
  RCC_PeriphCLKInitTypeDef c = {0};
  GPIO_InitTypeDef g = {0};
  c.PeriphClockSelection = RCC_PERIPHCLK_FDCAN;
  c.FdcanClockSelection = RCC_FDCANCLKSOURCE_PCLK1;
  if (HAL_RCCEx_PeriphCLKConfig(&c) != HAL_OK) fail();
  __HAL_RCC_FDCAN_CLK_ENABLE();
  __HAL_RCC_GPIOA_CLK_ENABLE();
  g.Pin = GPIO_PIN_11 | GPIO_PIN_12;
  g.Mode = GPIO_MODE_AF_PP;
  g.Pull = GPIO_NOPULL;
  g.Speed = GPIO_SPEED_FREQ_LOW;
  g.Alternate = GPIO_AF9_FDCAN1;
  HAL_GPIO_Init(GPIOA, &g);
}
static void canInit(void)
{
  can.Instance = FDCAN1;
  can.Init.ClockDivider = FDCAN_CLOCK_DIV1;
  can.Init.FrameFormat = FDCAN_FRAME_CLASSIC;
  can.Init.Mode = can_active ? FDCAN_MODE_NORMAL : FDCAN_MODE_BUS_MONITORING;
  can.Init.AutoRetransmission = DISABLE;
  can.Init.TransmitPause = DISABLE;
  can.Init.ProtocolException = DISABLE;
  can.Init.NominalPrescaler = 4;
  can.Init.NominalSyncJumpWidth = 4;
  can.Init.NominalTimeSeg1 = 33;
  can.Init.NominalTimeSeg2 = 8;
  can.Init.DataPrescaler = 1;
  can.Init.DataSyncJumpWidth = 1;
  can.Init.DataTimeSeg1 = 1;
  can.Init.DataTimeSeg2 = 1;
  can.Init.StdFiltersNbr = 5;
  can.Init.ExtFiltersNbr = 0;
  can.Init.TxFifoQueueMode = FDCAN_TX_FIFO_OPERATION;
  if (HAL_FDCAN_Init(&can) != HAL_OK) fail();
  FDCAN_FilterTypeDef f = {0};
  f.IdType = FDCAN_STANDARD_ID;
  f.FilterType = FDCAN_FILTER_RANGE;
  f.FilterConfig = FDCAN_FILTER_TO_RXFIFO0;
  f.FilterIndex = 1;
  f.FilterID1 = f.FilterID2 = 0x408U + node_offset;
  if (HAL_FDCAN_ConfigFilter(&can, &f) != HAL_OK) fail();
  f.FilterIndex = 2;
  f.FilterID1 = f.FilterID2 = 0x428U + node_offset;
  if (HAL_FDCAN_ConfigFilter(&can, &f) != HAL_OK) fail();
  f.FilterIndex = 3;
  f.FilterID1 = 0x480;
  f.FilterID2 = 0x4ff;
  if (HAL_FDCAN_ConfigFilter(&can, &f) != HAL_OK) fail();
  f.FilterIndex = 4;
  f.FilterType = FDCAN_FILTER_DUAL;
  f.FilterID1 = 0x600;
  f.FilterID2 = 0x610;
  if (HAL_FDCAN_ConfigFilter(&can, &f) != HAL_OK) fail();
  f.FilterType = FDCAN_FILTER_RANGE;
  f.FilterIndex = 0;
  f.FilterID1 = FW_UPDATE_CONTROL_ID + node_offset;
  f.FilterID2 = FW_UPDATE_DATA_ID + node_offset;
  if (
    HAL_FDCAN_ConfigFilter(&can, &f) != HAL_OK || HAL_FDCAN_ConfigGlobalFilter(&can, FDCAN_REJECT, FDCAN_REJECT, FDCAN_REJECT_REMOTE, FDCAN_REJECT_REMOTE) != HAL_OK || HAL_FDCAN_Start(&can) != HAL_OK)
    fail();
}
/* Called before PLL/peripheral setup, so app sees reset-equivalent clock state. */
__attribute__((noreturn, naked)) static void jump(uint32_t sp, uint32_t entry)
{
  __asm volatile("msr msp, r0\n cpsie i\n bx r1\n");
}
/* ブートの送信元はこの関数だけ。応答を作り直さず、未送信確定時だけ再投入する。 */
static void sendReply(FDCAN_TxHeaderTypeDef *tx, uint8_t reply[8])
{
  uint32_t start = HAL_GetTick();
  for (unsigned attempt = 0; attempt < 5U; ++attempt) {
    while (!HAL_FDCAN_GetTxFifoFreeLevel(&can)) {
      if (HAL_GetTick() - start >= 10U) return;
    }
    if (HAL_GetTick() - start >= 10U ||
        HAL_FDCAN_AddMessageToTxFifoQ(&can, tx, reply) != HAL_OK) return;
    uint32_t mask = HAL_FDCAN_GetLatestTxFifoQRequestBuffer(&can);
    while (can.Instance->TXBRP & mask) {
      if (HAL_GetTick() - start >= 10U) {
        (void)HAL_FDCAN_AbortTxRequest(&can, mask);
        return;
      }
    }
    if ((can.Instance->TXBTO & mask) || !(can.Instance->TXBCF & mask) || attempt == 4U) return;
    /* 1 kHzの帰還との競合を避けるため、再投入までの間隔を変える。 */
    uint32_t cycle = DWT->CYCCNT;
    uint32_t delay = (SystemCoreClock / 1000000U) * (337U + 173U * attempt);
    while (DWT->CYCCNT - cycle < delay) {
      if (HAL_GetTick() - start >= 10U) return;
    }
  }
}

int main(void)
{
  /* Both V4 drivers coast and both sensor chip selects stay inactive from entry. */
  RCC->AHB2ENR |= RCC_AHB2ENR_GPIOAEN | RCC_AHB2ENR_GPIOBEN;
  (void)RCC->AHB2ENR;
  GPIOA->BSRR = (GPIO_PIN_2 | GPIO_PIN_3 | GPIO_PIN_8 | GPIO_PIN_9) << 16;
  GPIOB->BSRR = GPIO_PIN_1 | GPIO_PIN_12;
  GPIOA->MODER = (GPIOA->MODER & ~((3U << 4) | (3U << 6) | (3U << 16) | (3U << 18))) | (1U << 4) | (1U << 6) | (1U << 16) | (1U << 18);
  GPIOB->MODER = (GPIOB->MODER & ~((3U << 2) | (3U << 24))) | (1U << 2) | (1U << 24);
  HAL_Init();
  __HAL_RCC_PWR_CLK_ENABLE();
  HAL_PWR_EnableBkUpAccess();
  __HAL_RCC_RTCAPB_CLK_ENABLE();
  bool use_ofw = TAMP->BKP0R == OFW_REQUEST;
  bool requested = use_ofw || TAMP->BKP0R == FW_UPDATE_BOOT_REQUEST;
  TAMP->BKP0R = 0U;
  const update_flash_t flash = {flashErase, flashWrite, flashRead};
  if (!requested && updateApplicationValid(&flash)) {
    const uint32_t * v = (const uint32_t *)UPDATE_APP_ADDRESS;
    __disable_irq();
    SysTick->CTRL = 0U;
    SysTick->LOAD = 0U;
    SysTick->VAL = 0U;
    SCB->ICSR = SCB_ICSR_PENDSTCLR_Msk | SCB_ICSR_PENDSVCLR_Msk;
    for (unsigned i = 0; i < 8U; i++) {
      NVIC->ICER[i] = 0xFFFFFFFFU;
      NVIC->ICPR[i] = 0xFFFFFFFFU;
    }
    SCB->VTOR = UPDATE_APP_ADDRESS;
    __DSB();
    __ISB();
    jump(v[0], v[1]);
  }
  dualSettingsInit();
  node_offset = dualSettingsOffset();
  clockInit();
  CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
  DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
  can_active = requested;
  canInit();
  updateInit(&state, &flash);
  updateInit(&ofw.image, &flash);
  uint32_t board = dualSettingsBoardId();
  for (;;) {
    if ((can.Instance->PSR & FDCAN_PSR_BO) != 0U) CLEAR_BIT(can.Instance->CCCR, FDCAN_CCCR_INIT);
    if (HAL_FDCAN_GetRxFifoFillLevel(&can, FDCAN_RX_FIFO0) == 0U) continue;
    FDCAN_RxHeaderTypeDef rx;
    uint8_t input[64], reply[8];
    if (HAL_FDCAN_GetRxMessage(&can, FDCAN_RX_FIFO0, &rx, input) != HAL_OK) continue;
    if (rx.IdType != FDCAN_STANDARD_ID || rx.RxFrameType != FDCAN_DATA_FRAME || rx.FDFormat != FDCAN_CLASSIC_CAN) continue;
    if (rx.Identifier == 0x408U + node_offset || rx.Identifier == 0x428U + node_offset) {
      if (rx.DataLength == FDCAN_DLC_BYTES_5 && input[0] == 2 && !(input[1] | input[2] | input[3] | input[4])) NVIC_SystemReset();
      continue;
    }
    if (rx.DataLength != FDCAN_DLC_BYTES_8) continue;
    bool start_ofw = ofwEnter(rx.Identifier, input, board);
    static const uint8_t enter[8] = {UPDATE_ENTER, 0, 0, 0, 0, 0, 0, 0};
    bool start_old = rx.Identifier == FW_UPDATE_CONTROL_ID + node_offset && !memcmp(input, enter, 8);
    if (!can_active) {
      if (!start_ofw && !start_old) continue;
      /* Invalid-app recovery is silent until an explicit addressed ENTER. */
      HAL_FDCAN_Stop(&can);
      HAL_FDCAN_DeInit(&can);
      can_active = true;
      canInit();
    }
    if (start_ofw || start_old) {
      if (start_ofw != use_ofw) {
        memset(&ofw, 0, sizeof ofw);
        updateInit(&ofw.image, &flash);
        updateInit(&state, &flash);
      }
      use_ofw = start_ofw;
    }
    if (use_ofw) {
      if (board > 1 || !ofwHandle(&ofw, 32+board, rx.Identifier, input, reply)) continue;
    } else {
      if (rx.Identifier != FW_UPDATE_CONTROL_ID + node_offset && rx.Identifier != FW_UPDATE_DATA_ID + node_offset) continue;
      updateHandle(&state, rx.Identifier == FW_UPDATE_DATA_ID + node_offset, input, 8U, reply);
    }
    FDCAN_TxHeaderTypeDef tx = {0};
    tx.Identifier = use_ofw ? 0x650U+32+board : FW_UPDATE_REPLY_ID + node_offset;
    tx.IdType = FDCAN_STANDARD_ID;
    tx.TxFrameType = FDCAN_DATA_FRAME;
    tx.DataLength = FDCAN_DLC_BYTES_8;
    tx.ErrorStateIndicator = FDCAN_ESI_ACTIVE;
    tx.BitRateSwitch = FDCAN_BRS_OFF;
    tx.FDFormat = FDCAN_CLASSIC_CAN;
    sendReply(&tx, reply);
    if (state.reboot || ofw.image.reboot) {
      HAL_Delay(20U);
      NVIC_SystemReset();
    }
  }
}
