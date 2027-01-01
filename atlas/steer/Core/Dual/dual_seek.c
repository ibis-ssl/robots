/* 試験用のAtlas端探索。2 kHzのAB速度から負荷をDuty相当で推定する。
   端・拘束の監視は推定値に依存させず、機構全幅を照合する。 */
#include "dual_debug_control.h"
#if DUAL_SEEK_WIDTH_DEG
#include <math.h>

/* 逆方向から取り直す軸だけ、許容全幅1回分を追加。中立復帰まで同じ累積値で監視。 */
#define SEEK_MAX_WIDTH_DEG (DUAL_SEEK_WIDTH_DEG+12.f)
#define RESEEK_TOTAL_MAX_DEG (CALIBRATION_TOTAL_MAX_DEG+SEEK_MAX_WIDTH_DEG)
#define BACKOFF_DEG 24.f

static int32_t diff(int32_t a,int32_t b) {
  return (int32_t)((uint32_t)a-(uint32_t)b);
}
static float fail(dual_debug_axis_t *g,uint8_t reason,uint8_t detail) {
  g->seek.failure=detail;
  g->seek.failure_phase=g->motion.state;
  calibrationMotionAbort(&g->motion,reason);
  return 0;
}
static float changePhase(calibration_motion_t *m,uint8_t phase,int32_t count) {
  m->state=phase;
  m->travel=0;
  m->origin=count;
  calibrationMotionPause(m,3);
  return 0;
}
static float contact(dual_debug_axis_t *g,int32_t count,float scale) {
  calibration_motion_t *m=&g->motion;
  dual_seek_t *p=&g->seek;
  /* ABは第1方向で減少する。既に通過した場所での停止を端にしない。 */
  float ahead=(m->state==1?diff(count,p->min_count):diff(p->max_count,count))*scale;
  float behind=(m->state==1?diff(p->max_count,count):diff(count,p->min_count))*scale;
  if(p->resume_phase)return fail(g,5,SEEK_BACKOFF_STALL);
  if(ahead>2.f) {
    /* 通過実績のある区間でだけ助走を取り直す。各方向1回。 */
    uint8_t bit=1U<<(m->state-1U);
    if(ahead<=12.f || behind<2*BACKOFF_DEG)return fail(g,5,SEEK_INTERIOR);
    if(p->backed&bit)return fail(g,5,SEEK_RETRY_USED);
    if(m->total_travel*scale+2*BACKOFF_DEG+1.5f*SEEK_MAX_WIDTH_DEG-behind>=RESEEK_TOTAL_MAX_DEG)
      return fail(g,5,SEEK_BUDGET);
    p->backed|=bit;
    p->resume_phase=m->state;
    p->retracing=true;
    return changePhase(m,3U-m->state,count);
  }
  if(m->state==1)m->first=count;
  else m->second=count;
  if(++p->contacts==1)return changePhase(m,2,count);
  int32_t width=diff(m->second,m->first);
  float degrees=width*scale;
  if(fabsf(degrees-DUAL_SEEK_WIDTH_DEG)<=12.f) {
    m->neutral=.5f*width;
    return changePhase(m,3,count);
  }
  /* 片側が実端とは限らない。幅不足なら第1、第2の順で各1回取り直す。 */
  if(p->contacts>=4)return fail(g,5,SEEK_CONTACT_LIMIT);
  if(degrees>=DUAL_SEEK_WIDTH_DEG)return fail(g,5,SEEK_WIDTH);
  if(!p->running || degrees<5.f)return fail(g,5,SEEK_NO_PROGRESS);
  if(m->total_travel*scale+1.5f*SEEK_MAX_WIDTH_DEG>=RESEEK_TOTAL_MAX_DEG)return fail(g,5,SEEK_BUDGET);
  p->retracing=true;
  return changePhase(m,3U-m->state,count);
}
float dualSeekTick(dual_debug_axis_t *g,const dual_input_t *in,uint32_t now,uint32_t us) {
  calibration_motion_t *m=&g->motion;
  dual_seek_t *p=&g->seek;
  p->position_active=false;
#if !DUAL_SEEK_FIXED_MA
  uint8_t loaded=p->loaded_ticks;
  p->loaded_ticks=0;
#endif
  float scale=360.f/m->counts_per_turn;
  int32_t count=in->count;
  if(m->state<1 || m->state>3)return fail(g,2,SEEK_BAD_PHASE);
  if(!in->current_valid || !isfinite(in->current) || in->current<0)return fail(g,2,SEEK_ADC_INVALID);
  /* 設定電流とは独立に、丸め前のADC電流で毎周期判定する。 */
  if(in->current>DUAL_SEEK_TRIP_MA/1000.f)return fail(g,2,SEEK_OVERCURRENT);
  if(us-in->adc_us>=1000U)return fail(g,2,SEEK_ADC_STALE);
  if(p->sampled && in->adc_sequence-p->sequence!=1U)return fail(g,2,SEEK_ADC_GAP);
  if(!p->sampled)p->min_count=p->max_count=m->origin;
  p->sampled=true;
  p->sequence=in->adc_sequence;
  if(now-m->started>=30000U)return fail(g,3,SEEK_TIMEOUT);
  float step=fabsf((float)diff(count,m->count));
  if(step*scale>1.f)return fail(g,4,SEEK_AB_STEP);
  m->count=count;
  m->travel+=(uint32_t)step;
  m->total_travel+=(uint32_t)step;
  if(diff(count,p->min_count)<0)p->min_count=count;
  if(diff(count,p->max_count)>0)p->max_count=count;
  float total_max=p->retracing?RESEEK_TOTAL_MAX_DEG:CALIBRATION_TOTAL_MAX_DEG;
  if(diff(p->max_count,p->min_count)*scale>SEEK_MAX_WIDTH_DEG)return fail(g,4,SEEK_SPAN);
  if(m->travel*scale>=CALIBRATION_RANGE_MAX_DEG)return fail(g,4,SEEK_TRAVEL);
  if(m->total_travel*scale>=total_max)return fail(g,4,SEEK_TOTAL);
  if(p->phase!=m->state) {
    p->phase=m->state;
    g->steering_integral=0;
    m->settling=false;
    p->phase_start=now;
    p->running=false;
    p->start_assist=p->start_spent=false;
    p->mark=count;
    p->load=0;
    for(unsigned j=0;j<4;j++)p->previous[j]=count;
  }
  float speed=-(float)diff(count,p->previous[p->index])*scale*500.f;
  p->previous[p->index]=count;
  p->index=(p->index+1U)&3U;
#if !DUAL_SEEK_FIXED_MA
  float rise=fabsf(speed)-fabsf(p->previous_speed);
  p->previous_speed=speed;
#endif
  if(fabsf(speed)>800.f)return fail(g,4,SEEK_OVERSPEED);
  /* 3秒区間の再開で押付け時間・移動量を復活させない。 */
  if(m->paused) {
    p->start_spent=true;
    p->load=fminf(p->load,.30f-400.f/4500.f);
    return 0;
  }
  if(now-p->phase_start<100U) {
    if(m->state==3)p->center_target=(m->neutral-diff(count,m->first))*scale;
    p->progress_at=now;
    p->mark=count;
    return 0;
  }
  bool center=m->state==3;
  if(p->resume_phase && (m->state==1?-1.f:1.f)*diff(count,m->origin)*scale>=BACKOFF_DEG) {
    uint8_t resume=p->resume_phase;
    p->resume_phase=0;
    return changePhase(m,resume,count);
  }
  float error=center?(diff(count,m->first)-m->neutral)*scale:0;
  float direction=center?(error>0?1.f:-1.f):(m->state==1?1.f:-1.f);
  /* ±2度は整定の判定だけに使う。境界を跨いでも通常の位置制御を続ける。 */
  if(center) {
    if(!p->near_center && fabsf(error)<=2.f) {
      p->near_center=true;
      m->settled_at=now;
    }
    if(p->near_center && now-m->settled_at>=500U)return fail(g,5,SEEK_SETTLING);
    m->settling=fabsf(error)<=2.f;
  }
  if(center && m->settling) {
    p->progress_at=now;
    p->mark=count;
  }
  /* 往復振動で猶予を延長しない。中立では絶対誤差の減少だけを数える。 */
  float progress=center?fabsf((diff(p->mark,m->first)-m->neutral)*scale)-fabsf(error)
                       :-(float)diff(count,p->mark)*direction*scale;
  if(progress< -5.f)return fail(g,4,SEEK_REVERSE);
  if(progress>=.5f) {
    p->mark=count;
    p->progress_at=now;
    if(fabsf((float)diff(count,m->origin))*scale>=5.f)p->running=true;
  }
  uint32_t stuck=now-p->progress_at;
  /* 中立復帰中も通過済みの負荷点で止まり得る。確定済みの両端を保持し、
     端と中立の両方から離れている場合だけ1回、元の端側に戻して再進入。 */
  if(center && p->running && stuck>=40U && !p->near_center && !(p->backed&4U) &&
     fabsf(speed)<=20.f && fabsf(error)>40.f &&
     m->neutral*scale-fabsf(error)>=2*BACKOFF_DEG &&
     m->total_travel*scale+fabsf(error)+2*BACKOFF_DEG<RESEEK_TOTAL_MAX_DEG) {
    p->backed|=4U;
    p->resume_phase=3;
    p->retracing=true;
    return changePhase(m,error>0?2:1,count);
  }
  if(stuck>=(!center && p->running?40U:100U)) {
    if(center || fabsf(speed)>20.f)return fail(g,5,center?SEEK_CENTER_STALL:SEEK_MOVING_STALL);
    return contact(g,count,scale);
  }
  if(center) {
    /* 通常位置制御への指令を400度/秒で中立まで送る。 */
    if(fabsf(speed)>500.f) { g->steering_integral=0;return 0; }
    if(m->settling) {
      /* 静摩擦対策の先行量を滑らかに解消。中立を越えて押し続けない。 */
      p->center_target=direction*fmaxf(0.f,fminf(direction*p->center_target-.05f,fabsf(error)));
    } else if(p->center_target*error<0)
      p->center_target-=copysignf(fminf(.2f,fabsf(p->center_target)),p->center_target);
    /* Ki=0でも静摩擦で止まった場合に限り、指令を100度/秒、最大5度先行。
       位置制御のゲイン・不感帯・最小Dutyは通常と同じ。 */
    else if(fabsf(error)<8.f && fabsf(speed)<20.f && stuck>=8U)
      p->center_target=direction*fminf(5.f,fabsf(p->center_target)+.05f);
    p->center_error=p->center_target+error;
    p->position_active=true;
    return 0;
  }
  /* 公称無負荷速度4500度/秒でDutyに換算。速度不足を24 msで積算し、
     減速時は直ちに余裕を返す。停止後に積算して端を押し込まない。 */
  float v=speed*direction;
  float target=p->resume_phase?200.f:400.f;
  if(fabsf(speed)>500.f) { p->load*=.9f;return 0; }
  float base=target/4500.f;
  float delta=(target-v)/(4500.f*48.f);
  if(p->running && stuck>=8U)delta=fminf(delta,0);
  p->load=fminf(.35f-base,fmaxf(-base,p->load+fminf(.002f,delta)));
  /* 持続する走行抵抗への補助。毎周期失効が既定で、停止や反転へ持ち越さない。 */
  float duty=base+p->load;
#if !DUAL_SEEK_FIXED_MA
  bool loaded_now=duty>=.22f && in->current>=.3f && rise<15.f;
  if(!p->running && !p->start_spent && now-p->phase_start<200U) {
    /* 各方向の始動だけに使える単発の40 ms。動き出し・逆行・除荷で終了。 */
    if(loaded_now && v>=-5.f && v<100.f) {
      if(!p->start_assist) {
        p->start_assist=true;
        p->start_assist_at=now;
      }
      if(now-p->start_assist_at<40U)p->loaded_ticks=loaded<40U?loaded+1U:40U;
      else p->start_spent=true;
    } else if(p->start_assist)p->start_spent=true;
  } else if(p->running && stuck<8U &&
            v>20.f && v<target && loaded_now) {
    if(p->start_assist) { loaded=0;p->start_assist=false; }
    p->loaded_ticks=loaded<40U?loaded+1U:40U;
  }
#endif
  return direction*duty;
}
#endif
