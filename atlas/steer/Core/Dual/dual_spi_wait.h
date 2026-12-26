/* G474 SPI2 polling: bound each wait to 10 us and recheck completion after an IRQ crosses the deadline. */
#ifndef DUAL_SPI_WAIT_H
#define DUAL_SPI_WAIT_H
#include <stdbool.h>
#include <stdint.h>
#ifndef DUAL_SPI_WAIT_TEST
#define DUAL_SPI_STATUS() (SPI2->SR)
#define DUAL_SPI_CYCLES() (DWT->CYCCNT)
#endif
static inline bool dualSpiWait(uint32_t flag,bool set)
{
  /* Each phase starts its own deadline. In particular, an IRQ before DR is
     written must not consume the subsequent RXNE wait's hardware budget. */
  uint32_t start=DUAL_SPI_CYCLES();
  while (((DUAL_SPI_STATUS()&flag)!=0)!=set) {
    if((uint32_t)(DUAL_SPI_CYCLES()-start)>1680U) {
      /* RXNE/BSY can have changed while an ADC IRQ ran between the status read
         and this deadline check. Completed transfers must not be aborted. */
      return ((DUAL_SPI_STATUS()&flag)!=0)==set;
    }
  }
  return true;
}
#endif
