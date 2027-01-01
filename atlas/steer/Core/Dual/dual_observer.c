/* Passive load trace. No HAL calls, allocation, output writes or fault decisions. */
#include "dual_observer.h"
#include <math.h>
#include <string.h>

typedef struct {
  uint32_t words[OBS_RECORDS][OBS_WORDS];
  uint32_t first, ticks, total, generation, missed, sequence, adc_us, previous_us;
  uint32_t elapsed[8], sum_us;
  int32_t previous_count, step[8], sum_counts, start_count;
  int16_t duty;
  float current[8], sum_i, speed, residual, deg_count;
  unsigned cursor, valid, period, kind;
  uint8_t flags[8];
  bool active;
} trace_t;
static trace_t trace[2];

/* Independent of the decimated trace. Preserve both local ADC channels across
   dualDebugAbort, COAST and a later remote fault. Read only with outputs idle. */
static uint32_t previous_adc[2][4], fault_words[2][OBS_FAULT_WORDS];
static bool first_fault;

static void saveAdc(uint32_t dst[4],const dual_input_t *in) {
  dst[0]=in->current_raw|((uint32_t)in->current_valid<<16);
  memcpy(&dst[1],&in->current,sizeof in->current);
  dst[2]=in->adc_sequence;
  dst[3]=in->adc_us;
}

void dualObserverBeforeAcquire(const dual_input_t in[2]) {
  for(unsigned i=0;i<2;i++)saveAdc(previous_adc[i],&in[i]);
}

void dualObserverFault(const dual_control_t *c,const dual_input_t in[2],uint16_t error,uint8_t axis,uint32_t now) {
  if(first_fault)return;
  for(unsigned i=0;i<2;i++) {
    const dual_debug_axis_t *g=&c->gui.axis[i];
    uint32_t *w=fault_words[i];
    uint32_t phase=g->motion.state,detail=0;
#if DUAL_SEEK_WIDTH_DEG
    if(error==DUAL_ERR_HOME && g->seek.failure) {
      detail=g->seek.failure;
      phase=g->seek.failure_phase;
    }
#endif
    w[0]=0x464c5401U; /* FLT v1 */
    w[1]=error|((uint32_t)axis<<16)|(detail<<24);
    w[2]=c->tick_count;
    w[3]=now;
    w[4]=c->last_us;
    w[5]=phase|((uint32_t)g->motion.reason<<8)|((uint32_t)g->result<<16)|((uint32_t)c->gui.source<<24);
    w[6]=(uint32_t)in[i].count;
    w[7]=trace[i].generation;
    saveAdc(w+8,&in[i]);
    memcpy(w+12,previous_adc[i],sizeof previous_adc[i]);
  }
  first_fault=true;
}

static int16_t scaled(float x) {
  if(!isfinite(x))return INT16_MIN;
  if(x>=32767)return 32767;
  if(x<=-32767)return -32767;
  return (int16_t)(x+(x>=0?.5f:-.5f));
}
static uint32_t pair(int16_t lo,int16_t hi) {
  return (uint16_t)lo|((uint32_t)(uint16_t)hi<<16);
}
static void sample(trace_t *t,const dual_axis_t *a,const dual_input_t *in,
                   unsigned kind,unsigned phase,int16_t duty,float battery,uint32_t us,bool starting) {
  if(!kind) { t->active=false;return; }
  if(!t->active || t->kind!=kind) {
    t->generation++;t->total=t->missed=0;t->kind=kind;t->active=true;
    /* 再探索を含む12秒間を記録できるようにする。 */
    t->period=kind==DBG_INITIALISE?(DUAL_SEEK_WIDTH_DEG?24U:16U):4U;
    t->first=us;t->ticks=0;t->previous_us=us;
    t->previous_count=t->start_count=in->count;
    t->sequence=in->adc_sequence;t->adc_us=in->adc_us;
    t->deg_count=a->rad_per_count*57.29577951f;
    t->valid=0;t->duty=duty;
    return;
  }
  uint32_t dt=us-t->previous_us;
  int32_t dc=(int32_t)((uint32_t)in->count-(uint32_t)t->previous_count);
  bool ok=in->current_valid && isfinite(in->current) && in->current>=0 &&
          in->adc_sequence-t->sequence==1 && in->adc_us-t->adc_us<1000U &&
          us-in->adc_us<1000U && dt>=250U && dt<=750U &&
          dc>=-32768 && dc<=32767;
  t->previous_count=in->count;t->previous_us=us;
  t->sequence=in->adc_sequence;t->adc_us=in->adc_us;
  if(!ok) { t->valid=0;t->missed++; }
  else {
    if(!t->valid) {
      t->sum_counts=0;t->sum_us=0;t->sum_i=0;t->cursor=0;t->residual=0;
    }
    unsigned n=t->cursor;
    if(t->valid>=8) {
      t->sum_counts-=t->step[n];t->sum_us-=t->elapsed[n];t->sum_i-=t->current[n];
    }
    t->step[n]=dc;t->elapsed[n]=dt;t->current[n]=in->current;
    t->flags[n]=t->duty>0?1:(t->duty<0?2:4);
    t->sum_counts+=dc;t->sum_us+=dt;t->sum_i+=in->current;
    t->cursor=(n+1U)&7U;
    float previous=t->speed;
    if(t->valid<9)t->valid++;
    if(t->valid>=8) {
      t->speed=(float)t->sum_counts*t->deg_count*(1000000.0f/t->sum_us);
      /* Provisional magnitude model in A. Sign quality is flagged separately. */
      float seconds=dt*1e-6f;
      float dv=t->valid>8?fabsf(t->speed)-fabsf(previous):0;
      float extra=t->sum_i*.125f-(.12f+.0005f*fabsf(t->speed));
      t->residual=(.012f*t->residual+seconds*extra-.0006f*dv)/(.012f+seconds);
    }
  }
  if(++t->ticks%t->period==0) {
    uint32_t *w=t->words[t->total%OBS_RECORDS];
    unsigned flags=0;
    if(t->valid>=8)for(unsigned j=0;j<8;j++)flags|=t->flags[j];
    w[0]=us-t->first;
    w[1]=(uint32_t)in->count;
    w[2]=pair(t->duty,ok?scaled(in->current*1000):INT16_MIN);
    w[3]=t->valid>=8?pair(scaled(t->speed*10),scaled(t->residual*1000)):0x80008000U;
    w[4]=(uint16_t)scaled(battery*1000)|((uint32_t)flags<<16)|((uint32_t)starting<<19)|((phase&15U)<<20)|
          ((uint32_t)(t->valid>=8?1:0)<<24)|((t->missed&127U)<<25);
#if DUAL_SEEK_WIDTH_DEG
    /* 初期化のphaseは1〜3。上位2 bitにその時点の設定電流段を保存。 */
    if(kind==DBG_INITIALISE)
      w[4]|=(a->current_limit>1.65f?3U:a->current_limit>1.4f?2U:a->current_limit>1.1f?1U:0U)<<22;
#endif
    t->total++;
  }
  t->duty=duty;
}
void dualObserverTick(const dual_control_t *c,const dual_input_t in[2],
                      const int16_t applied[2],float battery,uint32_t us) {
  for(unsigned i=0;i<2;i++) {
    const dual_debug_axis_t *g=&c->gui.axis[i];
    unsigned mode=g->mode==DBG_PAUSED?DBG_INITIALISE:g->mode;
    if(c->gui.source!=DBG_ATLAS || (mode!=DBG_INITIALISE && mode!=DBG_ANGLE))mode=0;
    bool starting=false;
#if DUAL_SEEK_WIDTH_DEG && !DUAL_SEEK_FIXED_MA
    starting=mode==DBG_INITIALISE && !g->seek.running && g->seek.loaded_ticks>=20;
#endif
    sample(&trace[i],&c->axis[i],&in[i],mode,mode==DBG_INITIALISE?g->motion.state:0,
           applied[i],battery,us,starting);
  }
}
/* Called under the existing debug RPC lock. Read only when both axes are idle. */
bool dualObserverRead(unsigned axis,uint32_t index,uint32_t *word) {
  if(axis>=2 || trace[0].active || trace[1].active)return false;
  if(index>=OBS_FAULT_BASE) {
    if(index-OBS_FAULT_BASE>=OBS_FAULT_WORDS)return false;
    *word=first_fault?fault_words[axis][index-OBS_FAULT_BASE]:0;
    return true;
  }
  const trace_t *t=&trace[axis];
  uint32_t used=t->total<OBS_RECORDS?t->total:OBS_RECORDS;
  switch(index) {
    case 0:*word=0x4f425301U;return true;
    case 1:*word=t->generation;return true;
    case 2:*word=t->kind;return true;
    case 3:*word=t->period;return true;
    case 4:*word=t->total;return true;
    case 5:*word=used;return true;
    case 6:*word=t->missed;return true;
    case 7:*word=t->first;return true;
    case 8:*word=(uint32_t)t->start_count;return true;
    case 9:memcpy(word,&t->deg_count,4);return true;
    default:break;
  }
  if(index<OBS_HEAD || index-OBS_HEAD>=used*OBS_WORDS)return false;
  index-=OBS_HEAD;
  *word=t->words[(t->total-used+index/OBS_WORDS)%OBS_RECORDS][index%OBS_WORDS];
  return true;
}
