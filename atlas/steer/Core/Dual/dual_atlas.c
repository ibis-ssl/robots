/* 2軸8 byteの指令・期限・状態通知。現行端探索/AB位置制御を再利用し、通信停止では基準を保持する。 */
#include "dual_atlas.h"
#include "dual_build_config.h"
#include "dual_debug_control.h"
#include <math.h>
#include <string.h>
#define TAU 6.28318530718f
#define DEG 0.01745329252f
enum { ATLAS_INIT_CURRENT_MA = 1500, ATLAS_INIT_DUTY_PERMILLE = 300 };
static int16_t get16(const uint8_t *p) { return (int16_t)((uint16_t)p[0]|((uint16_t)p[1]<<8)); }
static void put16(uint8_t *p,uint16_t v) { p[0]=(uint8_t)v;p[1]=(uint8_t)(v>>8); }
static uint16_t angle16(float v) {
  if(!isfinite(v) || v< -32.767f || v>32.767f) return 0x8000U;
  return (uint16_t)(int16_t)lroundf(v*1000.0f);
}
static bool configured(const dual_settings_t *s) { return s->board_id<=1; }
static void stop(dual_control_t *c,unsigned i,uint32_t now) {
  dual_debug_axis_t *g=&c->gui.axis[i];dual_axis_t *v=&c->axis[i];
  if(g->mode==DBG_INITIALISE || g->mode==DBG_PAUSED) {
    calibrationMotionAbort(&g->motion,1);g->initialised=false;v->reference_valid=false;
    v->current_limit=DUAL_DEFAULT_CURRENT_A;
  }
  g->mode=DBG_IDLE;g->realtime=false;g->arriving=false;g->steering_integral=0;
  v->output=v->integral=0;v->duty_valid=v->angle_valid=false;v->home_phase=0;
  v->mode=AXIS_IDLE;dualTrialFinish(&v->trial,now,TRIAL_STOP);
}
static void bind(dual_control_t *c,uint32_t now) {
  c->gui.source=DBG_ATLAS;c->gui.token=1;c->gui.lease_at=now;
  for(unsigned i=0;i<2;i++) {
    dual_debug_axis_t *g=&c->gui.axis[i];
    if(!g->init_duty) { g->init_duty=ATLAS_INIT_DUTY_PERMILLE;g->angle_duty=1000;g->init_current_ma=ATLAS_INIT_CURRENT_MA;g->current_ma=1000; }
    c->axis[i].trial.allow_continuous=true;
  }
}
void dualAtlasInit(dual_atlas_t *a) { memset(a,0,sizeof *a); }
bool dualAtlasReceive(dual_atlas_t *a,dual_control_t *c,const dual_settings_t *s,
 const dual_input_t in[2],uint16_t id,const uint8_t *data,unsigned length,uint32_t at,uint32_t now) {
  if(id==0 && length==8) {
    if(!c->error) { a->remote_error=true;dualControlFault(c,DUAL_ERR_REMOTE,255,now); }
    return true;
  }
  if(a->jog_override || !configured(s) || c->error || c->mode==DUAL_UPDATING) return false;
  unsigned first=s->board_id*2;
  if(id==0x350U+first && length==2 && now-at<ATLAS_CONTROL_MS) {
    if(data[0]>ATLAS_INITIALIZE || data[1]>ATLAS_INITIALIZE) return false;
    bind(c,now);
    for(unsigned i=0;i<2;i++) {
      if(a->axis[i].request!=data[i]) {
        stop(c,i,now);a->axis[i].command_valid=false;a->axis[i].init_consumed=false;
      }
      a->axis[i].request=data[i];
    }
    a->control_at=at;a->control_valid=true;return true;
  }
  unsigned mode=id==0x120U+first?ATLAS_ANGLE:id==0x130U+first?ATLAS_DUTY:0;
  if(!mode || length!=8 || now-at>=ATLAS_COMMAND_MS || !a->control_valid || now-a->control_at>=ATLAS_CONTROL_MS) return false;
  /* 先に両軸を検証する。無効な片軸があれば上限・目標・鮮度を一切更新しない。 */
  for(unsigned i=0;i<2;i++) {
    const uint8_t *p=data+i*4;int16_t target=get16(p);
    if(target==INT16_MIN || p[2]>200 || p[3]>(mode==ATLAS_ANGLE?200:160) || (mode==ATLAS_DUTY && (target< -8000 || target>8000))) return false;
    if(!p[2] || !p[3] || a->axis[i].request==ATLAS_COAST) continue;
    if(a->axis[i].request!=mode) return false;
    if(mode==ATLAS_ANGLE) {
      const dual_debug_axis_t *g=&c->gui.axis[i];float target_rad=(float)target*.001f;
      if(!g->initialised || target_rad<g->left+30*DEG || target_rad>g->right-30*DEG) return false;
    }
  }
  bind(c,now);
  for(unsigned i=0;i<2;i++) {
    const uint8_t *p=data+i*4;dual_debug_axis_t *g=&c->gui.axis[i];dual_axis_t *v=&c->axis[i];
    v->current_limit=(float)p[2]*.01f;
    g->current_ma=(uint16_t)p[2]*10;g->angle_duty=(uint16_t)p[3]*5;
    if(!p[2] || !p[3] || a->axis[i].request==ATLAS_COAST) { stop(c,i,now);a->axis[i].command_valid=false;continue; }
    (void)dualTrialPoll(&v->trial,now);
    if(!dualTrialAdmitted(&v->trial,now)) (void)dualTrialArm(&v->trial,now);
    v->trial.continuous=true;g->realtime=true;g->duration_ms=0;g->arriving=false;
    if(mode==ATLAS_DUTY) {
      float duty=(float)get16(p)*.0001f,limit=(float)p[3]*.005f;
      v->duty_command=fmaxf(-limit,fminf(duty,limit));g->mode=DBG_DUTY;v->mode=AXIS_DUTY;
    } else {
      float target=(float)get16(p)*.001f;
      if(g->mode!=DBG_ANGLE || g->target!=target) g->steering_integral=0;
      g->target=target;g->mode=DBG_ANGLE;v->mode=AXIS_ANGLE;
    }
    a->axis[i].command_at=at;a->axis[i].command_valid=true;
  }
  (void)in;return true;
}
/* ボタン操作への切替時に古いCAN要求を破棄する。SPIの連続角と確定済みの基準は維持する。 */
static void cancelCommands(dual_atlas_t *a,dual_control_t *c,uint32_t now) {
  a->control_valid=false;
  for(unsigned i=0;i<2;i++) {
    stop(c,i,now);
    a->axis[i].request=ATLAS_COAST;
    a->axis[i].command_valid=false;
    a->axis[i].init_consumed=false;
  }
}
void dualAtlasBusOff(dual_atlas_t *a,dual_control_t *c,uint32_t now) {
  if(!a->jog_override && a->control_valid) cancelCommands(a,c,now);
}
static void startJog(dual_control_t *c,uint8_t keys,uint32_t now) {
  if(DUAL_NO_MOTOR_TEST || c->mode!=DUAL_NORMAL) return;
  for(unsigned i=0;i<2;i++) {
    dual_axis_t *v=&c->axis[i];
    dual_debug_axis_t *g=&c->gui.axis[i];
    if(!dualTrialArm(&v->trial,now)) {
      for(unsigned j=0;j<2;j++) stop(c,j,now);
      return;
    }
    v->current_limit=DUAL_DEFAULT_CURRENT_A;
    v->duty_command=keys==1 ? .2f : -.2f;
    v->mode=AXIS_DUTY;
    v->trial.continuous=true;
    g->current_ma=(uint16_t)(v->current_limit*1000.0f);
    g->mode=DBG_DUTY;
    g->realtime=true;
  }
}
static bool jogTick(dual_atlas_t *a,dual_control_t *c,uint8_t switches,uint32_t now) {
  enum { STABLE_TICKS=80 }; /* 40 ms。解放と同時押しによる停止は待たない。 */
  uint8_t keys=(switches>>2)&3U;
  if(keys!=a->jog_candidate) {
    if(a->jog_override) cancelCommands(a,c,now);
    a->jog_candidate=keys;
    a->jog_count=0;
  }
  if(a->jog_count<STABLE_TICKS) a->jog_count++;
  if(!keys && a->jog_count==STABLE_TICKS) {
    a->jog_ready=true;
    a->jog_override=false;
  } else if(a->jog_ready && keys && (keys==3 || a->jog_count==STABLE_TICKS)) {
    a->jog_ready=false;
    a->jog_override=true;
    cancelCommands(a,c,now);
    if(keys!=3) startJog(c,keys,now);
  }
  return a->jog_override;
}
void dualAtlasBeforeTick(dual_atlas_t *a,dual_control_t *c,const dual_settings_t *s,const dual_input_t in[2],uint32_t now,uint8_t switches) {
  if(!configured(s) || c->error || c->mode==DUAL_UPDATING) return;
  bind(c,now);
  if(jogTick(a,c,switches,now)) return;
  if(!a->control_valid || now-a->control_at>=ATLAS_CONTROL_MS) {
    a->control_valid=false;
    for(unsigned i=0;i<2;i++) { stop(c,i,now);a->axis[i].command_valid=false; }
    return;
  }
  for(unsigned i=0;i<2;i++) {
    dual_atlas_axis_t *v=&a->axis[i];dual_debug_axis_t *g=&c->gui.axis[i];
    if(v->request==ATLAS_INITIALIZE) {
      if(!v->init_consumed) {
        v->init_consumed=true;uint32_t reply;
        /* 通常指令の上限0や以前の角度上限を、独立した初期化へ持ち込まない。 */
        g->init_duty=ATLAS_INIT_DUTY_PERMILLE;g->angle_duty=ATLAS_INIT_DUTY_PERMILLE;
        g->init_current_ma=ATLAS_INIT_CURRENT_MA;
        (void)dualTrialPoll(&c->axis[i].trial,now);
        (void)dualDebugCommand(c,s,in,DBG_ATLAS,1,DBG_INIT,i,0,now,&reply);
      } else if(g->mode==DBG_PAUSED) {
        /* 各区間の既存3秒枠と探索距離上限を維持し、通常CANでは次区間へ自動継続する。 */
        uint32_t reply;(void)dualDebugCommand(c,s,in,DBG_ATLAS,1,DBG_RESUME,i,0,now,&reply);
      }
      continue;
    }
    if(v->request==ATLAS_COAST || !v->command_valid || now-v->command_at>=ATLAS_COMMAND_MS) {
      stop(c,i,now);v->command_valid=false;
    }
  }
}
void dualAtlasAfterTick(dual_atlas_t *a,dual_control_t *c,const dual_input_t in[2],uint32_t now) {
  for(unsigned i=0;i<2;i++) {
    dual_atlas_axis_t *v=&a->axis[i];dual_debug_axis_t *g=&c->gui.axis[i];
    /* 停止・反転待ち中に校正用の指定を残さない。出力確定後、DAC反映前に選択する。 */
    if(c->gui.source==DBG_ATLAS && (g->mode==DBG_INITIALISE || g->mode==DBG_PAUSED))
      c->axis[i].current_limit=c->axis[i].output!=0.f ? ATLAS_INIT_CURRENT_MA*.001f : DUAL_DEFAULT_CURRENT_A;
    if(in[i].magnetic_valid && now-in[i].magnetic_at<20 && isfinite(in[i].magnetic)) {
      if(!v->spi_seen) { v->spi_continuous=in[i].magnetic;v->spi_seen=true; }
      else {
        float d=in[i].magnetic-v->spi_previous;
        if(d>TAU*.5f) d-=TAU;else if(d< -TAU*.5f) d+=TAU;
        v->spi_continuous+=d;
      }
      v->spi_previous=in[i].magnetic;
      if(g->initialised && !v->initial_seen) { v->initial_angle=v->spi_continuous;v->initial_seen=true; }
    }
    if(!g->initialised) v->initial_seen=false;
    if(c->gui.source==DBG_ATLAS && g->result && !c->error) dualControlFault(c,DUAL_ERR_HOME,(uint8_t)i,now);
  }
}
uint8_t dualAtlasState(const dual_atlas_t *a,const dual_control_t *c,unsigned i) {
  if(c->error || c->mode==DUAL_FAULT) return 6;
  unsigned mode=c->gui.axis[i].mode;
  if(mode==DBG_INITIALISE || mode==DBG_PAUSED) return 2;
  if(mode==DBG_ANGLE) return 4;
  if(mode==DBG_DUTY) return 5;
  return a->axis[i].initial_seen?3:1;
}
void dualAtlasFeedback(const dual_atlas_t *a,const dual_control_t *c,const dual_input_t in[2],uint32_t now,uint8_t data[8]) {
  for(unsigned i=0;i<2;i++) {
    const dual_atlas_axis_t *v=&a->axis[i];
    bool valid=v->initial_seen && c->gui.axis[i].initialised && in[i].magnetic_valid && now-in[i].magnetic_at<20;
    put16(data+4*i,valid?angle16(v->spi_continuous-v->initial_angle):0x8000U);
    float current=in[i].current;
    put16(data+4*i+2,in[i].current_valid && now-in[i].adc_at<2 && isfinite(current) && current>=0 && current<=65.534f?(uint16_t)lroundf(current*1000):0xffffU);
  }
}
void dualAtlasTemperature(const dual_input_t in[2],float battery,uint8_t data[6]) {
  for(unsigned i=0;i<2;i++) {
    float t=in[i].temperature;
    put16(data+2*i,isfinite(t) && t>= -3276.7f && t<=3276.7f?(uint16_t)(int16_t)lroundf(t*10):0x8000U);
  }
  put16(data+4,isfinite(battery) && battery>=0 && battery<=65.534f?(uint16_t)lroundf(battery*1000):0xffffU);
}
void dualAtlasCalibration(const dual_atlas_t *a,const dual_control_t *c,const dual_settings_t *s,uint8_t data[8]) {
  for(unsigned i=0;i<2;i++) {
    uint16_t angle=0x8000U;
    if(a->axis[i].initial_seen) {
      /* 通知はSPIの1回転内の位相。帰還の差分には連続角の原点を使う。 */
      float phase=fmodf(a->axis[i].initial_angle,TAU);
      if(phase>=TAU*.5f) phase-=TAU;
      if(phase< -TAU*.5f) phase+=TAU;
      angle=angle16(phase);
    }
    put16(data+4*i,angle);
    data[4*i+2]=(angle!=0x8000U?1:0)|(s->axis[i].calibrated?2:0);
    data[4*i+3]=dualAtlasState(a,c,i);
  }
}
