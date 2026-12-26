/* RTT限定読出しを実コードで検証するための、最小HAL/アプリ境界。 */
#ifndef DUAL_SERVICE_TEST_HAL_H
#define DUAL_SERVICE_TEST_HAL_H
#include "dual_control.h"
extern dual_control_t dual_control;
extern dual_input_t dual_inputs[2];
extern float dual_battery;
extern volatile uint32_t dual_isr_max_cycles,dual_isr_overruns;
extern volatile uint32_t dual_adc_frames,dual_adc_errors,dual_adc_discarded,dual_adc_skipped;
extern volatile uint32_t dual_adc_period_us,dual_adc_min_period_us,dual_adc_max_period_us,dual_adc_max_cycles;
uint32_t HAL_GetTick(void);
static inline uint32_t HAL_GetUIDw0(void) { return 1; }
static inline uint32_t HAL_GetUIDw1(void) { return 2; }
static inline uint32_t HAL_GetUIDw2(void) { return 3; }
static inline uint32_t __get_PRIMASK(void) { return 0; }
static inline void __disable_irq(void) {}
static inline void __set_PRIMASK(uint32_t v) { (void)v; }
bool dualAppUpdatePending(void);
void dualAppRequestReset(void);
bool rttTransportTakeEmergencyStop(void);
bool rttTransportWrite(const uint8_t *data,uint32_t size);
bool rttTransportReadByte(uint8_t *value);
void dualServiceProcess(void);
void dualServiceTick(uint32_t now);
bool dualServiceSteeringSaveDue(uint32_t now);
void dualServiceSaveSteering(void);
uint8_t dualAppDebugRpc(uint8_t source,uint8_t token,unsigned op,unsigned axis,uint32_t value,uint32_t *reply);
#endif
