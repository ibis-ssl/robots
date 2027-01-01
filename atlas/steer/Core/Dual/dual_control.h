/* Fixed two-axis controller, board mode ownership and hardware-independent safety rules. */
#ifndef DUAL_CONTROL_H
#define DUAL_CONTROL_H
#include "calibration_motion.h"
#include "dual_settings.h"
#include "dual_trial.h"
#include "dual_debug_state.h"
enum { DUAL_SERVICE_REQUIRED, DUAL_NORMAL, DUAL_MAINTENANCE, DUAL_FAULT, DUAL_UPDATING };
enum { AXIS_DISABLED, AXIS_IDLE, AXIS_DUTY, AXIS_ANGLE, AXIS_HOMING };
enum { DUAL_ERR_NONE, DUAL_ERR_SENSOR, DUAL_ERR_CAN, DUAL_ERR_DELAY, DUAL_ERR_HOME, DUAL_ERR_CALIBRATION, DUAL_ERR_REMOTE };
enum { CMD_DUTY, CMD_ANGLE, CMD_CURRENT, CMD_HOME };
typedef struct
{
  int32_t count;
  uint16_t raw, current_raw, temperature_raw;
  uint32_t magnetic_at, adc_at, spi_errors, adc_sequence, adc_us;
  bool magnetic_valid, current_valid;
  float magnetic, current, current_display, temperature;
} dual_input_t;
typedef struct
{
  uint8_t mode, home_phase, home_result;
  bool reference_valid, duty_valid, angle_valid;
  uint32_t duty_at, angle_at, phase_at, window_at, home_at, stall_windows, travel;
  int32_t previous_count, window_count, reference_count, end_count;
  float duty_command, angle_command, current_limit, reference_angle, angle, rpm;
  float integral, previous_angle, output;
  float rad_per_count;
  dual_trial_t trial;
} dual_axis_t;
typedef struct
{
  dual_axis_t axis[2];
  uint8_t mode, fault_axis, selected_axis;
  uint16_t error;
  bool service_open, timing_valid, debug_duty;
  uint32_t lease_at, started_at, last_us, tick_count;
  calibration_motion_t calibration;
  dual_debug_t gui;
} dual_control_t;
void dualControlInit(dual_control_t * c, const dual_settings_t * s, uint32_t now_ms);
void dualControlFault(dual_control_t * c, uint16_t error, uint8_t axis, uint32_t now);
bool dualControlCommand(dual_control_t * c, const dual_settings_t * s, unsigned axis, unsigned command, float value, uint32_t received, uint32_t now);
bool dualControlService(dual_control_t * c, const dual_settings_t * s, bool enter, uint32_t now);
bool dualControlSelect(dual_control_t * c, unsigned axis);
bool dualControlArm(dual_control_t * c, unsigned axis, uint32_t now);
bool dualControlDebugDuty(dual_control_t * c, unsigned axis, float duty, float current, uint32_t now, const dual_input_t in[2]);
bool dualControlCalibrate(dual_control_t * c, const dual_settings_t * s, bool lut, uint32_t now, const dual_input_t in[2]);
bool dualControlRangeTrial(dual_control_t * c, const dual_settings_t * s, unsigned axis, unsigned operation, uint32_t now, const dual_input_t in[2]);
void dualControlStop(dual_control_t * c, const dual_settings_t * s, uint32_t now);
void dualControlUpdate(dual_control_t * c, uint32_t now);
void dualControlTick(dual_control_t * c, const dual_settings_t * s, const dual_input_t in[2], uint32_t now_ms, uint32_t now_us);
float dualCorrectAngle(const dual_axis_settings_t * s, uint16_t raw);
#endif
