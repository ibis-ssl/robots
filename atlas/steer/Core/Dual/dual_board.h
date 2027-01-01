/* STM32G474 V4 fixed pin map, safe GPIO, acquisition and output boundary. */
#ifndef DUAL_BOARD_H
#define DUAL_BOARD_H
#include "dual_control.h"
#include "stm32g4xx_hal.h"
extern FDCAN_HandleTypeDef dual_can;
typedef struct {
  uint32_t last_fail_ms,last_fail_sr,last_fail_cr1,last_fail_cycles,last_fail_stage;
  uint32_t consecutive_failures,max_failures;
  uint32_t last_start_sr,last_adc_cycles,first_fail_ms,first_fail_sr,first_fail_cycles,first_adc_cycles,first_start_sr;
} dual_spi_diagnostic_t;
extern dual_spi_diagnostic_t dual_spi_diagnostic[2];
extern volatile uint32_t dual_isr_cycles, dual_isr_max_cycles, dual_isr_overruns;
extern volatile uint32_t dual_led_status;
extern float dual_battery;
extern int16_t dual_observed_duty[2];
extern volatile uint32_t dual_adc_frames, dual_adc_errors, dual_adc_discarded, dual_adc_skipped;
extern volatile uint32_t dual_adc_period_us, dual_adc_min_period_us, dual_adc_max_period_us;
extern volatile uint32_t dual_adc_max_cycles;
extern volatile uint32_t dual_adc_cycle_total;
void dualBoardSafe(void);
void dualBoardClock(void);
const char *dualBoardBootId(void);
void dualBoardInit(void);
void dualBoardAcquire(dual_input_t in[2], const dual_settings_t * s, uint32_t now);
void dualBoardInitMotorDirection(uint32_t uid0, uint32_t uid1, uint32_t uid2);
void dualBoardOutput(const dual_control_t * c);
void dualBoardSlow(uint32_t now, dual_input_t in[2]);
bool dualBoardLed(uint8_t mask);
void dualBoardTimer(bool enable);
void dualBoardCan(bool active, uint16_t offset);
bool dualBoardCanSend(uint16_t id, const void * data, uint8_t length);
bool dualBoardResetAckDone(uint16_t id, const uint8_t data[8], uint32_t now_us, bool start);
bool dualBoardTemperatureDone(uint16_t id, const uint8_t data[6], uint32_t now_us, bool start);
uint32_t dualBoardMicros(void);
#endif
