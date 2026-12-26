/* Atlas V1 hardware interface. */
#pragma once
#include "atlas.h"
#include "stm32g4xx_hal.h"
extern volatile bool rgb_ready;
void board_init(void);
void start_control(void);
void sample(uint16_t * ball, uint16_t * batt);
void emit(int channel);
void lights(uint8_t r, uint8_t g, uint8_t b);
#ifdef ATLAS_IR_DARK
bool dark_rgb(bool green);
void dark_capture(uint32_t now);
#endif
void debug_log(const char * s);
bool can_receive(Drive * drive, uint32_t now);
bool can_send(uint32_t id, const void * data, unsigned len);
void watchdog(void);
#ifdef ATLAS_RESIDENT
bool esc_start_requested(void);
void esc_start(void) __attribute__((noreturn));
extern volatile bool update_requested;
void enter_update(void);
#endif
void fault(void) __attribute__((noreturn));
extern volatile uint32_t can_commands;
extern unsigned esc_bias;
void send_reports(Reports *r);
void poll_reports(Reports *r);
