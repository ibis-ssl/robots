/* 2 kHzの独立軸デバッグ制御。手動は角度基準/SPI差を参照せず、初期化と角度指令はABを使う。 */
#include "dual_debug_control.h"
#include <math.h>
#include <string.h>
#define TAU 6.28318530718f
#define DEG 0.01745329252f
static int32_t delta(int32_t a,int32_t b) { return (int32_t)((uint32_t)a-(uint32_t)b); }
static float clamp(float v,float limit) { return v>limit?limit:(v< -limit?-limit:v); }
/* 校正中の一時的な電流上限を他のモードに引き継がない。 */
static void resetInitCurrent(dual_control_t *c,unsigned i) {
  unsigned mode=c->gui.axis[i].mode;
  if(c->gui.source==DBG_ATLAS && (mode==DBG_INITIALISE || mode==DBG_PAUSED))
    c->axis[i].current_limit=DUAL_DEFAULT_CURRENT_A;
}
void dualDebugAbort(dual_control_t *c) {
  for(unsigned i=0;i<2;i++) {
    resetInitCurrent(c,i);
    dual_trial_t *t=&c->axis[i].trial;
    t->allow_continuous=false;
    t->continuous=false;
  }
  memset(&c->gui,0,sizeof c->gui);
}
static void stopAxis(dual_control_t *c,unsigned i,uint32_t now,uint8_t reason) {
  resetInitCurrent(c,i);
  dual_debug_axis_t *g=&c->gui.axis[i];
  if((g->mode==DBG_INITIALISE || g->mode==DBG_PAUSED) && calibrationMotionInProgress(&g->motion)) { g->initialised=false; calibrationMotionAbort(&g->motion,1); }
  g->mode=DBG_IDLE;g->arriving=false;g->realtime=false;g->steering_integral=0;
  c->axis[i].output=0;c->axis[i].mode=AXIS_IDLE;
  dualTrialFinish(&c->axis[i].trial,now,reason);
}
void dualDebugLimit(dual_control_t *c,unsigned i,uint32_t now) {
  dual_debug_axis_t *g=&c->gui.axis[i];
  if(g->mode==DBG_INITIALISE) {
    resetInitCurrent(c,i);
    calibrationMotionPause(&g->motion,2);g->mode=DBG_PAUSED;c->axis[i].output=0;
  } else stopAxis(c,i,now,TRIAL_LIMIT);
}
static float position(dual_debug_axis_t *g,float error,float limit) {
  float out=clamp(error*(.008f/DEG)-g->velocity*.0005f,limit);
  if(fabsf(error)<=2.0f*DEG) return 0;
  float minimum=fminf(.08f,limit);
  if(fabsf(g->velocity)<20 && fabsf(out)<minimum && out*error>=0) out=copysignf(minimum,error);
  return out;
}
static float steeringPosition(dual_debug_axis_t *g,const dual_steering_t *s,float error,float limit) {
  if(fabsf(error)<=(float)s->deadband*(.1f*DEG)) {
    g->steering_integral=0;
    return 0;
  }
  float base=error*(s->kp*(.01f/DEG))-g->velocity*(s->kd*.01f);
  if(s->ki) {
    float previous=clamp(g->steering_integral,limit);
    float next=clamp(previous+error*(s->ki*(.01f*.0005f/DEG)),limit);
    float requested=base+next;
    /* 飽和を深める積分だけを抑止し、飽和から戻る積分は通す。 */
    g->steering_integral=(requested>limit && next>previous) || (requested< -limit && next<previous) ? previous : next;
  } else g->steering_integral=0;
  float out=clamp(base+g->steering_integral,limit);
  float minimum=fminf((float)s->min_duty*.005f,limit);
  if(fabsf(g->velocity)<20 && fabsf(out)<minimum && out*error>=0) out=copysignf(minimum,error);
  return out;
}
uint8_t dualDebugCommand(dual_control_t *c,const dual_settings_t *s,const dual_input_t in[2],uint8_t source,uint8_t token,unsigned op,unsigned i,uint32_t value,uint32_t now,uint32_t *reply) {
  *reply=0;
  if(op==DBG_INFO) { *reply=0x01000007U;return DBG_OK; }
  if(op==DBG_STOP_ALL) { dualControlStop(c,s,now);return DBG_OK; }
  if(op==DBG_BOARD) {
    switch(value) { case 0:*reply=DUAL_HW;break;case 1:*reply=c->error;break;case 2:*reply=c->gui.source;break;case 3:*reply=s->can_offset;break;case 4:*reply=c->tick_count;break;case 18:*reply=c->fault_axis;break;case 19:*reply=c->mode;break;default:return DBG_BAD_COMMAND; }
    return DBG_OK;
  }
  if(op==DBG_AXIS) {
    if(i>=2 || !token || (source!=DBG_RTT && source!=DBG_CAN)) return DBG_BAD_COMMAND;
    dual_debug_axis_t *g=&c->gui.axis[i];dual_axis_t *a=&c->axis[i];
    switch(value) {
      case 0:*reply=g->mode|((uint32_t)g->initialised<<4)|((uint32_t)a->trial.state<<5)|((uint32_t)a->trial.reason<<8)|((uint32_t)a->trial.continuous<<14)|((uint32_t)g->realtime<<15)|((uint32_t)g->result<<16)|((uint32_t)g->motion.state<<24);break;
      case 1:*reply=(uint32_t)in[i].count;break;
      case 2:*reply=in[i].raw|((uint32_t)(now-in[i].magnetic_at)<<16);break;
      case 3:*reply=(uint32_t)(int32_t)(a->angle/DEG*1000);break;
      case 4:*reply=(uint32_t)(int32_t)(g->target/DEG*1000);break;
      case 5:*reply=(uint32_t)(int32_t)(a->output*1000);break;
      case 6:*reply=dualTrialCoolRemaining(&a->trial,now);break;
      case 7:*reply=(uint32_t)(int32_t)(g->left/DEG*1000);break;
      case 8:*reply=(uint32_t)(int32_t)(g->right/DEG*1000);break;
      case 9:*reply=in[i].current_valid?(uint32_t)(int32_t)(in[i].current_display*1000):0x80000000U;break;
      case 10:*reply=(g->mode==DBG_INITIALISE || g->mode==DBG_PAUSED)?g->init_current_ma:g->current_ma;break;
      case 11:*reply=dualTrialRunRemaining(&a->trial,now);break;
      case 12:*reply=g->motion.total_travel;break;
      case 13:*reply=g->init_current_ma|((uint32_t)g->init_duty<<11)|((uint32_t)g->angle_duty<<19);break;
      case 14:*reply=g->angle_duty;break;
      default:return DBG_BAD_COMMAND;
    }
    return DBG_OK;
  }
  if(op==DBG_OPEN) {
    if(!token || (source!=DBG_RTT && source!=DBG_CAN)) return DBG_BAD_COMMAND;
    if(c->gui.source) {
      if(c->gui.source!=source || c->gui.token!=token || c->gui.nonce!=value) return DBG_BUSY;
      c->gui.lease_at=now;*reply=value;return DBG_OK;
    }
    if(c->error || c->mode==DUAL_UPDATING || c->debug_duty || calibrationMotionInProgress(&c->calibration) || c->axis[0].output || c->axis[1].output) return DBG_BAD_STATE;
    dualControlStop(c,s,now);c->mode=DUAL_MAINTENANCE;
    c->gui.source=source;c->gui.token=token;c->gui.nonce=value;c->gui.lease_at=now;
    for(unsigned k=0;k<2;k++) {
      c->gui.axis[k].current_ma=DUAL_DEFAULT_CURRENT_MA;c->gui.axis[k].duration_ms=3000;
      c->gui.axis[k].init_current_ma=DUAL_DEFAULT_CURRENT_MA;c->gui.axis[k].init_duty=150;c->gui.axis[k].angle_duty=200;
    }
    *reply=value;return DBG_OK;
  }
  if(c->gui.source!=source || c->gui.token!=token || !token) return DBG_BUSY;
  if(now-c->gui.lease_at>=100U) { dualControlStop(c,s,now);return DBG_BAD_STATE; }
  if(op==DBG_PING) { c->gui.lease_at=now;return DBG_OK; }
  if(op==DBG_CLOSE) { dualControlStop(c,s,now);return DBG_OK; }
  if(op==DBG_INIT_BOTH || op==DBG_ANGLE_BOTH) {
    /* Validate in a candidate; neither axis changes if the other rejects. The
       caller pauses control until the commit, so both begin on the same tick. */
    dual_control_t candidate=*c;uint32_t ignored;
    for(unsigned k=0;k<2;k++) {
      uint8_t code;
      if(op==DBG_INIT_BOTH) code=dualDebugCommand(&candidate,s,in,source,token,DBG_INIT,k,0,now,&ignored);
      else {
        uint32_t duration=candidate.axis[k].trial.allow_continuous?0:3000;
        code=dualDebugCommand(&candidate,s,in,source,token,DBG_LIVE_CONFIG,k,(duration<<16)|candidate.gui.axis[k].current_ma,now,&ignored);
        if(code==DBG_OK) {
          int32_t angle=(int16_t)(value>>(k*16));
          code=dualDebugCommand(&candidate,s,in,source,token,DBG_LIVE_ANGLE,k,(uint32_t)(angle*100),now,&ignored);
        }
      }
      if(code!=DBG_OK)return code;
    }
    *c=candidate;return DBG_OK;
  }
  if(op==DBG_POLICY) {
    if(value>1) return DBG_LIMIT;
    for(unsigned k=0;k<2;k++)
      if(c->gui.axis[k].mode!=DBG_IDLE || dualTrialAdmitted(&c->axis[k].trial,now)) return DBG_BAD_STATE;
    for(unsigned k=0;k<2;k++) {
      dual_trial_t *t=&c->axis[k].trial;
      t->allow_continuous=value==0;
      (void)dualTrialPoll(t,now);
    }
    *reply=value;return DBG_OK;
  }
  if(i>=2) return DBG_BAD_COMMAND;
  dual_debug_axis_t *g=&c->gui.axis[i];dual_axis_t *a=&c->axis[i];
  if(op==DBG_STOP_AXIS) { stopAxis(c,i,now,TRIAL_STOP);return DBG_OK; }
  if(op==DBG_ANGLE_CONFIG) {
    if(value<1 || value>800) return DBG_LIMIT;
    g->angle_duty=(uint16_t)value;*reply=value;return DBG_OK;
  }
  if(op==DBG_INIT_CONFIG) {
    unsigned current=value&2047U,search=(value>>11)&255U,neutral=(value>>19)&1023U;
    if(g->mode!=DBG_IDLE) return DBG_BAD_STATE;
    if((value>>29) || current<1 || current>DUAL_TRIAL_CURRENT_MA || search<1 || search>200 || neutral<1 || neutral>800) return DBG_LIMIT;
    g->init_current_ma=(uint16_t)current;g->init_duty=(uint16_t)search;g->angle_duty=(uint16_t)neutral;
    *reply=value;return DBG_OK;
  }
  if(op==DBG_CONFIG || op==DBG_LIVE_CONFIG) {
    unsigned current=value&65535U,duration=value>>16;
    bool continuous=op==DBG_LIVE_CONFIG && duration==0 && a->trial.allow_continuous;
    if((g->mode!=DBG_IDLE && !(op==DBG_LIVE_CONFIG && g->realtime)) || current<1 || current>DUAL_TRIAL_CURRENT_MA || (!continuous && (duration<100 || duration>3000))) return DBG_LIMIT;
    g->current_ma=(uint16_t)current;g->duration_ms=(uint16_t)duration;
    if(g->realtime) { a->current_limit=(float)current*.001f;a->trial.continuous=continuous; }
    return DBG_OK;
  }
  if(op==DBG_RESUME) {
    if(g->mode!=DBG_PAUSED || !dualTrialArm(&a->trial,now)) return DBG_BAD_STATE;
    if(!calibrationMotionResume(&g->motion,now)) { dualTrialFinish(&a->trial,now,TRIAL_STOP);return DBG_BAD_STATE; }
    g->mode=DBG_INITIALISE;g->arriving=false;return DBG_OK;
  }
  bool live=op==DBG_LIVE_DUTY || op==DBG_LIVE_ANGLE;
  if(live)op=op==DBG_LIVE_DUTY?DBG_SET_DUTY:DBG_SET_ANGLE;
  bool update=live && g->realtime && ((op==DBG_SET_DUTY && g->mode==DBG_DUTY) || (op==DBG_SET_ANGLE && g->mode==DBG_ANGLE));
  if((g->mode!=DBG_IDLE && !update) || c->error) return DBG_BAD_STATE;
  int32_t signed_value=(int32_t)value;
  if(op==DBG_SET_DUTY && (signed_value< -800 || signed_value>800 || signed_value==0)) return DBG_LIMIT;
  if(op==DBG_SET_ANGLE) {
    float target=(float)signed_value*(DEG/1000);
    if(!g->initialised || target<g->left+30*DEG || target>g->right-30*DEG) return DBG_RANGE;
    g->target=target;
  }
  if(op!=DBG_SET_DUTY && op!=DBG_SET_ANGLE && op!=DBG_INIT) return DBG_BAD_COMMAND;
  if(op!=DBG_SET_DUTY && (!in[i].magnetic_valid || now-in[i].magnetic_at>=20)) return DBG_SENSOR;
  if(update) {
    if(!dualTrialAdmitted(&a->trial,now)) return DBG_BAD_STATE;
    if(op==DBG_SET_DUTY)a->duty_command=(float)signed_value*.001f;
    g->arriving=false;return DBG_OK; /* Preserve the active trial's start timestamp. */
  }
  if(!dualTrialArm(&a->trial,now)) return DBG_BAD_STATE;
  g->realtime=live;
  a->trial.continuous=live && g->duration_ms==0 && a->trial.allow_continuous;
  a->current_limit=(float)(op==DBG_INIT?g->init_current_ma:g->current_ma)*.001f;g->command_at=now;g->previous_count=in[i].count;g->velocity=0;g->arriving=false;g->result=0;g->steering_integral=0;
  if(op==DBG_SET_DUTY) { g->mode=DBG_DUTY;a->duty_command=(float)signed_value*.001f;a->mode=AXIS_DUTY; }
  else if(op==DBG_INIT) {
    memset(&g->motion,0,sizeof g->motion);
    g->init_adc_seen=false;
    g->init_failure=g->init_failure_phase=0;
    a->duty_command=0;
    if(!calibrationMotionStart(&g->motion,false,now,in[i].count,s->axis[i].counts_per_turn)) return DBG_BAD_STATE;
    g->motion.segmented=true;g->motion.duty_limit=g->init_duty;
    g->initialised=false;a->reference_valid=false;g->mode=DBG_INITIALISE;a->mode=AXIS_HOMING;
  } else { g->mode=DBG_ANGLE;a->mode=AXIS_ANGLE; }
  return DBG_OK;
}
/* 2 kHzで丸め前の電流を監視。診断番号はv11の初回Fault形式と共通。 */
static uint8_t initCurrentFault(dual_debug_axis_t *g,const dual_input_t *in,uint32_t us) {
  enum { ADC_INVALID=2, OVERCURRENT=3, ADC_STALE=4, ADC_GAP=5 };
  if(!in->current_valid || !isfinite(in->current) || in->current<0)return ADC_INVALID;
  if(in->current>1.8f)return OVERCURRENT;
  if(us-in->adc_us>=1000U)return ADC_STALE;
  if(g->init_adc_seen && in->adc_sequence-g->init_adc_sequence!=1U)return ADC_GAP;
  g->init_adc_sequence=in->adc_sequence;
  g->init_adc_seen=true;
  return 0;
}
void dualDebugTick(dual_control_t *c,const dual_settings_t *s,const dual_input_t in[2],uint32_t now) {
  if(!c->gui.source) return;
  if(now-c->gui.lease_at>=100U) { dualControlStop(c,s,now);return; }
  for(unsigned i=0;i<2;i++) {
    dual_debug_axis_t *g=&c->gui.axis[i];dual_axis_t *a=&c->axis[i];
    g->velocity+=.05f*((float)delta(in[i].count,g->previous_count)*(-360.0f*2000.0f/s->axis[i].counts_per_turn)-g->velocity);g->previous_count=in[i].count;
    if(g->mode==DBG_IDLE) continue;
    if(g->mode==DBG_DUTY) {
      if(a->trial.state==TRIAL_RUNNING && !a->trial.continuous && now-a->trial.at>=g->duration_ms) { stopAxis(c,i,now,TRIAL_LIMIT);continue; }
      a->output=a->duty_command;continue;
    }
    if(!in[i].magnetic_valid || now-in[i].magnetic_at>=20) { g->result=DBG_SENSOR;dualControlFault(c,DUAL_ERR_SENSOR,(uint8_t)i,now);return; }
    if(g->mode==DBG_INITIALISE || g->mode==DBG_PAUSED) {
      calibration_motion_t *m=&g->motion;
      if(c->gui.source==DBG_ATLAS) {
        uint8_t fault=initCurrentFault(g,&in[i],c->last_us);
        if(fault) {
          g->init_failure=fault;
          g->init_failure_phase=m->state;
          calibrationMotionAbort(m,2);
          g->result=DBG_RANGE;
          dualControlFault(c,DUAL_ERR_HOME,(uint8_t)i,now);
          return;
        }
      }
      if((c->tick_count&1U)==0) {
        if(m->state==3) m->settling=false;
        a->duty_command=(float)calibrationMotionTick(m,now,in[i].count,in[i].raw)*.001f;
      }
      if(m->state==9) { g->result=DBG_RANGE;stopAxis(c,i,now,TRIAL_FAULT);continue; }
      /* Old hardware spans about 760 degrees (current measured M0 about 1000).
         The observed 278-degree friction stop must never become a valid origin. */
      if(m->state>=3 && (float)delta(m->second,m->first)*360.0f/s->axis[i].counts_per_turn<600.0f) {
        g->result=DBG_RANGE;g->initialised=false;a->reference_valid=false;
        stopAxis(c,i,now,TRIAL_FAULT);continue;
      }
      if(m->paused) { a->output=0;g->mode=DBG_PAUSED;dualTrialFinish(&a->trial,now,TRIAL_STOP);continue; }
      if(g->mode==DBG_PAUSED) continue;
      if(m->state<3) { a->output=a->duty_command;continue; }
      float width=(float)delta(m->second,m->first)*TAU/s->axis[i].counts_per_turn;
      g->left=-width*.5f;g->right=width*.5f;
      a->reference_count=m->first;a->reference_angle=width*.5f;
      a->angle=a->reference_angle+(float)delta(in[i].count,a->reference_count)*a->rad_per_count;
      float limit=(float)g->angle_duty/1000.0f;
      a->output=c->gui.source==DBG_ATLAS ? steeringPosition(g,&s->steering[i],-a->angle,limit)
                                        : position(g,-a->angle,limit);
    } else if(g->mode==DBG_ANGLE) {
      if(a->trial.state==TRIAL_RUNNING && !a->trial.continuous && now-a->trial.at>=g->duration_ms) { stopAxis(c,i,now,TRIAL_LIMIT);continue; }
      float limit=(float)g->angle_duty/1000.0f;
      a->output=c->gui.source==DBG_ATLAS ? steeringPosition(g,&s->steering[i],g->target-a->angle,limit)
                                        : position(g,g->target-a->angle,limit);
    }
    float target=g->mode==DBG_INITIALISE?0:g->target;
    if(fabsf(target-a->angle)<=2*DEG && fabsf(g->velocity)<5) {
      if(!g->arriving) { g->arriving=true;g->arrived_at=now; }
      if(now-g->arrived_at>=100) {
        if(g->mode==DBG_INITIALISE) {
          g->initialised=true;a->reference_valid=true;g->motion.state=4;
          g->motion.neutral_raw=in[i].raw;g->motion.neutral_sample_count=in[i].count;
        }
        g->result=DBG_OK;
        if(!g->realtime || !a->trial.continuous)stopAxis(c,i,now,TRIAL_STOP);
      }
    } else g->arriving=false;
  }
}
