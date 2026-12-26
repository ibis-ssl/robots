/* Single-ESC 4way interface: ST-Link VCP USART2 -> PA9 USART1. */
#ifdef ATLAS_RESIDENT
#include <string.h>

#include "board.h"

static void enable_link(void)
{
  TIM6->CR1 = 0;
  HAL_NVIC_DisableIRQ(TIM6_DAC_IRQn);
  HAL_NVIC_DisableIRQ(USART1_IRQn);
  TIM1->BDTR = 0;
  TIM1->CR1 = 0;
  emit(-1);
  USART1->CR1 = 0;
  USART1->CR2 = 0;
  USART1->CR3 = USART_CR3_HDSEL;
  USART1->BRR = 8333;  // 160 MHz / 19200
  USART1->RQR = USART_RQR_RXFRQ;
  USART1->ICR = 0xffffffffU;
  GPIOA->BSRR = GPIO_PIN_9;
  GPIO_InitTypeDef g = {.Pin = GPIO_PIN_9, .Mode = GPIO_MODE_AF_OD, .Pull = GPIO_PULLUP, .Speed = GPIO_SPEED_FREQ_HIGH, .Alternate = GPIO_AF7_USART1};
  HAL_GPIO_Init(GPIOA, &g);
  USART1->CR1 = USART_CR1_UE | USART_CR1_TE | USART_CR1_RE;
  USART2->CR1 = 0;
  USART2->BRR = 4167;  // ST-Link VCP, BLHeliSuite32 38400 8N1
  USART2->RQR = USART_RQR_RXFRQ;
  USART2->ICR = USART_ICR_ORECF | USART_ICR_FECF | USART_ICR_NECF;
  USART2->CR1 = USART_CR1_UE | USART_CR1_TE | USART_CR1_RE;
  lights(0, 0, 80);
}
static void idle_high(void)
{
  GPIOA->BSRR = GPIO_PIN_9;
  GPIOA->OTYPER &= ~GPIO_PIN_9;
  MODIFY_REG(GPIOA->MODER, GPIO_MODER_MODE9, GPIO_MODER_MODE9_0);
}
// Sample SW6 before enabling PWM. ESC and board share the battery.
bool esc_start_requested(void)
{
  __HAL_RCC_GPIOB_CLK_ENABLE();
  GPIO_InitTypeDef key = {.Pin = GPIO_PIN_3, .Mode = GPIO_MODE_INPUT, .Pull = GPIO_PULLUP};
  HAL_GPIO_Init(GPIOB, &key);
  for (volatile int k = 0; k < 100; k++) __NOP();
  // A single SWD bench reset may also request service via reserved SRAM.
  volatile uint32_t * once = (volatile uint32_t *)0x20000004u;
  bool request = *once == 0x34575341U;
  *once = 0;
  if (!request && (GPIOB->IDR & GPIO_PIN_3) && !(GPIOA->ODR & GPIO_PIN_9)) return false;
  __HAL_RCC_GPIOA_CLK_ENABLE();
  idle_high();
  return true;
}
// The only writable transaction is a previously read BLHeli_32 setup page.
static uint8_t request[263], response[264], info[4];
static bool connected, setup_read;
static uint32_t trace_idx;
static volatile uint32_t trace[32];
static volatile uint8_t preamble[64];
static unsigned preamble_len;

static uint16_t crc(const uint8_t * p, unsigned n, bool wire)
{
  uint16_t c = 0;
  while (n--) {
    c ^= wire ? *p : (uint16_t)*p << 8;
    p++;
    for (unsigned bit = 0; bit < 8; bit++) {
      if (wire)
        c = (c >> 1) ^ ((c & 1) ? 0xa001 : 0);
      else
        c = (c << 1) ^ ((c & 0x8000) ? 0x1021 : 0);
    }
  }
  return c;
}

static int get(USART_TypeDef * u, unsigned ms)
{
  uint32_t t = HAL_GetTick();
  while (!(u->ISR & USART_ISR_RXNE_RXFNE)) {
    if (HAL_GetTick() - t >= ms) return -1;
  }
  if (u->ISR & (USART_ISR_ORE | USART_ISR_FE | USART_ISR_NE)) {
    u->ICR = USART_ICR_ORECF | USART_ICR_FECF | USART_ICR_NECF;
    u->RQR = USART_RQR_RXFRQ;
    return -1;
  }
  return (uint8_t)u->RDR;
}
static bool receive(USART_TypeDef * u, uint8_t * p, unsigned n, unsigned ms)
{
  while (n--) {
    int value = get(u, ms);
    if (value < 0) return false;
    *p++ = value;
  }
  return true;
}
static void send(USART_TypeDef * u, const uint8_t * p, unsigned n)
{
  while (n--) {
    while (!(u->ISR & USART_ISR_TXE_TXFNF)) {
    }
    u->TDR = *p++;
  }
}
static void wire_send(const uint8_t * p, unsigned n, bool checksum)
{
  uint16_t c = crc(p, n, true);
  idle_high();
  USART1->CR1 = 0;
  USART1->CR3 = 0;
  USART1->RQR = USART_RQR_RXFRQ;
  USART1->ICR = USART_ICR_ORECF | USART_ICR_FECF | USART_ICR_NECF;
  USART1->CR1 = USART_CR1_UE | USART_CR1_TE;
  for (volatile unsigned i = 0; i < 2000; i++) __NOP();
  MODIFY_REG(GPIOA->MODER, GPIO_MODER_MODE9, GPIO_MODER_MODE9_1);
  send(USART1, p, n);
  if (checksum) send(USART1, (const uint8_t *)&c, 2);
  while (!(USART1->ISR & USART_ISR_TC)) {
  }
  GPIOA->OTYPER |= GPIO_PIN_9;
  USART1->CR1 = 0;
  USART1->CR3 = USART_CR3_HDSEL;
  USART1->CR1 = USART_CR1_UE | USART_CR1_RE;
}
static bool identify(void)
{
  static const uint8_t hello[] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 13, 'B', 'L', 'H', 'e', 'l', 'i', 0xf4, 0x7d};
  uint8_t id[9];
  connected = setup_read = false;
  for (int i = 0; i < 3; i++) {
    wire_send(hello, sizeof hello, false);
    if (receive(USART1, id, 9, 12) && !memcmp(id, "471", 3) && id[5] == 6 && id[4] && id[4] < 0x90 && id[8] == 0x30) {
      info[0] = id[5];
      info[1] = id[4];
      info[2] = id[3];
      info[3] = 4;
      connected = true;
      return true;
    }
  }
  return false;
}
static int wire_command(uint8_t op, uint8_t arg)
{
  uint8_t data[] = {op, arg};
  wire_send(data, 2, true);
  return get(USART1, op == 1 ? 500 : 30);
}
static uint8_t handle(uint8_t op, unsigned addr, uint8_t * p, unsigned n, uint8_t * out, unsigned * len)
{
  const uint8_t value = *p;
  switch (op) {
    case 0x30:
      if (connected && wire_command(0xfd, 0) != 0xc1) {
        connected = false;
        return 15;
      }
      return 0;
    case 0x31:
      *out = 108;
      return 0;
    case 0x32:
      memcpy(out, "4wARm328P16", 11);
      *len = 11;
      return 0;
    case 0x33:
      out[0] = 200;
      out[1] = 7;
      *len = 2;
      return 0;
    case 0x34:
      connected = false;
      return 0;
    case 0x35:
      if (value) return 8;
      if (connected) wire_send((uint8_t[]){0, 0}, 2, true);
      connected = false;
      return 0;
    case 0x37:
      if (value) return 8;
      *len = 4;
      if (!identify()) return 15;
      memcpy(out, info, 4);
      return 0;
    case 0x3f:
      return value == 4 ? 0 : 9;
    case 0x3a:
    case 0x3b:
    case 0x40:
      break;
    default:
      return 2;
  }
  if (!connected) return 15;
  if (op != 0x3a && !(setup_read && addr == 0x7c00 && n == 256 && info[1] == 0x37)) return 9;
  if (addr != 0xffff) {
    uint8_t set[] = {255, 0, addr >> 8, addr};
    wire_send(set, 4, true);
    if (get(USART1, 30) != 0x30) return 15;
  }
  if (op == 0x3a) {
    unsigned count = value ? value : 256;
    uint8_t read[] = {3, value};
    wire_send(read, 2, true);
    if (!receive(USART1, out, count + 3, 30) || out[count + 2] != 0x30 || crc(out, count + 2, true)) return 15;
    if (addr == 0x7c00 && count == 256) setup_read = true;
    *len = count;
    return 0;
  }
  uint8_t setbuf[] = {254, 0, 1, 0};
  wire_send(setbuf, 4, true);
  if (get(USART1, 2) >= 0) return 15;
  wire_send(p, n, true);
  if (get(USART1, 100) != 0x30) return 15;
  return wire_command(op == 0x40 ? 4 : 1, 1) == 0x30 ? 0 : 15;
}
static void fourway(void)
{
  uint8_t *p = request, *r = response;
  p[0] = '/';
  if (!receive(USART2, p + 1, 4, 40)) return;
  unsigned n = p[4] ? p[4] : 256;
  if (!receive(USART2, p + 5, n + 2, 40)) return;
  unsigned addr = (p[2] << 8) | p[3], len = 1;
  memset(r, 0, sizeof response);
  r[0] = '.';
  memcpy(r + 1, p + 1, 3);
  uint8_t status = crc(p, n + 7, false) ? 3 : handle(p[1], addr, p + 5, n, r + 5, &len);
  if (status) {
    setup_read = false;
    memset(r + 5, 0, len);
  }
  trace[trace_idx++ % 32] = ((uint32_t)p[1] << 24) | (addr << 8) | status;
  r[4] = len;
  r[len + 5] = status;
  uint16_t c = crc(r, len + 6, false);
  r[len + 6] = c >> 8;
  r[len + 7] = c;
  send(USART2, r, len + 8);
}
// MSP v1 discovery only. Do not expose motor, reset or flash commands via MSP.
static void discovery(void)
{
  uint8_t *p = request, *r = response;
  if (!receive(USART2, p, 4, 20) || p[0] != 'M' || p[1] != '<' || !receive(USART2, p + 4, p[2] + 1, 20)) return;
  uint8_t check = 0;
  for (unsigned i = 2; i < 5u + p[2]; i++) check ^= p[i];
  if (check) return;
  memset(r, 0, sizeof response);
  memcpy(r, "$M>", 3);
  r[4] = p[3];
  switch (p[3]) {
    case 1:
      r[3] = 3;
      r[6] = 1;
      r[7] = 40;
      break;
    case 2:
      r[3] = 4;
      memcpy(r + 5, "BTFL", 4);
      break;
    case 3:
      r[3] = 3;
      r[5] = 3;
      r[6] = 5;
      r[7] = 7;
      break;
    case 4:
      r[3] = 8;
      memcpy(r + 5, "ASB1", 4);
      break;
    case 5:
      r[3] = 26;
      memcpy(r + 5, "Dec 25 202600:00:00Atlas01", 26);
      break;
    case 10:
      r[3] = 9;
      memcpy(r + 5, "Atlas Sub", 9);
      break;
    case 36:
      r[3] = 4;
      break;
    case 101:
      r[3] = 11;
      break;
    case 104:
      r[3] = 16;
      r[5] = 0xdc;
      r[6] = 5;
      break;
    case 160:
      r[3] = 12;
      break;
    case 245:
      r[3] = 1;
      r[5] = 1;
      break;
    default:
      r[2] = '!';
  }
  for (unsigned i = 3; i < 5u + r[3]; i++) check ^= r[i];
  r[5 + r[3]] = check;
  trace[trace_idx++ % 32] = 0x4d000000u | ((unsigned)p[3] << 8) | r[2];
  send(USART2, r, 6 + r[3]);
}
void esc_start(void)
{
  enable_link();
  for (;;) {
    int ch = get(USART2, 100);
    if (ch >= 0 && preamble_len < sizeof preamble) preamble[preamble_len++] = ch;
    if (ch == '/') fourway();
    if (ch == '$') discovery();
  }
}
#endif
