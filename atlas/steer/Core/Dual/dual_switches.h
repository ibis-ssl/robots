/* V4のLow有効入力をシルク0～3（回路図SW5～SW8）の順にbit 0～3へ割り当てる。 */
#ifndef DUAL_SWITCHES_H
#define DUAL_SWITCHES_H
#include <stdint.h>
static inline uint8_t dualSwitchMask(uint32_t port_c, uint32_t port_a)
{
  return (uint8_t)(((~port_c >> 13) & 7U) | (((~port_a >> 10) & 1U) << 3));
}
#endif
