/* Two independent 2 kHz PD/PID/homing loops; fault, service lease and update inhibit both axes. */
#include "dual_control.h"
#include "dual_debug_control.h"
#ifndef DUAL_HOST_TEST
#include "dual_diagnostics.h"
#endif

#include <math.h>
#include <string.h>
#define PI2 6.28318530718f
#define ANGLE_LIMIT 6.45771823f
static int32_t delta(int32_t a, int32_t b)
{
  return (int32_t)((uint32_t)a - (uint32_t)b);
}
static uint32_t distance(int32_t a, int32_t b)
{
  int32_t d = delta(a, b);
  return d < 0 ? 0U - (uint32_t)d : (uint32_t)d;
}
static float clamp(float x, float lim)
{
  return x > lim ? lim : (x < -lim ? -lim : x);
}
static float wrap(float v)
{
  while (v < 0) v += PI2;
  while (v >= PI2) v -= PI2;
  return v;
}
float dualCorrectAngle(const dual_axis_settings_t * s, uint16_t raw)
{
  unsigned i = raw >> 8, f = raw & 255;
  float correction = (float)s->lut[i] + ((float)(s->lut[(i + 1) & 255] - s->lut[i]) * (float)f) * (1.0f / 256.0f);
  return wrap(((float)raw + correction) * (PI2 / 65536.0f) * (float)s->magnetic_direction + s->mechanical_zero + s->zero_trim);
}
static void clearAxis(dual_axis_t * a)
{
  a->output = 0;
  a->duty_valid = a->angle_valid = a->reference_valid = false;
  a->integral = 0;
  if (a->home_phase) a->home_result = 3;
  a->home_phase = 0;
  if (a->mode != AXIS_DISABLED) a->mode = AXIS_IDLE;
}
void dualControlInit(dual_control_t * c, const dual_settings_t * s, uint32_t now)
{
  memset(c, 0, sizeof(*c));
  c->mode = DUAL_NORMAL;
  c->fault_axis = 255;
  c->started_at = now;
  for (unsigned i = 0; i < 2; i++) {
    c->axis[i].mode = AXIS_IDLE;
    c->axis[i].current_limit = DUAL_DEFAULT_CURRENT_A;
    c->axis[i].rad_per_count = -PI2 / s->axis[i].counts_per_turn;
    c->axis[i].trial = (dual_trial_t){.at = now, .state = TRIAL_READY, .reason = TRIAL_BOOT};
  }
}
void dualControlFault(dual_control_t * c, uint16_t error, uint8_t axis, uint32_t now)
{
  if (!c->error) {
#ifndef DUAL_HOST_TEST
    dualDiagnosticFault(c,error,axis,now);
#endif
    c->error = error;
    c->fault_axis = axis;
  }
  for (unsigned i = 0; i < 2; i++) {
    clearAxis(&c->axis[i]);
    dualTrialFinish(&c->axis[i].trial, now, TRIAL_FAULT);
  }
  if (error == DUAL_ERR_HOME && axis < 2) c->axis[axis].home_result = 4;
  calibrationMotionAbort(&c->calibration, 6);
  c->service_open = false;
  dualDebugAbort(c);
  c->mode = DUAL_FAULT;
}
void dualControlStop(dual_control_t * c, const dual_settings_t * s, uint32_t now)
{
  (void)s;
  for (unsigned i = 0; i < 2; i++) {
    clearAxis(&c->axis[i]);
    dualTrialFinish(&c->axis[i].trial, now, TRIAL_STOP);
  }
  if (c->debug_duty || c->gui.source || c->calibration.segmented) {
    for (unsigned i = 0; i < 2; i++) c->axis[i].current_limit = DUAL_DEFAULT_CURRENT_A;
  }
  c->debug_duty = false;
  dualDebugAbort(c);
  calibrationMotionAbort(&c->calibration, 1);
  c->service_open = false;
  c->mode = c->error ? DUAL_FAULT : DUAL_NORMAL;
}
void dualControlUpdate(dual_control_t * c, uint32_t now)
{
  c->debug_duty = false;
  dualDebugAbort(c);
  for (unsigned i = 0; i < 2; i++) {
    clearAxis(&c->axis[i]);
    dualTrialFinish(&c->axis[i].trial, now, TRIAL_STOP);
  }
  calibrationMotionAbort(&c->calibration, 1);
  c->service_open = false;
  c->mode = DUAL_UPDATING;
}
bool dualControlService(dual_control_t * c, const dual_settings_t * s, bool enter, uint32_t now)
{
  if (c->mode == DUAL_UPDATING) return false;
  if (!enter) {
    dualControlStop(c, s, now);
    return true;
  }
  dualControlStop(c, s, now);
  calibrationMotionAbort(&c->calibration, 1);
  c->mode = DUAL_MAINTENANCE;
  c->service_open = true;
  c->lease_at = now;
  return true;
}
bool dualControlSelect(dual_control_t * c, unsigned axis)
{
  if (axis >= 2 || c->mode != DUAL_MAINTENANCE || c->debug_duty || calibrationMotionInProgress(&c->calibration)) return false;
  c->selected_axis = (uint8_t)axis;
  memset(&c->calibration, 0, sizeof c->calibration);
  return true;
}
bool dualControlArm(dual_control_t * c, unsigned i, uint32_t now)
{
  if (i >= 2 || c->error || calibrationMotionInProgress(&c->calibration) || c->debug_duty ||
      (c->mode != DUAL_NORMAL && !(c->mode == DUAL_MAINTENANCE && c->service_open && c->selected_axis == i))) return false;
  if (!dualTrialArm(&c->axis[i].trial, now)) return false;
  dual_axis_t * a = &c->axis[i];
  a->duty_valid = a->angle_valid = false;
  a->output = a->integral = 0;
  if (a->home_phase) a->home_result = 3;
  a->home_phase = 0;
  return true;
}
bool dualControlDebugDuty(dual_control_t * c, unsigned i, float duty, float current, uint32_t now, const dual_input_t in[2])
{
  if (i >= 2 || c->mode != DUAL_MAINTENANCE || !c->service_open || c->error || i != c->selected_axis || now - c->lease_at >= 500 ||
      (c->debug_duty && now - c->axis[i].duty_at >= 100) ||
      calibrationMotionInProgress(&c->calibration) || !isfinite(duty) || fabsf(duty) > 0.8f ||
      !isfinite(current) || current <= 0 || current > DUAL_TRIAL_CURRENT_A || !dualTrialAdmitted(&c->axis[i].trial, now) ||
      !in[i].magnetic_valid || now - in[i].magnetic_at >= 20) return false;
  /* Explicit RAM-only commissioning path; no angle/home command or saved enable is required. */
  if (!c->debug_duty) {
    for (unsigned j = 0; j < 2; j++) clearAxis(&c->axis[j]);
  }
  c->debug_duty = true;
  c->axis[i].current_limit = current;
  c->axis[i].duty_command = duty;
  c->axis[i].duty_at = now;
  c->axis[i].duty_valid = true;
  c->lease_at = now;
  return true;
}
bool dualControlCalibrate(dual_control_t * c, const dual_settings_t * s, bool lut, uint32_t now, const dual_input_t in[2])
{
  unsigned i = c->selected_axis;
  if (
    c->mode != DUAL_MAINTENANCE || c->debug_duty || (c->error && c->error != DUAL_ERR_CALIBRATION) || c->axis[i].current_limit <= 0 || !in[i].magnetic_valid ||
    now - in[i].magnetic_at >= 20 || !dualTrialAdmitted(&c->axis[i].trial, now))
    return false;
  return calibrationMotionStart(&c->calibration, lut, now, in[i].count, s->axis[i].counts_per_turn);
}
bool dualControlRangeTrial(dual_control_t *c,const dual_settings_t *s,unsigned i,unsigned op,uint32_t now,const dual_input_t in[2])
{
  if(i>=2 || op>3 || c->mode!=DUAL_MAINTENANCE || !c->service_open || c->selected_axis!=i ||
     c->error || c->debug_duty || now-c->lease_at>=500) return false;
  calibration_motion_t *m=&c->calibration;
  if(op==2) {
    if(!m->segmented || !calibrationMotionActive(m)) return false;
    calibrationMotionPause(m,1);
    c->axis[i].output=c->axis[i].duty_command=0;
    dualTrialFinish(&c->axis[i].trial,now,TRIAL_STOP);
    return true;
  }
  if(!in[i].magnetic_valid || now-in[i].magnetic_at>=20 ||
     (op==0 && calibrationMotionInProgress(m)) ||
     (op==3 && (!m->segmented || m->state!=4)) ||
     (op==1 && (!m->segmented || !m->paused || !calibrationMotionInProgress(m))) ||
     !dualTrialArm(&c->axis[i].trial,now)) return false;
  bool ok;
  if(op==0 || op==3) {
    ok=calibrationMotionStart(m,op==3,now,in[i].count,s->axis[i].counts_per_turn);
    if(ok) { m->segmented=true; m->duty_limit=CALIBRATION_TRIAL_DUTY_PERMILLE; }
  } else ok=calibrationMotionResume(m,now);
  if(!ok) { dualTrialFinish(&c->axis[i].trial,now,TRIAL_STOP); return false; }
  /* This permit is volatile and selected-axis-only; saved normal enable stays unchanged. */
  c->axis[i].current_limit=DUAL_DEFAULT_CURRENT_A;
  c->axis[i].duty_command=0;
  c->lease_at=now;
  return true;
}
bool dualControlCommand(dual_control_t * c, const dual_settings_t * s, unsigned i, unsigned kind, float value, uint32_t at, uint32_t now)
{
  if (i >= 2 || kind > CMD_HOME || !isfinite(value) || now - at >= 100 || c->mode != DUAL_NORMAL) return false;
  dual_axis_t * a = &c->axis[i];
  if (kind == CMD_CURRENT) {
    if (value < 0 || value > DUAL_TRIAL_CURRENT_A) return false;
    a->current_limit = value;
    if (value == 0) {
      bool reference = a->reference_valid;
      clearAxis(a);
      dualTrialFinish(&a->trial, now, TRIAL_STOP);
      a->reference_valid = reference;
    }
    return true;
  }
  /* Zero current inhibits admission too: restoring the limit cannot replay old motion. */
  if (a->current_limit <= 0 || !dualTrialAdmitted(&a->trial, now)) return false;
  if (kind == CMD_DUTY) {
    if (fabsf(value) > 1) return false;
    a->duty_command = clamp(value, 0.8f);
    a->duty_at = at;
    a->duty_valid = true;
    if (a->home_phase) {
      a->home_phase = 0;
      a->home_result = 3;
    }
    return true;
  }
  if (kind == CMD_ANGLE) {
    if (fabsf(value) > ANGLE_LIMIT) return false;
    a->angle_command = value;
    a->angle_at = at;
    a->angle_valid = true;
    return true;
  }
  if (a->home_phase || a->current_limit <= 0 || (a->duty_valid && now - a->duty_at < 100)) return false;
  if (!s->axis[i].calibrated) {
    dualControlFault(c, DUAL_ERR_CALIBRATION, (uint8_t)i, now);
    return false;
  }
  a->reference_valid = false;
  a->home_phase = 1;
  a->home_result = 1;
  a->home_at = a->phase_at = a->window_at = now;
  a->travel = a->stall_windows = 0;
  a->mode = AXIS_HOMING;
  return true;
}
static float pid(dual_axis_t * a, const dual_axis_settings_t * s, float target)
{
  float error = target - a->angle, derivative = (a->angle - a->previous_angle) * 2000.0f;
  float candidate = a->integral + s->ki * error * 0.0005f;
  float result = s->kp * error + candidate - s->kd * derivative;
  if (fabsf(result) <= 1 || (result > 1 && error < 0) || (result < -1 && error > 0)) a->integral = candidate;
  a->previous_angle = a->angle;
  float d = clamp(result, 1);
  if (fabsf(d) <= 0.02f) return 0;
  /* Preserve existing breakaway mapping; physical direction must be commissioned. */
  return clamp(copysignf((0.40f + (fabsf(d) - 0.02f) * (0.60f / 0.98f)) * 0.40f, d), 0.20f);
}
static void home(dual_control_t * c, unsigned i, const dual_axis_settings_t * s, const dual_input_t * in, uint32_t now)
{
  dual_axis_t * a = &c->axis[i];
  a->output = 0;
  if (a->home_phase == 1) {
    a->previous_count = a->window_count = in->count;
    if (now - a->phase_at >= 100) {
      a->home_phase = 2;
      a->phase_at = a->window_at = now;
    }
    return;
  }
  if (a->home_phase == 2) {
    a->travel += distance(in->count, a->previous_count);
    a->previous_count = in->count;
    float max_rad = s->range_measured ? s->right_end - s->left_end + PI2 * (20.0f / 360.0f) : PI2 * (760.0f / 360.0f);
    if (now - a->home_at >= 5000 || a->travel >= (uint32_t)(max_rad * s->counts_per_turn / PI2)) {
      dualControlFault(c, DUAL_ERR_HOME, (uint8_t)i, now);
      return;
    }
    if (now - a->window_at >= 100) {
      a->stall_windows = (now - a->phase_at >= 500 && distance(in->count, a->window_count) <= 500) ? a->stall_windows + 1 : 0;
      a->window_count = in->count;
      a->window_at = now;
      if (a->stall_windows >= 3) {
        float endpoint = s->range_measured ? s->right_end + s->zero_trim : 6.63225116f;
        a->reference_angle = in->magnetic + roundf((endpoint - in->magnetic) / PI2) * PI2;
        a->reference_count = in->count;
        a->reference_valid = true;
        a->angle = a->reference_angle;
        a->end_count = in->count;
        a->previous_angle = a->angle;
        a->integral = 0;
        a->home_phase = 3;
        a->phase_at = now;
        return;
      }
    }
    a->output = 0.20f;
    return;
  }
  if (a->home_phase == 3) {
    if (now - a->phase_at >= 100) {
      a->home_phase = 4;
      a->phase_at = now;
    }
    return;
  }
  if (a->home_phase == 4) {
    if (now - a->phase_at >= 10000) {
      dualControlFault(c, DUAL_ERR_HOME, (uint8_t)i, now);
      return;
    }
    if (a->angle <= s->zero_trim + 0.0041f) {
      a->home_phase = 5;
      a->phase_at = now;
      return;
    }
    a->output = pid(a, s, s->zero_trim);
    return;
  }
  if (a->home_phase == 5 && now - a->phase_at >= 100) {
    a->home_phase = 0;
    a->home_result = 2;
    a->mode = AXIS_IDLE;
  }
}
void dualControlTick(dual_control_t * c, const dual_settings_t * s, const dual_input_t in[2], uint32_t now, uint32_t us)
{
  uint32_t elapsed = c->timing_valid ? us - c->last_us : 500;
  c->timing_valid = true;
  c->last_us = us;
  c->tick_count++;
  for (unsigned i = 0; i < 2; i++) {
    if (dualTrialPoll(&c->axis[i].trial, now)) {
      if(c->gui.source) { dualDebugLimit(c,i,now);continue; }
      if(c->calibration.segmented && calibrationMotionActive(&c->calibration) && c->selected_axis==i) {
        calibrationMotionPause(&c->calibration,2);
        c->axis[i].output=c->axis[i].duty_command=0;
      } else dualControlStop(c, s, now);
    }
  }
  if (c->mode == DUAL_UPDATING) return;
  if (elapsed > 1000 && (c->mode == DUAL_NORMAL || c->gui.source || c->debug_duty || calibrationMotionActive(&c->calibration))) dualControlFault(c, DUAL_ERR_DELAY, 255, now);
  if (c->debug_duty && now - c->axis[c->selected_axis].duty_at >= 100) dualControlStop(c, s, now);
  if (c->service_open && now - c->lease_at >= 500) dualControlStop(c, s, now);
  for (unsigned i = 0; i < 2; i++) {
    dual_axis_t * a = &c->axis[i];
    const dual_axis_settings_t * cfg = &s->axis[i];
    a->rpm = (float)delta(in[i].count, a->previous_count) * (60000000.0f / 4096.0f) / (float)(elapsed ? elapsed : 500);
    if (a->home_phase != 2) a->previous_count = in[i].count;
    a->angle = a->reference_angle + (float)delta(in[i].count, a->reference_count) * a->rad_per_count;
    a->output = 0;
    bool debug = c->debug_duty && c->mode == DUAL_MAINTENANCE && c->selected_axis == i;
    bool range = c->mode==DUAL_MAINTENANCE && c->service_open && c->selected_axis==i && c->calibration.segmented && calibrationMotionInProgress(&c->calibration);
    bool sensor_required = debug || range || c->mode == DUAL_NORMAL || (c->mode == DUAL_MAINTENANCE && calibrationMotionActive(&c->calibration));
    if (now - c->started_at >= 20 && sensor_required && (!in[i].magnetic_valid || now - in[i].magnetic_at >= 20)) {
      dualControlFault(c, DUAL_ERR_SENSOR, (uint8_t)i, now);
      break;
    }
    /* Atlasは下段の既存AB制御を使う。旧CANのモード選択でAXIS_IDLEへ戻さない。 */
    if(c->gui.source==DBG_ATLAS) continue;
    if ((c->mode != DUAL_NORMAL && !debug) || a->current_limit <= 0) continue;
    if (a->duty_valid && now - a->duty_at < 100) {
      a->mode = AXIS_DUTY;
      a->output = a->duty_command;
    } else {
      if (a->home_phase) home(c, i, cfg, &in[i], now);
      if (c->mode == DUAL_FAULT) break;
      if (a->reference_valid && a->angle_valid && now - a->angle_at < 100) {
        if (a->mode != AXIS_ANGLE) {
          a->previous_angle = a->angle;
          a->integral = 0;
        }
        if (a->home_phase) {
          a->home_phase = 0;
          a->home_result = 3;
        }
        a->mode = AXIS_ANGLE;
        a->output = pid(a, cfg, a->angle_command);
      } else if (!a->home_phase)
        a->mode = AXIS_IDLE;
    }
  }
  if (c->mode == DUAL_MAINTENANCE && calibrationMotionInProgress(&c->calibration)) {
    unsigned i = c->selected_axis;
    if ((c->tick_count & 1U) == 0) c->axis[i].duty_command = (float)calibrationMotionTick(&c->calibration, now, in[i].count, in[i].raw) * 0.001f;
    if (calibrationMotionActive(&c->calibration)) c->axis[i].output = c->axis[i].duty_command;
  }
  dualDebugTick(c,s,in,now);
  for (unsigned i = 0; i < 2; i++) {
    dual_axis_t * a = &c->axis[i];
    if (c->mode == DUAL_FAULT || c->mode == DUAL_SERVICE_REQUIRED || a->current_limit <= 0) a->output = 0;
    if (a->output * a->rpm < 0 && fabsf(a->rpm) > 29000) {
      float factor = (30000 - fabsf(a->rpm)) * 0.001f;
      a->output *= factor > 0 ? factor : 0;
    }
    a->output = clamp(a->output, c->gui.source==DBG_ATLAS && c->gui.axis[i].mode==DBG_ANGLE ? 1.0f : 0.8f);
    if (a->trial.state == TRIAL_RUNNING &&
        ((c->mode == DUAL_NORMAL && a->mode == AXIS_IDLE) ||
         (c->mode == DUAL_MAINTENANCE && !c->gui.source && !c->debug_duty && !calibrationMotionActive(&c->calibration))))
      dualTrialFinish(&a->trial, now, TRIAL_STOP);
    if (!dualTrialAdmitted(&a->trial, now)) a->output = 0;
    if ((a->output != 0 || (c->gui.axis[i].realtime && c->gui.axis[i].mode==DBG_ANGLE)) && a->trial.state == TRIAL_ARMED) {
      a->trial.state = TRIAL_RUNNING;
      a->trial.at = now; /* Zero PWM intervals and command refreshes never reset this timestamp. */
    }
  }
}
