/* CAN制御のホストテスト用周辺機器スタブ。 */
#ifndef SIM_HAL_H
#define SIM_HAL_H
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#define MOTOR_PWM_DUTY_MAX 2100U
#define MOTOR_CURRENT_SAMPLE_INITIAL_PHASE_COUNTS 1050U
#define MOTOR_CURRENT_SAMPLE_EDGE_MARGIN_COUNTS 168U
#define ADC_INPUT_VALID_BATTERY (1U << 0)
#define ADC_INPUT_VALID_CURRENT (1U << 1)
#define ADC_INPUT_VALID_TEMPERATURE (1U << 2)
#define FDCAN_IT_RX_FIFO0_MESSAGE_LOST 1U
#define FDCAN_IT_BUS_OFF 2U
#define FDCAN_PSR_BO 1U
#define FDCAN_CCCR_INIT 1U
#define CLEAR_BIT(reg,bits) ((reg) &= ~(bits))
typedef struct { uint32_t PSR, TXBRP, CCCR; } sim_regs_t;
typedef struct { sim_regs_t *Instance; } FDCAN_HandleTypeDef;
typedef struct { uint32_t id; bool is_extended; uint8_t length; uint8_t data[8]; } can_message_t;
typedef struct { uint16_t battery_voltage_raw, motor_current_raw, motor_temperature_raw; } adc_inputs_t;
extern FDCAN_HandleTypeDef hfdcan1;
uint32_t HAL_GetTick(void);
uint32_t __get_PRIMASK(void);
void __disable_irq(void);
void __set_PRIMASK(uint32_t mask);
void __DMB(void);
void NVIC_SystemReset(void);
int HAL_FDCAN_AbortTxRequest(FDCAN_HandleTypeDef *h, uint32_t mask);
uint32_t canRxPending(void);
bool canReceive(can_message_t *m);
bool canSendStd(uint16_t id, const uint8_t *data, uint8_t length);
bool adcReadInputs(adc_inputs_t *p);
uint8_t adcPollFreshInputs(adc_inputs_t *p);
void motorPwmCoast(void);
void motorPwmSetDutyPermille(int32_t duty);
void motorPwmSetDutyNormalized(float duty);
int32_t motorPwmGetDuty(void);
uint32_t motorPwmGetCurrentSamplePhase(void);
void motorEnable(void);
void motorDisable(void);
void drv8231SetCurrentLimitVrefMv(uint16_t vref_mv);
uint16_t drv8231GetCurrentLimitVrefMv(void);
int32_t motorEncoderGetCount(void);
void motorEncoderReset(void);
bool ma732ReadRaw(uint16_t *p);
void motorCalibrationInit(void);
void motorCalibrationProcess(void);
bool uartReadByte(uint8_t *p);
bool rttTransportReadByte(uint8_t *p);
void setLedGreen(bool on);
void setLedRed(bool on);
#endif
