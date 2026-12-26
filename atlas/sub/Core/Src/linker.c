#ifdef ATLAS_LINKER
// Dedicated service image. No TIM1, CAN or motor commands.
// Channel 0 carries raw one-wire bytes (including line echo).
#include "board.h"
typedef struct {
  const char *name;
  volatile uint8_t *buf;
  uint32_t size;
  volatile uint32_t wr, rd;
  uint32_t flags;
} Ring;
static volatile uint8_t from_esc[1024], to_esc[1024];
struct {
  char id[16];
  uint32_t up, down;
  Ring rx, tx;
} atlas_rtt = {"SEGGER RTT", 1, 1,
  {"ESC", from_esc, sizeof from_esc, 0, 0, 0},
  {"ESC", to_esc, sizeof to_esc, 0, 0, 0}};
volatile uint32_t link_stats[8]; // PA9 idle, TX, RX, UART errors, overflow, source, PA10 weak down/up

static void publish(uint8_t b)
{
  Ring *r = &atlas_rtt.rx;
  unsigned next = (r->wr + 1) % r->size;
  if (next == r->rd) { link_stats[4]++; return; }
  r->buf[r->wr] = b;
  __DMB();
  r->wr = next;
}

void linker_main(void)
{
  // On reset HSI16 supplies both USARTs. Release the ESC wire immediately.
  __HAL_RCC_GPIOA_CLK_ENABLE();
  GPIOA->BSRR = GPIO_PIN_9;
  GPIO_InitTypeDef g = {.Pin=GPIO_PIN_9,.Mode=GPIO_MODE_AF_OD,.Pull=GPIO_PULLUP,
                       .Speed=GPIO_SPEED_FREQ_HIGH,.Alternate=GPIO_AF7_USART1};
  HAL_GPIO_Init(GPIOA,&g);
  __HAL_RCC_USART1_CLK_ENABLE();
  USART1->BRR = 833;
  USART1->CR3 = USART_CR3_HDSEL;
  USART1->CR1 = USART_CR1_UE | USART_CR1_RE | USART_CR1_TE;
  g.Pin=GPIO_PIN_2 | GPIO_PIN_3;
  g.Alternate=GPIO_AF7_USART2;
  g.Mode=GPIO_MODE_AF_PP;
  HAL_GPIO_Init(GPIOA,&g);
  __HAL_RCC_USART2_CLK_ENABLE();
  USART2->BRR = 833;
  USART2->CR1 = USART_CR1_UE | USART_CR1_RE | USART_CR1_TE;
  g.Pin=GPIO_PIN_10;
  g.Mode=GPIO_MODE_INPUT;
  for (int i=0;i<2;i++) {
    g.Pull=i ? GPIO_PULLUP : GPIO_PULLDOWN;
    HAL_GPIO_Init(GPIOA,&g);
    for (volatile int k=0;k<5000;k++) __NOP();
    link_stats[6+i]=(GPIOA->IDR>>10)&1;
  }
  link_stats[0]=(GPIOA->IDR>>9)&1;
  bool driving = false;
  Ring *d=&atlas_rtt.tx;
  // Only one transport may drive the bus, selected by the first host byte.
  for (;;) {
    uint32_t sr=USART1->ISR;
    if (sr & (USART_ISR_FE|USART_ISR_NE|USART_ISR_ORE)) {
      USART1->ICR=USART_ICR_FECF|USART_ICR_NECF|USART_ICR_ORECF;
      link_stats[3]++;
    }
    if (sr & USART_ISR_RXNE_RXFNE) {
      uint8_t b=USART1->RDR;
      link_stats[2]++;
      if (link_stats[5]==2) {
        if (USART2->ISR & USART_ISR_TXE_TXFNF) USART2->TDR=b;
        else link_stats[4]++;
      } else publish(b);
    }
    if (!(sr & USART_ISR_TXE_TXFNF)) continue;
    bool host = link_stats[5]!=1 && (USART2->ISR & USART_ISR_RXNE_RXFNE);
    bool rtt = link_stats[5]!=2 && d->rd!=d->wr;
    if (host || rtt) {
      if (!driving) {
        // The ESC pulls the line down in normal mode. Drive only the request,
        // then release at the end of the final stop bit for the reply.
        GPIOA->OTYPER &= ~GPIO_PIN_9;
        for (volatile int j=0;j<300;j++) __NOP();
        driving=true;
      }
    } else if (driving && (sr & USART_ISR_TC)) {
      GPIOA->OTYPER |= GPIO_PIN_9;
      driving=false;
    }
    if (rtt) {
      link_stats[5]=1;
      USART1->TDR=d->buf[d->rd];
      d->rd=(d->rd+1)%d->size;
      link_stats[1]++;
    } else if (host) {
      link_stats[5]=2;
      USART1->TDR=USART2->RDR;
      link_stats[1]++;
    }
  }
}
#endif
