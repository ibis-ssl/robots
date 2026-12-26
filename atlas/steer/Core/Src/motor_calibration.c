/**
 * @file motor_calibration.c
 * @brief Runs the low-speed motor/MA732 calibration mode and emits synchronized CSV samples.
 */
#include "motor_calibration.h"

#include "adc.h"
#include "gpio.h"
#include "main.h"
#include "ma732_correction.h"
#include "rtt_transport.h"
#include "spi.h"
#include "tim.h"
#include "usart.h"

#include <stdbool.h>
#include <stdint.h>

#define MOTOR_CALIBRATION_DUTY_PERMILLE_DEFAULT (160)
#define MOTOR_CALIBRATION_DUTY_PERMILLE_MIN (30)
#define MOTOR_CALIBRATION_DUTY_PERMILLE_MAX (200)
#define MOTOR_CALIBRATION_SAMPLE_PERIOD_MS (5U)
#define MOTOR_CALIBRATION_SWITCH_DEBOUNCE_MS (20U)
#define MOTOR_CALIBRATION_ENCODER_LIMIT_COUNTS (337000L)
#define MOTOR_CALIBRATION_SWEEPS_PER_DIRECTION (10U)
#define MA732_BCT_REGISTER (2U)
#define MA732_TRIM_ENABLE_REGISTER (3U)
#define MA732_STATUS_REGISTER (27U)
#define MA732_TRIM_ENABLE_MASK (0x03U)
#define MA732_TRIM_X_ENABLE (0x01U)
#define MA732_TRIM_Y_ENABLE (0x02U)

static bool motor_calibration_running;
static bool motor_calibration_sw1_previous;
static int32_t motor_calibration_direction;
static uint32_t motor_calibration_last_sample_ms;
static uint32_t motor_calibration_last_switch_ms;
static uint32_t motor_calibration_sequence;
static bool motor_calibration_bct_input_active;
static bool motor_calibration_bct_digit_received;
static uint16_t motor_calibration_bct_input;
static bool motor_calibration_duty_input_active;
static bool motor_calibration_duty_digit_received;
static uint16_t motor_calibration_duty_input;
static int32_t motor_calibration_duty_permille;
static bool motor_calibration_auto_sweep;
static bool motor_calibration_auto_sweep_armed;
static int32_t motor_calibration_encoder_origin;
static uint32_t motor_calibration_positive_sweeps;
static uint32_t motor_calibration_negative_sweeps;
static bool motor_calibration_rtt_session;

static void motorCalibrationWriteRttEvent(rtt_calibration_packet_type_t type,
                                          int32_t encoder_count)
{
  const rtt_calibration_packet_t packet = {
    .magic = RTT_CALIBRATION_PACKET_MAGIC,
    .version = RTT_CALIBRATION_PACKET_VERSION,
    .type = (uint8_t)type,
    .direction = (int8_t)motor_calibration_direction,
    .sequence = motor_calibration_sequence,
    .time_ms = HAL_GetTick(),
    .encoder_count = encoder_count,
    .duty_permille = (int16_t)(motor_calibration_direction * motor_calibration_duty_permille),
    .spi_errors = ma732.transfer_error_count,
    .positive_sweeps = (uint16_t)motor_calibration_positive_sweeps,
    .negative_sweeps = (uint16_t)motor_calibration_negative_sweeps,
  };
  (void)rttTransportWriteCalibrationPacket(&packet);
}

static void motorCalibrationPrintMa732Config(void)
{
  const uint8_t bct = ma732ReadRegister(MA732_BCT_REGISTER);
  const uint8_t trim_enable = ma732ReadRegister(MA732_TRIM_ENABLE_REGISTER);
  const uint8_t status = ma732ReadRegister(MA732_STATUS_REGISTER);

  p("cal_ma732,bct=%u,etx=%u,ety=%u,mgh=%u,mgl=%u,reg3=0x%02x\r\n",
    bct,
    (trim_enable & MA732_TRIM_X_ENABLE) != 0U,
    (trim_enable & MA732_TRIM_Y_ENABLE) != 0U,
    (status >> 7U) & 1U,
    (status >> 6U) & 1U,
    trim_enable);
}

static void motorCalibrationSetBct(uint8_t bct)
{
  uint8_t readback;

  if (motor_calibration_running) {
    p("cal_error,stop_before_bct_write\r\n");
    return;
  }

  (void)ma732WriteRegister(MA732_BCT_REGISTER, bct);
  readback = ma732ReadRegister(MA732_BCT_REGISTER);
  p("cal_ma732_write,bct_requested=%u,bct_readback=%u\r\n", bct, readback);
}

static void motorCalibrationSetTrimAxis(uint8_t trim_bits)
{
  uint8_t register_value;
  uint8_t readback;

  if (motor_calibration_running) {
    p("cal_error,stop_before_axis_write\r\n");
    return;
  }

  register_value = ma732ReadRegister(MA732_TRIM_ENABLE_REGISTER);
  register_value = (uint8_t)((register_value & (uint8_t)~MA732_TRIM_ENABLE_MASK) |
                             trim_bits);
  (void)ma732WriteRegister(MA732_TRIM_ENABLE_REGISTER, register_value);
  readback = ma732ReadRegister(MA732_TRIM_ENABLE_REGISTER);
  p("cal_ma732_write,axis_requested=0x%02x,reg3_readback=0x%02x\r\n",
    trim_bits,
    readback);
}

static void motorCalibrationStop(void)
{
  motorPwmCoast();
  motor_calibration_running = false;
  motor_calibration_auto_sweep = false;
  setLedGreen(false);
  setLedRed(true);
  p("cal_status,stopped,dir=%+ld\r\n", motor_calibration_direction);
  motorCalibrationWriteRttEvent(RTT_CALIBRATION_PACKET_STOPPED, motorEncoderGetCount());
}

static void motorCalibrationRun(int32_t direction)
{
  motor_calibration_encoder_origin = motorEncoderGetCount();
  motor_calibration_auto_sweep = false;
  motor_calibration_direction = (direction < 0) ? -1 : 1;
  motorPwmSetDutyPermille(motor_calibration_direction * motor_calibration_duty_permille);
  motor_calibration_running = true;
  setLedRed(false);
  setLedGreen(true);
  p("cal_status,running,dir=%+ld,duty_pm=%ld\r\n",
    motor_calibration_direction,
    motor_calibration_direction * motor_calibration_duty_permille);
}

static void motorCalibrationStartAutoSweep(void)
{
  motor_calibration_encoder_origin = motorEncoderGetCount();
  motor_calibration_positive_sweeps = 0U;
  motor_calibration_negative_sweeps = 0U;
  motor_calibration_auto_sweep_armed = false;
  motor_calibration_auto_sweep = true;
  motor_calibration_direction = 1;
  motorPwmSetDutyPermille(motor_calibration_duty_permille);
  motor_calibration_running = true;
  setLedRed(false);
  setLedGreen(true);
  p("cal_sweep,start,origin=%ld,limit=%ld,target_each=%u\r\n",
    motor_calibration_encoder_origin,
    MOTOR_CALIBRATION_ENCODER_LIMIT_COUNTS,
    MOTOR_CALIBRATION_SWEEPS_PER_DIRECTION);
  motorCalibrationWriteRttEvent(RTT_CALIBRATION_PACKET_START,
                                motor_calibration_encoder_origin);
}

static void motorCalibrationUpdateMotionLimit(void)
{
  const int32_t relative_count = motorEncoderGetCount() - motor_calibration_encoder_origin;
  const bool reached_limit =
    ((motor_calibration_direction > 0) &&
     (relative_count <= -MOTOR_CALIBRATION_ENCODER_LIMIT_COUNTS)) ||
    ((motor_calibration_direction < 0) &&
     (relative_count >= MOTOR_CALIBRATION_ENCODER_LIMIT_COUNTS));

  if (!motor_calibration_running || !reached_limit) {
    return;
  }
  if (!motor_calibration_auto_sweep) {
    p("cal_limit,stopped,relative=%ld\r\n", relative_count);
    motorCalibrationStop();
    return;
  }

  if (motor_calibration_auto_sweep_armed) {
    if (motor_calibration_direction > 0) {
      motor_calibration_positive_sweeps++;
    } else {
      motor_calibration_negative_sweeps++;
    }
  } else {
    motor_calibration_auto_sweep_armed = true;
  }

  p("cal_sweep,reverse,relative=%ld,positive=%lu,negative=%lu\r\n",
    relative_count,
    motor_calibration_positive_sweeps,
    motor_calibration_negative_sweeps);
  motorCalibrationWriteRttEvent(RTT_CALIBRATION_PACKET_REVERSE,
                                motor_calibration_encoder_origin + relative_count);
  if ((motor_calibration_positive_sweeps >= MOTOR_CALIBRATION_SWEEPS_PER_DIRECTION) &&
      (motor_calibration_negative_sweeps >= MOTOR_CALIBRATION_SWEEPS_PER_DIRECTION)) {
    motorCalibrationStop();
    p("cal_sweep,complete,positive=%lu,negative=%lu\r\n",
      motor_calibration_positive_sweeps,
      motor_calibration_negative_sweeps);
    motorCalibrationWriteRttEvent(RTT_CALIBRATION_PACKET_COMPLETE,
                                  motor_calibration_encoder_origin + relative_count);
    return;
  }

  motor_calibration_direction = -motor_calibration_direction;
  motorPwmSetDutyPermille(motor_calibration_direction * motor_calibration_duty_permille);
}

static void motorCalibrationHandleCommand(uint8_t command)
{
  if (motor_calibration_duty_input_active) {
    if (command >= (uint8_t)'0' && command <= (uint8_t)'9') {
      const uint16_t next_value =
        (uint16_t)((motor_calibration_duty_input * 10U) + (uint16_t)(command - (uint8_t)'0'));
      motor_calibration_duty_digit_received = true;
      motor_calibration_duty_input =
        (next_value > MOTOR_CALIBRATION_DUTY_PERMILLE_MAX) ?
          (MOTOR_CALIBRATION_DUTY_PERMILLE_MAX + 1U) : next_value;
      return;
    }
    if (command == (uint8_t)'\r' || command == (uint8_t)'\n') {
      if (motor_calibration_duty_digit_received &&
          motor_calibration_duty_input >= MOTOR_CALIBRATION_DUTY_PERMILLE_MIN &&
          motor_calibration_duty_input <= MOTOR_CALIBRATION_DUTY_PERMILLE_MAX) {
        motor_calibration_duty_permille = (int32_t)motor_calibration_duty_input;
        p("cal_config,duty_pm=%ld\r\n", motor_calibration_duty_permille);
      } else {
        p("cal_error,duty_range_%d_to_%d\r\n",
          MOTOR_CALIBRATION_DUTY_PERMILLE_MIN,
          MOTOR_CALIBRATION_DUTY_PERMILLE_MAX);
      }
      motor_calibration_duty_input_active = false;
      return;
    }
    motor_calibration_duty_input_active = false;
    p("cal_error,duty_input_cancelled\r\n");
  }

  if (motor_calibration_bct_input_active) {
    if (command >= (uint8_t)'0' && command <= (uint8_t)'9') {
      const uint16_t next_value =
        (uint16_t)((motor_calibration_bct_input * 10U) + (uint16_t)(command - (uint8_t)'0'));
      motor_calibration_bct_digit_received = true;
      motor_calibration_bct_input = (next_value > 255U) ? 256U : next_value;
      return;
    }
    if (command == (uint8_t)'\r' || command == (uint8_t)'\n') {
      if (motor_calibration_bct_digit_received && motor_calibration_bct_input <= 255U) {
        motorCalibrationSetBct((uint8_t)motor_calibration_bct_input);
      } else {
        p("cal_error,bct_range_0_to_255\r\n");
      }
      motor_calibration_bct_input_active = false;
      return;
    }
    motor_calibration_bct_input_active = false;
    p("cal_error,bct_input_cancelled\r\n");
  }

  if (command == (uint8_t)'f') {
    motorCalibrationRun(1);
  } else if (command == (uint8_t)'r') {
    motorCalibrationRun(-1);
  } else if (command == (uint8_t)'s') {
    motorCalibrationStop();
  } else if (command == (uint8_t)'l') {
    if (!motor_calibration_running) {
      motorCalibrationStartAutoSweep();
    }
  } else if (command == (uint8_t)'d') {
    if (!motor_calibration_running) {
      motor_calibration_direction = -motor_calibration_direction;
      p("cal_status,direction,dir=%+ld\r\n", motor_calibration_direction);
    }
  } else if (command == (uint8_t)'p') {
    if (!motor_calibration_running) {
      motorCalibrationPrintMa732Config();
    }
  } else if (command == (uint8_t)'x') {
    motorCalibrationSetTrimAxis(MA732_TRIM_X_ENABLE);
  } else if (command == (uint8_t)'y') {
    motorCalibrationSetTrimAxis(MA732_TRIM_Y_ENABLE);
  } else if (command == (uint8_t)'n') {
    motorCalibrationSetTrimAxis(0U);
  } else if (command == (uint8_t)'b') {
    motor_calibration_bct_input_active = true;
    motor_calibration_bct_digit_received = false;
    motor_calibration_bct_input = 0U;
  } else if (command == (uint8_t)'v') {
    if (motor_calibration_running) {
      p("cal_error,stop_before_duty_change\r\n");
    } else {
      motor_calibration_duty_input_active = true;
      motor_calibration_duty_digit_received = false;
      motor_calibration_duty_input = 0U;
    }
  } else if (command == (uint8_t)'h' || command == (uint8_t)'?') {
    p("cal_help,l=limited_10x_sweep,vNNN=duty_pm,f/r=limited_run,s=stop,d=direction,p=config,x/y/n=trim_axis,bNNN=0_to_255\r\n");
  }
}

static void motorCalibrationHandleSwitches(uint32_t now_ms)
{
  const bool sw1_pushed = isPushedSW1();

  if ((uint32_t)(now_ms - motor_calibration_last_switch_ms) >=
      MOTOR_CALIBRATION_SWITCH_DEBOUNCE_MS) {
    if (sw1_pushed && !motor_calibration_sw1_previous) {
      motor_calibration_last_switch_ms = now_ms;
      if (motor_calibration_running) {
        motorCalibrationStop();
      } else {
        motorCalibrationRun(motor_calibration_direction);
      }
    }
  }

  motor_calibration_sw1_previous = sw1_pushed;
}

static void motorCalibrationPrintSample(uint32_t now_ms)
{
  adc_inputs_t adc_inputs = {0};
  uint16_t ma732_raw = 0U;
  int32_t encoder_before;
  int32_t encoder_after;
  int32_t encoder_mid;
  bool ma732_valid;

  encoder_before = motorEncoderGetCount();
  ma732_valid = ma732ReadRaw(&ma732_raw);
  encoder_after = motorEncoderGetCount();
  encoder_mid = encoder_before + ((encoder_after - encoder_before) / 2);
  (void)adcReadInputs(&adc_inputs);

  if (!motor_calibration_rtt_session) {
    p("cal_csv,%lu,%lu,%+ld,%+ld,%+ld,%+ld,%ld,%+ld,%u,%lu,%u\r\n",
      now_ms,
      motor_calibration_sequence,
      motor_calibration_direction,
      encoder_before,
      encoder_after,
      encoder_mid,
      ma732_valid ? (int32_t)ma732_raw : -1,
      motor_calibration_direction * motor_calibration_duty_permille,
      adc_inputs.motor_current_raw,
      ma732.transfer_error_count,
      ma732_valid ? ma732CorrectRaw(ma732_raw) : 0U);
  }
  if (ma732_valid) {
    const rtt_calibration_packet_t packet = {
      .magic = RTT_CALIBRATION_PACKET_MAGIC,
      .version = RTT_CALIBRATION_PACKET_VERSION,
      .type = RTT_CALIBRATION_PACKET_SAMPLE,
      .direction = (int8_t)motor_calibration_direction,
      .sequence = motor_calibration_sequence,
      .time_ms = now_ms,
      .encoder_count = encoder_mid,
      .ma732_raw = ma732_raw,
      .ma732_corrected_raw = ma732CorrectRaw(ma732_raw),
      .duty_permille = (int16_t)(motor_calibration_direction * motor_calibration_duty_permille),
      .current_raw = adc_inputs.motor_current_raw,
      .spi_errors = ma732.transfer_error_count,
      .positive_sweeps = (uint16_t)motor_calibration_positive_sweeps,
      .negative_sweeps = (uint16_t)motor_calibration_negative_sweeps,
    };
    (void)rttTransportWriteCalibrationPacket(&packet);
  }
  motor_calibration_sequence++;
}

void motorCalibrationInit(void)
{
  motor_calibration_running = false;
  motor_calibration_direction = 1;
  motor_calibration_last_sample_ms = HAL_GetTick();
  motor_calibration_last_switch_ms = HAL_GetTick();
  motor_calibration_sequence = 0U;
  motor_calibration_bct_input_active = false;
  motor_calibration_bct_digit_received = false;
  motor_calibration_bct_input = 0U;
  motor_calibration_duty_input_active = false;
  motor_calibration_duty_digit_received = false;
  motor_calibration_duty_input = 0U;
  motor_calibration_duty_permille = MOTOR_CALIBRATION_DUTY_PERMILLE_DEFAULT;
  motor_calibration_auto_sweep = false;
  motor_calibration_auto_sweep_armed = false;
  motor_calibration_encoder_origin = motorEncoderGetCount();
  motor_calibration_positive_sweeps = 0U;
  motor_calibration_negative_sweeps = 0U;
  motor_calibration_rtt_session = false;
  motor_calibration_sw1_previous = isPushedSW1();
  motorPwmCoast();
  setLedGreen(false);
  setLedRed(true);

  p("cal_mode,ready,stopped,duty_pm=%d,sample_ms=%u\r\n",
    motor_calibration_duty_permille,
    MOTOR_CALIBRATION_SAMPLE_PERIOD_MS);
  p("cal_lut,flash_valid=%u,crc=0x%08lx\r\n",
    ma732CorrectionFlashValid() ? 1U : 0U,
    ma732CorrectionFlashCrc());
  p("cal_help,l=limited_10x_sweep,vNNN=duty_pm,SW1=run_stop,d=direction,f/r=limited_run,s=stop,p=config,x/y/n=axis,bNNN=BCT\r\n");
  p("cal_header,t_ms,seq,dir,enc_before,enc_after,enc_mid,ma732_raw,duty_pm,current_raw,spi_errors,ma732_corrected_raw\r\n");
}

void motorCalibrationProcess(void)
{
  const uint32_t now_ms = HAL_GetTick();
  uint8_t command;

  while (uartReadByte(&command)) {
    if (command == (uint8_t)'l') {
      motor_calibration_rtt_session = false;
    }
    motorCalibrationHandleCommand(command);
  }
  while (rttTransportReadByte(&command)) {
    if (command == (uint8_t)'l') {
      motor_calibration_rtt_session = true;
    }
    motorCalibrationHandleCommand(command);
  }
  motorCalibrationHandleSwitches(now_ms);
  motorCalibrationUpdateMotionLimit();

  if (motor_calibration_running &&
      (uint32_t)(now_ms - motor_calibration_last_sample_ms) >=
        MOTOR_CALIBRATION_SAMPLE_PERIOD_MS) {
    motor_calibration_last_sample_ms = now_ms;
    motorCalibrationPrintSample(now_ms);
  }
}
