/* 校正用の両端・中立探索とLUT往復。分割試験は予算を保持し明示再開する。1 ms周期。 */
#include "calibration_motion.h"
#include <math.h>
#include <string.h>
static int32_t delta(int32_t a, int32_t b) { return (int32_t)((uint32_t)a-(uint32_t)b); }
static uint32_t distance(int32_t a, int32_t b) { int32_t d=delta(a,b); return d<0?0U-(uint32_t)d:(uint32_t)d; }
bool calibrationMotionInProgress(const calibration_motion_t *c) { return (c->state>=1 && c->state<=3)||(c->state>=5 && c->state<=7); }
bool calibrationMotionActive(const calibration_motion_t *c) { return calibrationMotionInProgress(c) && !c->paused; }
void calibrationMotionPause(calibration_motion_t *c, uint8_t reason) {
  if(c->segmented && calibrationMotionInProgress(c)) { c->paused=true; c->pause_reason=reason; }
}
bool calibrationMotionResume(calibration_motion_t *c,uint32_t now) {
  if(!c->segmented || !c->paused || !calibrationMotionInProgress(c)) return false;
  c->paused=false; c->pause_reason=0; c->last_tick=c->window_at=c->phase_at=now;
  c->previous=c->count; c->stalled=0; c->settling=false;
  return true;
}
void calibrationMotionAbort(calibration_motion_t *c, uint8_t reason) { c->state=9; c->reason=reason; }
static void phase(calibration_motion_t *c,uint8_t state,uint32_t now,int32_t count) {
  c->state=state; c->phase_at=c->window_at=now; c->origin=c->previous=count; c->travel=0; c->travel_limit=(uint32_t)(c->counts_per_turn*(CALIBRATION_RANGE_MAX_DEG/360.0f)); c->phase_ms=0; c->stalled=0; c->settling=false;
}
bool calibrationMotionStart(calibration_motion_t *c,bool lut,uint32_t now,int32_t count,float counts_per_turn) {
  if(calibrationMotionInProgress(c)||!isfinite(counts_per_turn)||counts_per_turn<300000.0f) return false;
  if(lut) { if(c->state!=4) return false; phase(c,5,now,count); }
  else { memset(c,0,sizeof(*c)); c->counts_per_turn=counts_per_turn; phase(c,1,now,count); }
  c->active_ms=c->total_travel=0;
  c->started=c->last_tick=now; c->duty_limit=200; c->count=count; return true;
}
int32_t calibrationMotionTick(calibration_motion_t *c,uint32_t now,int32_t count,uint16_t raw) {
  if(!calibrationMotionInProgress(c)) { c->count=count; return 0; }
  uint32_t moved=distance(count,c->count), dt=now-c->last_tick;
  c->last_tick=now;
  c->travel+=moved; c->total_travel+=moved;
  if(!c->paused) { c->active_ms+=dt; c->phase_ms+=dt; }
  c->count=count;
  if((c->segmented?c->active_ms:now-c->started)>=120000U||(c->segmented?c->phase_ms:now-c->phase_at)>=30000U) { calibrationMotionAbort(c,3); return 0; }
  if(c->travel>=(c->segmented?c->travel_limit:(uint32_t)(c->counts_per_turn*(1300.0f/360.0f))) || (c->segmented && c->total_travel>=(uint32_t)(c->counts_per_turn*(CALIBRATION_TOTAL_MAX_DEG/360.0f)))) { calibrationMotionAbort(c,4); return 0; }
  if(c->paused) return 0;
  if(c->state<=2) {
    if(now-c->phase_at<100U) return 0;
    if(now-c->window_at>=100U) {
      c->stalled=(now-c->phase_at>=600U && distance(count,c->previous)<=500U)?c->stalled+1:0;
      c->previous=count; c->window_at=now;
      if(c->stalled>=3U) {
        if(c->state==1) { c->first=count; phase(c,2,now,count); }
        else {
          c->second=count;
          int32_t width=delta(c->second,c->first);
          if(width<=(int32_t)(c->counts_per_turn*(40.0f/360.0f))) { calibrationMotionAbort(c,5); return 0; }
          c->neutral=(float)width*0.5f; phase(c,3,now,count);
        }
        calibrationMotionPause(c,3);
        return 0;
      }
    }
    return c->state==1?c->duty_limit:-(int32_t)c->duty_limit;
  }
  float margin=c->counts_per_turn*(10.0f/360.0f);
  float target=c->state==3?c->neutral:(c->state==6?(float)delta(c->second,c->first)-margin:margin);
  float error=target-(float)delta(count,c->first);
  /* Arrival is directional: coast when crossing the target, never oscillate. */
  bool arrived=c->state==6?error<=0.0f:error>=0.0f;
  if(c->state==3) arrived=error>=-250.0f;
  if(c->settling||arrived) {
    if(!c->settling) { c->settling=true; c->settled_at=now; }
    if(now-c->settled_at<100U) return 0;
    if(c->state==3) { c->neutral_raw=raw; c->neutral_sample_count=count; c->state=4; }
    else if(c->state==7) c->state=8;
    else { phase(c,c->state+1,now,count); calibrationMotionPause(c,3); }
    return 0;
  }
  return error>0.0f?-(int32_t)c->duty_limit:c->duty_limit;
}
