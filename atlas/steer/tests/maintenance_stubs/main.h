/* RTT保守テスト用HAL宣言。 */
#ifndef MAINTENANCE_TEST_MAIN_H
#define MAINTENANCE_TEST_MAIN_H
#include <stdint.h>
uint32_t HAL_GetTick(void);
uint32_t HAL_GetUIDw0(void);
uint32_t HAL_GetUIDw1(void);
uint32_t HAL_GetUIDw2(void);
uint32_t __get_PRIMASK(void);
void __disable_irq(void);
void __set_PRIMASK(uint32_t mask);
void __DMB(void);
#endif
