/* Atlas G431 OFW-CAN v2 receiver. No motor PWM during update. */
#include "boot_can_update.h"

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "boot_config.h"
#include "boot_crc32c.h"
#include "boot_image.h"
#include "stm32g4xx_hal.h"

#define CAN_COMMAND_ID UINT32_C(0x610)
#define CAN_VERSION_ID UINT32_C(0x611)
#define CAN_DATA_ID_BASE UINT32_C(0x480)
#define CAN_DATA_ID_LAST UINT32_C(0x4FF)
#define CAN_RESPONSE_ID UINT32_C(0x654)
#define NODE_ID ATLAS_NODE
#define BLOCK_CAPACITY 896U
#define RX_FIFO_CAPACITY 32U

enum { CMD_HELLO = 1, CMD_BEGIN = 2, CMD_SET_CRC = 3, CMD_BLOCK_BEGIN = 4, CMD_BLOCK_END = 5, CMD_END = 6, CMD_REBOOT = 7 };
enum { STATUS_OK = 0, STATUS_COMMAND = 1, STATUS_RANGE = 2, STATUS_SEQUENCE = 3, STATUS_CRC = 4, STATUS_FLASH = 5 };

static uint8_t block[BLOCK_CAPACITY];
static uint32_t image_size;
static uint32_t image_crc;
static uint32_t received;
static uint32_t block_offset;
static uint16_t block_length;
static uint8_t block_token;
static uint32_t block_bitmap[4];
static uint8_t session;
static bool receiving;
static bool begun, crc_set, committed;
typedef struct
{
  uint32_t id;
  uint8_t data[8];
} can_frame_t;
static can_frame_t rx_fifo[RX_FIFO_CAPACITY];
static uint8_t rx_head;
static uint8_t rx_tail;
static uint8_t rx_count;
static bool rx_overflow;

static FDCAN_HandleTypeDef can;
#define CHECK(x)                           \
  do {                                     \
    if ((x) != HAL_OK) NVIC_SystemReset(); \
  } while (0)
void SysTick_Handler(void) { HAL_IncTick(); }
int main(void)
{
  __HAL_RCC_GPIOA_CLK_ENABLE();
  // USER_1 requests 1-wire at power-on, before the application CRC scan.
  __HAL_RCC_GPIOB_CLK_ENABLE();
  GPIO_InitTypeDef button = {.Pin = GPIO_PIN_3, .Mode = GPIO_MODE_INPUT, .Pull = GPIO_PULLUP};
  HAL_GPIO_Init(GPIOB, &button);
  for (volatile int k = 0; k < 100; k++) __NOP();
  bool service = !(GPIOB->IDR & GPIO_PIN_3);
  GPIO_InitTypeDef g = {.Pin = GPIO_PIN_9 | GPIO_PIN_4 | GPIO_PIN_6, .Mode = GPIO_MODE_OUTPUT_PP, .Pull = GPIO_PULLDOWN};
  GPIOA->BRR = g.Pin;
  if (service) GPIOA->BSRR = GPIO_PIN_9;
  HAL_GPIO_Init(GPIOA, &g);
  bool requested = ATLAS_REQUEST == ATLAS_REQUEST_MAGIC && (RCC->CSR & RCC_CSR_SFTRSTF);
  ATLAS_REQUEST = 0;
  __HAL_RCC_CLEAR_RESET_FLAGS();
  if (!requested && boot_app_is_valid()) boot_jump_to_app();
  GPIOA->BRR = GPIO_PIN_9;
  HAL_Init();
  __HAL_RCC_FDCAN_CONFIG(RCC_FDCANCLKSOURCE_PCLK1);
  g = (GPIO_InitTypeDef){.Pin = GPIO_PIN_11 | GPIO_PIN_12, .Mode = GPIO_MODE_AF_PP, .Speed = GPIO_SPEED_FREQ_HIGH, .Alternate = GPIO_AF9_FDCAN1};
  HAL_GPIO_Init(GPIOA, &g);
  boot_can_update_run();
}
static void can_init(void)
{
  __HAL_RCC_FDCAN_CLK_ENABLE();
  can.Instance = FDCAN1;
  can.Init = (FDCAN_InitTypeDef){
    .ClockDivider = FDCAN_CLOCK_DIV1,
    .FrameFormat = FDCAN_FRAME_CLASSIC,
#if defined(ATLAS_BENCH) || defined(ATLAS_MOTOR)
    .Mode = FDCAN_MODE_INTERNAL_LOOPBACK,
#else
    .Mode = FDCAN_MODE_NORMAL,
#endif
    .AutoRetransmission = DISABLE,
    .NominalPrescaler = 1,
    .NominalSyncJumpWidth = 1,
    .NominalTimeSeg1 = 13,
    .NominalTimeSeg2 = 2,
    .DataPrescaler = 1,
    .DataSyncJumpWidth = 1,
    .DataTimeSeg1 = 13,
    .DataTimeSeg2 = 2,
    .StdFiltersNbr = 2,
    .TxFifoQueueMode = FDCAN_TX_FIFO_OPERATION};
  CHECK(HAL_FDCAN_Init(&can));
  FDCAN_FilterTypeDef f = {.IdType = FDCAN_STANDARD_ID, .FilterType = FDCAN_FILTER_MASK, .FilterConfig = FDCAN_FILTER_TO_RXFIFO0, .FilterID1 = CAN_COMMAND_ID, .FilterID2 = 0x7fe};
  CHECK(HAL_FDCAN_ConfigFilter(&can, &f));
  f.FilterIndex = 1;
  f.FilterID1 = CAN_DATA_ID_BASE;
  f.FilterID2 = 0x780;
  CHECK(HAL_FDCAN_ConfigFilter(&can, &f));
  CHECK(HAL_FDCAN_ConfigGlobalFilter(&can, FDCAN_REJECT, FDCAN_REJECT, FDCAN_REJECT_REMOTE, FDCAN_REJECT_REMOTE));
  CHECK(HAL_FDCAN_Start(&can));
}

bool can_send(uint32_t id, const void * data, unsigned len)
{
  uint8_t bytes[8] = {0};
  if (len > 8 || !HAL_FDCAN_GetTxFifoFreeLevel(&can)) return false;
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

static bool can_read_hardware(uint32_t * id, uint8_t data[8])
{
  FDCAN_RxHeaderTypeDef h;
  uint8_t buf[64];
  if (
    HAL_FDCAN_GetRxMessage(&can, FDCAN_RX_FIFO0, &h, buf) != HAL_OK || h.DataLength != FDCAN_DLC_BYTES_8 || h.FDFormat != FDCAN_CLASSIC_CAN || h.RxFrameType != FDCAN_DATA_FRAME ||
    h.IdType != FDCAN_STANDARD_ID)
    return false;
  *id = h.Identifier;
  memcpy(data, buf, 8);
  return true;
}

static void can_drain_hardware(void)
{
  if (FDCAN1->PSR & FDCAN_PSR_BO) CLEAR_BIT(FDCAN1->CCCR, FDCAN_CCCR_INIT);
  if (FDCAN1->IR & FDCAN_IR_RF0L) {
    FDCAN1->IR = FDCAN_IR_RF0L;
    rx_overflow = true;
  }
  while (HAL_FDCAN_GetRxFifoFillLevel(&can, FDCAN_RX_FIFO0)) {
    if (rx_count >= RX_FIFO_CAPACITY) {
      uint32_t discarded_id;
      uint8_t discarded[8];
      (void)can_read_hardware(&discarded_id, discarded);
      rx_overflow = true;
      continue;
    }
    can_frame_t * frame = &rx_fifo[rx_tail];
    if (!can_read_hardware(&frame->id, frame->data)) continue;
    rx_tail = (uint8_t)((rx_tail + 1U) % RX_FIFO_CAPACITY);
    rx_count++;
  }
}

static bool can_fifo_pop(uint32_t * id, uint8_t data[8])
{
  if (rx_count == 0U) return false;
  const can_frame_t * frame = &rx_fifo[rx_head];
  *id = frame->id;
  for (uint32_t i = 0; i < 8U; i++) data[i] = frame->data[i];
  rx_head = (uint8_t)((rx_head + 1U) % RX_FIFO_CAPACITY);
  rx_count--;
  return true;
}

static void can_send_version(void)
{
  uint32_t build_id = 0U, image_crc = 0U;
  const uint32_t * descriptor = (const uint32_t *)(BOOT_APP_BASE + UINT32_C(0x400));
  if (boot_app_is_valid() && descriptor[0] == UINT32_C(0x52565746)) {
    build_id = descriptor[1];
    image_crc = *(const uint32_t *)(BOOT_METADATA_BASE + 28U);
  }
  const uint8_t data[8] = {(uint8_t)build_id,  (uint8_t)(build_id >> 8U),  (uint8_t)(build_id >> 16U),  (uint8_t)(build_id >> 24U),
                           (uint8_t)image_crc, (uint8_t)(image_crc >> 8U), (uint8_t)(image_crc >> 16U), (uint8_t)(image_crc >> 24U)};
  can_send(0x664U, data, 8);
}
static void respond(uint8_t command, uint8_t status, uint32_t value)
{
  const uint8_t reply[8] = {(uint8_t)(command | 0x80U), status, NODE_ID, block_token, (uint8_t)value, (uint8_t)(value >> 8U), (uint8_t)(value >> 16U), (uint8_t)(value >> 24U)};
  can_send(CAN_RESPONSE_ID, reply, 8);
}

_Static_assert(FLASH_PAGE_SIZE == 2048, "page");
static bool flash_erase_page(uint32_t a)
{
  if (a < BOOT_APP_BASE || a > BOOT_METADATA_BASE || a % FLASH_PAGE_SIZE) return false;
  FLASH_EraseInitTypeDef e = {.TypeErase = FLASH_TYPEERASE_PAGES, .Banks = FLASH_BANK_1, .Page = (a - FLASH_BASE) / FLASH_PAGE_SIZE, .NbPages = 1};
  uint32_t err;
  bool ok = HAL_FLASH_Unlock() == HAL_OK && HAL_FLASHEx_Erase(&e, &err) == HAL_OK;
  HAL_FLASH_Lock();
  return ok;
}

static bool flash_program(uint32_t a, const uint8_t * p, uint32_t n)
{
  if (a < BOOT_APP_BASE || a > BOOT_METADATA_BASE || a % 8 || n > (a == BOOT_METADATA_BASE ? BOOT_METADATA_SIZE : BOOT_METADATA_BASE - a)) return false;
  if (HAL_FLASH_Unlock() != HAL_OK) return false;
  bool ok = true;
  for (uint32_t i = 0; i < n; i += 8) {
    uint64_t v = UINT64_MAX;
    memcpy(&v, p + i, n - i < 8 ? n - i : 8);
    if (HAL_FLASH_Program(FLASH_TYPEPROGRAM_DOUBLEWORD, a + i, v) != HAL_OK || *(volatile uint64_t *)(a + i) != v) {
      ok = false;
      break;
    }
  }
  HAL_FLASH_Lock();
  return ok;
}

static uint32_t load_u32(const uint8_t * p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8U) | ((uint32_t)p[2] << 16U) | ((uint32_t)p[3] << 24U); }

static bool block_is_complete(void)
{
  const uint32_t frame_count = ((uint32_t)block_length + 6U) / 7U;
  for (uint32_t sequence = 0U; sequence < frame_count; sequence++) {
    if ((block_bitmap[sequence / 32U] & (UINT32_C(1) << (sequence % 32U))) == 0U) return false;
  }
  return true;
}

static bool write_metadata(void)
{
  boot_image_metadata_t metadata = {BOOT_IMAGE_METADATA_MAGIC, BOOT_IMAGE_METADATA_FORMAT, sizeof(metadata), 1U, BOOT_IMAGE_STATE_CONFIRMED, BOOT_APP_SLOT, BOOT_APP_BASE, image_size, image_crc, 0U};
  metadata.record_crc32c = boot_crc32c(&metadata, offsetof(boot_image_metadata_t, record_crc32c));
  return flash_erase_page(BOOT_METADATA_BASE) && flash_program(BOOT_METADATA_BASE, (const uint8_t *)&metadata, sizeof(metadata));
}

static void handle_command(const uint8_t data[8])
{
  const uint8_t command = data[0];
  const uint8_t target = data[1];
  if (target != NODE_ID) return;
  if (command == CMD_HELLO) {
    block_token = data[2];
    respond(command, STATUS_OK, received);
    return;
  }
  if (command == CMD_BEGIN) {
    const uint32_t requested_size = load_u32(&data[4]);
    const uint8_t requested_session = data[2];
    block_token = requested_session;
    if (begun && !crc_set && requested_session == session && requested_size == image_size) {
      respond(command, STATUS_OK, received);
      return;
    }
    if (requested_size < 0x410 || requested_size > BOOT_APP_SIZE) {
      respond(command, STATUS_RANGE, 0);
      return;
    }
    begun = committed = crc_set = false;
    session = requested_session;
    image_size = requested_size;
    received = 0U;
    receiving = false;

    if (!flash_erase_page(BOOT_METADATA_BASE)) {
      respond(command, STATUS_FLASH, 0U);
      return;
    }
    for (uint32_t address = BOOT_APP_BASE; address < BOOT_APP_BASE + BOOT_APP_SIZE; address += UINT32_C(0x800)) {
      if (!flash_erase_page(address)) {
        respond(command, STATUS_FLASH, address);
        return;
      }
    }
    begun = true;
    respond(command, STATUS_OK, 0U);
    return;
  }
  if (command == CMD_REBOOT) {
    block_token = data[2];
    respond(command, STATUS_OK, received);
    HAL_Delay(5);
    NVIC_SystemReset();
  }
  if (command == CMD_END && committed) {
    block_token = data[2];
    respond(command, STATUS_OK, received);
    return;
  }
  if (!begun) {
    block_token = data[2];
    respond(command, STATUS_SEQUENCE, received);
    return;
  }
  if ((command == CMD_SET_CRC || command == CMD_END) && data[2] != session) return;
  if (command == CMD_SET_CRC) {
    block_token = data[2];
    crc_set = true;
    image_crc = load_u32(&data[4]);
    respond(command, STATUS_OK, image_crc);
    return;
  }
  if (command == CMD_BLOCK_BEGIN) {
    block_offset = load_u32(&data[4]);
    block_token = data[2];
    const uint32_t remaining = block_offset < image_size ? image_size - block_offset : 0U;
    block_length = (uint16_t)(remaining < BLOCK_CAPACITY ? remaining : BLOCK_CAPACITY);
    for (uint32_t i = 0U; i < 4U; i++) block_bitmap[i] = 0U;
    rx_overflow = false;
    receiving = crc_set && block_offset == received && block_offset < image_size;
    respond(command, receiving ? STATUS_OK : STATUS_RANGE, received);
    return;
  }
  if (command == CMD_BLOCK_END) {
    if (block_token != data[2]) return;
    if (!receiving || rx_overflow || !block_is_complete()) {
      receiving = false;
      respond(command, STATUS_SEQUENCE, received);
      return;
    }
    if (boot_crc32c(block, block_length) != load_u32(&data[4])) {
      receiving = false;
      respond(command, STATUS_CRC, received);
      return;
    }
    // Validate the target marker before accepting the descriptor block.
    if (block_offset == 896 && (load_u32(block + 128) != 0x52565746 || load_u32(block + 136) != ATLAS_MARKER || load_u32(block + 140) != BOOT_APP_BASE)) {
      receiving = false;
      respond(command, STATUS_RANGE, received);
      return;
    }
    if (!flash_program(BOOT_APP_BASE + block_offset, block, block_length)) {
      begun = receiving = false;
      respond(command, STATUS_FLASH, received);
      return;
    }
    received += block_length;
    receiving = false;
    respond(command, STATUS_OK, received);
    return;
  }
  if (command == CMD_END) {
    block_token = data[2];
    if (received != image_size || boot_crc32c((const void *)BOOT_APP_BASE, image_size) != image_crc) {
      respond(command, STATUS_CRC, received);
      return;
    }
    if (!write_metadata() || !boot_app_is_valid()) {
      respond(command, STATUS_FLASH, received);
      return;
    }
    committed = true;
    begun = false;
    respond(command, STATUS_OK, received);
    return;
  }
  respond(command, STATUS_COMMAND, received);
}

void boot_can_update_run(void)
{
  can_init();
  uint32_t entered = HAL_GetTick();
  for (;;) {
    if (begun) entered = HAL_GetTick();
    if (!begun && HAL_GetTick() - entered > 15000) {
      entered = HAL_GetTick();
      if (boot_app_is_valid()) NVIC_SystemReset();
    }
    uint32_t id;
    uint8_t data[8];
    can_drain_hardware();
    if (can_fifo_pop(&id, data)) {
      if (id == CAN_VERSION_ID && data[0] == NODE_ID) {
        if (!memcmp(data + 1, ATLAS_ID_QUERY, 4))
          can_send(0x664, "ASB1BOOT", 8);
        else
          can_send_version();
      } else if (id == CAN_COMMAND_ID) {
        if (rx_overflow) {
          block_token = data[2];
          rx_overflow = false;
          receiving = false;
          respond(data[0], STATUS_SEQUENCE, received);
        } else
          handle_command(data);
      } else if (id >= CAN_DATA_ID_BASE && id <= CAN_DATA_ID_LAST && receiving && data[0] == block_token) {
        const uint32_t sequence = id - CAN_DATA_ID_BASE;
        const uint32_t position = sequence * 7U;
        if (position < block_length && (block_bitmap[sequence / 32U] & (UINT32_C(1) << (sequence % 32U))) == 0U) {
          for (uint32_t i = 1U; i < 8U && position + i - 1U < block_length; i++) block[position + i - 1U] = data[i];
          block_bitmap[sequence / 32U] |= UINT32_C(1) << (sequence % 32U);
        }
      }
    }
  }
}
