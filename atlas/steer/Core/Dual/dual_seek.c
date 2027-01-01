/* 試験用のAtlas端探索。2 kHzのAB速度から負荷をDuty相当で推定する。
   端・拘束の監視は推定値に依存させず、機構全幅を照合する。 */
#include "dual_debug_control.h"
#if DUAL_SEEK_WIDTH_DEG
#include <math.h>

/* 逆方向から取り直す軸だけ、許容全幅1回分を追加。中立復帰まで同じ累積値で監視。 */
#define SEEK_MAX_WIDTH_DEG (DUAL_SEEK_WIDTH_DEG+12.f)
#define RESEEK_TOTAL_MAX_DEG (CALIBRATION_TOTAL_MAX_DEG+SEEK_MAX_WIDTH_DEG)

static int32_t diff(int32_t a,int32_t b) {
  return (int32_t)((uint32_t)a-(uint32_t)b);
}
static float fail(calibration_motion_t *m,uint8_t reason) {
  calibrationMotionAbort(m,reason);
  return 0;
}
static float contact(dual_debug_axis_t *g,int32_t count,float scale) {
  calibration_motion_t *m=&g->motion;
  dual_seek_t *p=&g->seek;
  if(m->state==1)m->first=count;
  else m->second=count;
  if(m->state==1 && !p->retracing) {
    m->state=2;
  } else {
    int32_t width=diff(m->second,m->first);
    float degrees=width*scale;
    if(fabsf(degrees-DUAL_SEEK_WIDTH_DEG)<=12.f) {
      m->neutral=.5f*width;
      m->state=3;
    } else {
      /* 短い幅だけ、第2候補を起点に第1候補を取り直す。往復予算は戻さない。 */
      float remaining=1.5f*SEEK_MAX_WIDTH_DEG;
      if(p->retracing || degrees>=DUAL_SEEK_WIDTH_DEG ||
         !p->running || degrees<5.f ||
         m->total_travel*scale+remaining>=RESEEK_TOTAL_MAX_DEG)return fail(m,5);
      p->retracing=true;
      m->state=1;
    }
  }
  m->travel=0;
  m->origin=count;
  calibrationMotionPause(m,3);
  return 0;
}
float dualSeekTick(dual_debug_axis_t *g,const dual_input_t *in,uint32_t now,uint32_t us) {
  calibration_motion_t *m=&g->motion;
  dual_seek_t *p=&g->seek;
  uint8_t loaded=p->loaded_ticks;
  p->loaded_ticks=0;
  float scale=360.f/m->counts_per_turn;
  int32_t count=in->count;
  if(m->state<1 || m->state>3 || !in->current_valid || !isfinite(in->current) ||
     in->current<0 || in->current>1.f || us-in->adc_us>=1000U ||
     (p->sampled && in->adc_sequence-p->sequence!=1U))return fail(m,2);
  p->sampled=true;
  p->sequence=in->adc_sequence;
  if(now-m->started>=30000U)return fail(m,3);
  float step=fabsf((float)diff(count,m->count));
  if(step*scale>1.f)return fail(m,4);
  m->count=count;
  m->travel+=(uint32_t)step;
  m->total_travel+=(uint32_t)step;
  float total_max=p->retracing?RESEEK_TOTAL_MAX_DEG:CALIBRATION_TOTAL_MAX_DEG;
  if((m->state<3 && fabsf((float)diff(count,m->origin))*scale>SEEK_MAX_WIDTH_DEG) ||
     m->travel*scale>=CALIBRATION_RANGE_MAX_DEG ||
     m->total_travel*scale>=total_max)return fail(m,4);
  if(p->phase!=m->state) {
    p->phase=m->state;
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
  float rise=fabsf(speed)-fabsf(p->previous_speed);
  p->previous_speed=speed;
  if(fabsf(speed)>800.f)return fail(m,4);
  /* 3秒区間の再開で押付け時間・移動量を復活させない。 */
  if(m->paused) {
    p->start_spent=true;
    p->load=fminf(p->load,.30f-400.f/4500.f);
    return 0;
  }
  if(now-p->phase_start<100U) {
    p->progress_at=now;
    p->mark=count;
    return 0;
  }
  bool center=m->state==3;
  float error=center?(diff(count,m->first)-m->neutral)*scale:0;
  float direction=center?(error>0?1.f:-1.f):(m->state==1?1.f:-1.f);
  /* 到着判定の±2度より内側で停止する。境界の往復で判定や通電を繰り返さない。 */
  if(center) {
    if(!p->near_center && fabsf(error)<=2.f) {
      p->near_center=true;
      m->settled_at=now;
    }
    if(p->near_center && now-m->settled_at>=500U)return fail(m,5);
    if(fabsf(error)<=1.f)m->settling=true;
    else if(fabsf(error)>1.5f)m->settling=false;
  }
  if(center && m->settling) {
    p->load=0;
    p->progress_at=now;
    p->mark=count;
    return 0;
  }
  /* 往復振動で猶予を延長しない。中立では絶対誤差の減少だけを数える。 */
  float progress=center?fabsf((diff(p->mark,m->first)-m->neutral)*scale)-fabsf(error)
                       :-(float)diff(count,p->mark)*direction*scale;
  if(progress< -5.f)return fail(m,4);
  if(progress>=.5f) {
    p->mark=count;
    p->progress_at=now;
    if(fabsf((float)diff(count,m->origin))*scale>=5.f)p->running=true;
  }
  uint32_t stuck=now-p->progress_at;
  if(stuck>=(!center && p->running?40U:100U)) {
    if(center || fabsf(speed)>20.f)return fail(m,5);
    return contact(g,count,scale);
  }
  /* 公称無負荷速度4500度/秒でDutyに換算。速度不足を24 msで積算し、
     減速時は直ちに余裕を返す。停止後に積算して端を押し込まない。 */
  float v=speed*direction;
  float target=center?fminf(400.f,fmaxf(60.f,10.f*fabsf(error))):400.f;
  if(fabsf(speed)>500.f) { p->load*=.9f;return 0; }
  float base=target/4500.f;
  float delta=(target-v)/(4500.f*48.f);
  if(p->running && stuck>=8U) {
    /* 端探索では上積みを凍結。全幅確認後の中立復帰だけは、
       低速で止まったら始動時と同じ勾配で摩擦を越える。 */
    if(!center)delta=fminf(delta,0);
    else if(fabsf(speed)<20.f)delta=400.f/(4500.f*48.f);
  }
  p->load=fminf(.35f-base,fmaxf(-base,p->load+fminf(.002f,delta)));
  /* 持続する走行抵抗への補助。毎周期失効が既定で、停止や反転へ持ち越さない。 */
  float duty=base+p->load;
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
  } else if(p->running && (!center || fabsf(error)>40.f) && stuck<8U &&
            v>20.f && v<target && loaded_now) {
    if(p->start_assist) { loaded=0;p->start_assist=false; }
    p->loaded_ticks=loaded<40U?loaded+1U:40U;
  }
  return direction*duty;
}
#endif
