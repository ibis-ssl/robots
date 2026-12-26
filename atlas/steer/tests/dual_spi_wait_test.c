/* Reproduce an ADC IRQ between SPI status/deadline reads; test stuck flags and DWT wrap on the production wait. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#define DUAL_SPI_WAIT_TEST
static uint32_t cycles,status,step,irq_at,irq_duration,irq_status,reads;
static uint32_t readCycles(void)
{
  if(++reads==irq_at) { cycles+=irq_duration;status=irq_status; }
  uint32_t value=cycles;cycles+=step;return value;
}
#define DUAL_SPI_STATUS() (status)
#define DUAL_SPI_CYCLES() readCycles()
#include "dual_spi_wait.h"
static void setup(uint32_t initial_status)
{
  cycles=0;status=initial_status;step=100;irq_at=0;irq_duration=0;irq_status=0;reads=0;
}
int main(void)
{
  setup(1);assert(dualSpiWait(1,true));assert(reads==1);
  setup(0);assert(dualSpiWait(1,false));assert(reads==1);
  /* Old code rejected RXNE already set during the measured 2180-cycle ADC IRQ. */
  setup(0);irq_at=2;irq_duration=2180;irq_status=1;
  assert(dualSpiWait(1,true));assert(reads==2);
  /* The same race applies when waiting for BSY to clear. */
  setup(128);irq_at=2;irq_duration=2180;irq_status=0;
  assert(dualSpiWait(128,false));
  /* An IRQ before DR is written cannot consume the next phase's budget. */
  setup(2);assert(dualSpiWait(2,true));cycles+=4000;status=0;
  irq_at=reads+2;irq_duration=500;irq_status=1;
  assert(dualSpiWait(1,true));
  /* Real missing flags still time out, including when an IRQ did not complete SPI. */
  setup(0);assert(!dualSpiWait(1,true));assert(cycles<=2000);
  setup(0);irq_at=2;irq_duration=2180;irq_status=0;
  assert(!dualSpiWait(1,true));assert(reads==2);
  setup(128);assert(!dualSpiWait(128,false));
  /* Unsigned elapsed time remains valid across the DWT's ~25.6 second wrap. */
  setup(0);cycles=UINT32_MAX-500;assert(!dualSpiWait(1,true));assert(reads<25);
  setup(0);cycles=UINT32_MAX-500;irq_at=2;irq_duration=2180;irq_status=1;
  assert(dualSpiWait(1,true));
  puts("SPI waits: ADC IRQ completion race, per-phase deadlines, genuine timeouts and DWT wrap passed");
}
