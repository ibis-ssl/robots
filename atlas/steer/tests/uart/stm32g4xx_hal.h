/* Register stubs for host checks of the UART queue. TX stays busy. */
#pragma once
typedef int FDCAN_HandleTypeDef;
static struct { uint32_t ISR,TDR,CYCCNT,SR,CR1; } regs;
#define USART3 (&regs)
#define SPI2 (&regs)
#define TIM6 (&regs)
#define DWT (&regs)
#define USART_ISR_TXE 1U
#define HAL_GetTick() 0U
#define HAL_GetUIDw0() 1U
#define HAL_GetUIDw1() 2U
#define HAL_GetUIDw2() 3U
#define __DMB() ((void)0)
#define __get_PRIMASK() 0U
#define __disable_irq() ((void)0)
#define __set_PRIMASK(x) ((void)(x))
