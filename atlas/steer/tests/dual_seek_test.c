/* 2 kHzで実際のCAN受理・端探索・時間枠を通す。摩擦と慣性は合成入力。 */
#include "dual_atlas.h"
#include "dual_debug_control.h"
#include "dual_observer.h"
#include <assert.h>
#define SEEK_MAX_A (DUAL_SEEK_FIXED_MA==1800 ? 1.8f : 1.5f)
#include <math.h>
#include <stdio.h>

enum { NORMAL, JAM, REVERSE, DROPOUT, OVERCURRENT, STALE, RELEASE, OFF, OBSTACLE, WIDTH, DIRECTIONAL, CENTER_JAM, SLIP, OLD_ADC, OVERSPEED, SPI_LOSS, WEAK, BREAKAWAY, EDGE, STATIC_LOAD, FALSE_FIRST, DOUBLE_STOP, RETRY_OK, RETRY_BLOCKED };
static float peak, seconds;
enum { BOTH_SHORT=RETRY_BLOCKED+1, SECOND_SHORT, G1_RETURN, G1_PERSIST, BOTH_INTERIOR, BACK_JAM, BACK_OFFLINE, G1_CENTER, G1_CENTER_JAM, CENTER_FROM_HIGH };
static bool saw_high, saw_mid, saw_position, saw_trim;
static int simulate(float stroke,float start,float gain,float drag,float lag,unsigned fault,double first_travel) {
  dual_settings_t s;
  dualSettingsDefaults(&s);
  s.board_id=0;
  dual_control_t c;
  dualControlInit(&c,&s,0);
  dual_atlas_t a;
  dualAtlasInit(&a);
  dual_input_t in[2]={0};
  double x=start,v=0;
  double candidate=start+first_travel;
  bool center_hit=false, center_released=false;
  bool interrupted=false, retraced=false, started_high=false, backed=false;
  bool returned=false, reached_low=false, crossed=false, second_hit=false, released=false;
  unsigned start_ticks=0, high_ticks=0, last_phase=0;
  unsigned blocked=0, max_blocked=0,wake=0;
  uint8_t request[2]={ATLAS_INITIALIZE,ATLAS_COAST};
  for(unsigned k=0;k<61000;k++) {
    uint32_t now=k/2;
    for(unsigned i=0;i<2;i++) {
      in[i].magnetic_at=now;
      in[i].magnetic_valid=true;
      in[i].current_valid=true;
      in[i].current=.4f;
      in[i].adc_sequence=k;
      in[i].adc_us=k*500;
    }
    in[0].count=(int32_t)lround(-x*s.axis[0].counts_per_turn/360.);
    /* ±2度の境界を数count往復するG1を再現する。 */
    if(fault==EDGE && c.gui.axis[0].motion.state==3 && !interrupted && x>=-2.1) {
      double center=c.gui.axis[0].motion.first+c.gui.axis[0].motion.neutral;
      x=-center*360./s.axis[0].counts_per_turn-2.;
      v=0;
      interrupted=true;
    }
    if(fault==EDGE && interrupted)
      in[0].count=(int32_t)lround(-x*s.axis[0].counts_per_turn/360.)+(k%32<16?2:-2);
    if(k==500 && fault==SPI_LOSS)in[0].magnetic_valid=false;
    if(k==500 && fault==SLIP)in[0].count+=5000;
    if(k==500 && fault==OVERSPEED)in[0].count-=1000;
    if(k==500 && fault==OLD_ADC)in[0].adc_us-=1500;
    if(k==500 && fault==DROPOUT)in[0].adc_sequence++;
    if(k==500 && fault==OVERCURRENT)in[0].current=DUAL_SEEK_TRIP_MA/1000.f+.1f;
    if(k==500 && fault==OFF)request[0]=ATLAS_COAST;
    if((k%100)==0 && (fault!=STALE || k<500))
      assert(dualAtlasReceive(&a,&c,&s,in,0x350,request,2,now,now));
    dualAtlasBeforeTick(&a,&c,&s,in,now,0);
    dualControlTick(&c,&s,in,now,k*500);
    dualAtlasAfterTick(&a,&c,in,now);
    float duty=c.axis[0].output;
    float limit=c.axis[0].current_limit;
    assert(fabsf(duty)<=.35001f && limit<=SEEK_MAX_A && !c.axis[1].output);
    dual_debug_axis_t *axis=&c.gui.axis[0];
    if(axis->seek.position_active && !axis->initialised) {
      assert(axis->motion.state==3 && !axis->motion.paused);
      saw_position=true;
      if(axis->seek.center_target*x<0) {
        assert(fabsf(axis->seek.center_target)<=5.f);
        saw_trim=true;
      }
    }
    retraced|=axis->seek.retracing;
    backed|=axis->seek.resume_phase!=0;
    if(fault==BACK_OFFLINE && backed)request[0]=ATLAS_COAST;
    assert(axis->seek.contacts<=4);
    if(last_phase!=axis->motion.state) { last_phase=axis->motion.state;start_ticks=high_ticks=0; }
    if(DUAL_SEEK_FIXED_MA) {
      if(limit!=(duty!=0.f?SEEK_MAX_A:DUAL_DEFAULT_CURRENT_A))printf("fault %d tick %u err %d limit %.2f duty %.3f mode %u\n",fault,k,c.error,limit,duty,axis->mode);
      assert(limit==(duty!=0.f?SEEK_MAX_A:DUAL_DEFAULT_CURRENT_A));
      assert(c.axis[1].current_limit==DUAL_DEFAULT_CURRENT_A);
      if(duty!=0.f) {
        assert(axis->mode==DBG_INITIALISE);
        saw_high=true;
        if(!axis->seek.running)started_high=true;
      }
    } else if(limit>1.001f && !c.error) {
      assert(axis->mode==DBG_INITIALISE && fabsf(duty)>=.22f);
      if(axis->seek.running)assert(fabsf(axis->seek.previous_speed)>20.f);
      else {
        assert(axis->seek.start_assist && !axis->seek.start_spent && ++start_ticks<=62);
        if(limit==1.5f) { started_high=true;assert(++high_ticks<=42); }
      }
      if(limit==1.5f)saw_high=true;
      else {assert(limit==1.25f);saw_mid=true;}
    }
    if(c.error || (fault==OFF && k>=500) || (fault==STALE && k>=1400) ||
       (fault==BACK_OFFLINE && backed && !a.axis[0].init_consumed)) {
      assert(!duty && !c.axis[0].reference_valid);
      if(fault==DOUBLE_STOP || fault==RETRY_BLOCKED)assert(retraced);
      if(fault==JAM)assert(started_high && !retraced);
      if(fault==G1_CENTER_JAM)assert(center_hit && center_released);
      if(fault==G1_PERSIST || fault==BACK_JAM || fault==BACK_OFFLINE)assert(backed);
      if(fault==NORMAL || fault==RELEASE || fault==DIRECTIONAL)printf("FAIL x %.1f gain %.0f drag %.2f lag %.3f at %.3f x %.2f speed %.1f\n",start,gain,drag,lag,k*.0005,x,v);
      return 0;
    }
    if(c.gui.axis[0].initialised) {
      assert(!duty && fabs(x)<=2.01 && c.axis[0].reference_valid);
      if(fault==FALSE_FIRST)assert(retraced && started_high);
      if(fault==RETRY_OK)assert(retraced);
      if(fault==STATIC_LOAD)assert(!retraced && started_high);
      if(fault==G1_RETURN)assert(backed && axis->seek.backed==2 && axis->seek.contacts==2);
      if(fault==BOTH_SHORT || fault==SECOND_SHORT)assert(axis->seek.contacts==4);
      if(fault==BOTH_INTERIOR)assert(axis->seek.backed==3);
      if(fault==G1_CENTER)assert(center_released && axis->seek.backed==6 && axis->seek.contacts==2);
      if(fault==CENTER_FROM_HIGH)assert(center_released && axis->seek.backed==4 && axis->seek.contacts==3);
      if(fault>=BOTH_SHORT)printf("retry case %u: %.3f s, contacts %u, backoff mask %u\n",
                                  fault,k*.0005,axis->seek.contacts,axis->seek.backed);
      seconds=fmaxf(seconds,k*.0005f);
      return 1;
    }
    /* 出力段のウェイク待ちを模擬。 */
    if(!k || duty==0)wake=0;
    if(duty && wake<4) { duty=0;wake++; }
    double load=(fault==RELEASE && k>=500)?0:drag;
    if(fault==DIRECTIONAL && duty<0)load*=.25;
    if(fault==WEAK)load=.4;
    if(fault==CENTER_JAM && c.gui.axis[0].motion.state==3)load=.5;
    /* 0番で起きた中立直前の静止。0.08未満では再始動できない。 */
    if(fault==BREAKAWAY && !interrupted && c.gui.axis[0].motion.state==3 && fabs(x)<7.3) {
      v=0;
      interrupted=true;
    }
    double threshold=interrupted?fmax(.08,load*1.25):load*1.25;
    if(fault==STATIC_LOAD && v==0 && k<400 && limit<1.5f)threshold=1;
    if(v!=0 || fabs(duty)>threshold) {
      double before=v;
      v+=((duty-copysign(load,v==0?duty:v))*gain-v)*.0005/lag;
      if(before*v<0)v=0;
    }
    peak=fmaxf(peak,(float)fabs(v));
    double hi=fault==OBSTACLE?stroke*.25:stroke*.5;
    x+=(fault==REVERSE?-1:1)*v*.0005;
    /* 指定距離で一度止まる場合と、同じ場所に障害物が残る場合。 */
    if(fault>=FALSE_FIRST && fault<=RETRY_BLOCKED && x>=candidate &&
       (fault==DOUBLE_STOP || fault==RETRY_BLOCKED || !retraced)) { x=candidate;v=0; }
    /* 左右とも仮の端で止まる場合と、第2方向だけが途中で止まる場合。 */
    if(fault==BOTH_SHORT && x>80 && !retraced) { x=80;v=0; }
    if((fault==BOTH_SHORT || fault==SECOND_SHORT) && x< -240 && !retraced) { x=-240;v=0; }
    if(fault==CENTER_FROM_HIGH && x>80 && !retraced) { x=80;v=0; }
    if(fault>=G1_CENTER) {
      double sign=fault==CENTER_FROM_HIGH?-1.:1.;
      if(axis->motion.state==3 && sign*x>=-302.98 && (!center_released || fault==G1_CENTER_JAM)) {
        x=-302.98*sign;v=0;center_hit=true;
      }
      if(center_hit && sign*x< -313)center_released=true;
    }
    if(fault>=G1_RETURN && fault!=CENTER_FROM_HIGH) {
      /* G1の戻りの失速を再現。10度離れるまで再通過できない。 */
      if(fault==BOTH_INTERIOR && !reached_low && x>300) { x=300;v=0; }
      if(x>start+300)interrupted=true;
      if(interrupted && x<=start+197.31 && (!returned || fault==G1_PERSIST)) {
        x=start+197.31;v=0;crossed=true;
      }
      if(crossed && x>start+207.31)returned=true;
      if(fault==BACK_JAM && crossed) { x=start+197.31;v=0; }
      if(fault==BOTH_INTERIOR) {
        if(crossed && x< -490)reached_low=true;
        if(reached_low && x>59 && !released) { x=59;v=0;second_hit=true; }
        if(second_hit && x<49)released=true;
      }
    }
    if(fault==JAM || x>=hi || x<=-stroke*.5) {
      x=fmax(-stroke*.5,fmin(hi,x));
      if(fault==JAM)x=start;
      v=0;
      if(duty)blocked++;else blocked=0;
      if(blocked>max_blocked)max_blocked=blocked;
      assert(max_blocked<=202);
    } else blocked=0;
  }
  assert(0 && "timeout");
  return 0;
}
static int run(float stroke,float start,float gain,float drag,float lag,unsigned fault) {
  return simulate(stroke,start,gain,drag,lag,fault,2.25);
}
/* 急停止後、段階式は2 ms以内に1 A、固定式は駆動を切るまで1.5 A。 */
static void currentStep(void) {
  dual_settings_t s;
  dualSettingsDefaults(&s);
  s.board_id=0;
  dual_control_t c;
  dualControlInit(&c,&s,0);
  dual_atlas_t a;
  dualAtlasInit(&a);
  dual_input_t in[2]={0};
  uint8_t request[2]={ATLAS_INITIALIZE,ATLAS_COAST};
  for(unsigned k=0;k<=440;k++) {
    uint32_t now=k/2;
    for(unsigned i=0;i<2;i++) {
      in[i].magnetic_valid=in[i].current_valid=true;
      in[i].magnetic_at=now;
      in[i].current=.45f;
      in[i].adc_sequence=k;
      in[i].adc_us=k*500;
    }
    if(k>200 && k<=430)in[0].count-=108;
    if(k%100==0)assert(dualAtlasReceive(&a,&c,&s,in,0x350,request,2,now,now));
    dualAtlasBeforeTick(&a,&c,&s,in,now,0);
    dualControlTick(&c,&s,in,now,k*500);
    dualAtlasAfterTick(&a,&c,in,now);
    assert(!c.error);
    dualObserverTick(&c,in,(const int16_t[2]){0},24.f,k*500);
    if(k==430)assert(c.axis[0].current_limit==SEEK_MAX_A);
    if(DUAL_SEEK_FIXED_MA) {
      assert(c.axis[0].current_limit==(k<200?1.f:SEEK_MAX_A));
    } else if(k<=200 || k>=434)assert(c.axis[0].current_limit==1.f);
  }
  c.gui.source=DBG_NONE;
  dualObserverTick(&c,in,(const int16_t[2]){0},24.f,441*500);
  uint32_t value;
  assert(dualObserverRead(0,OBS_HEAD+4,&value) && ((value>>22)&3U)==0);
  if(DUAL_SEEK_FIXED_MA) {
    assert(dualObserverRead(0,OBS_HEAD+16*OBS_WORDS+4,&value));
    assert(((value>>22)&3U)==(DUAL_SEEK_FIXED_MA==1800?3U:2U));
  }
}
/* 1度1024 count。区間の停止中も累積上限の直前は許可し、境界で打ち切る。 */
static void travelLimits(void) {
  for(int retry=0;retry<2;retry++) {
    dual_debug_axis_t g={0};
    dual_input_t in={.current_valid=true};
    uint32_t limit=2700U+(retry?DUAL_SEEK_WIDTH_DEG+12U:0U);
    g.motion.counts_per_turn=360.f*1024;
    g.motion.state=3;
    g.motion.paused=true;
    g.motion.total_travel=limit*1024-1;
    g.seek.retracing=retry!=0;
    assert(dualSeekTick(&g,&in,0,0)==0 && g.motion.state==3);
    in.count=-1;in.adc_sequence++;
    assert(dualSeekTick(&g,&in,0,500)==0 && g.motion.state==9 && g.motion.reason==4);
  }
}
/* Mainの100 ms更新、停止時のCOAST 3通を再現する。
   合成ABは両軸とも約120°/s。機構端には到達しない。
   stop_maskは到達した停止指令、gapは2回目の400 msから落とすINITの数。 */
static void initDelivery(unsigned stop_mask,unsigned gap,unsigned restore_delay) {
  dual_settings_t s;
  dualSettingsDefaults(&s);
  s.board_id=0;
  dual_control_t c;
  dualControlInit(&c,&s,0);
  dual_atlas_t a;
  dualAtlasInit(&a);
  dual_input_t in[2]={0};
  unsigned cut=0,recut=UINT32_MAX;
  const unsigned second=4500;
  for(unsigned k=0;k<=2*(second+1300);k++) {
    unsigned now=k/2;
    for(unsigned i=0;i<2;i++) {
      in[i].magnetic_at=now;
      in[i].magnetic_valid=in[i].current_valid=true;
      in[i].current=.4f;
      in[i].adc_sequence=k;
      in[i].adc_us=k*500;
      if(c.axis[i].output>0)in[i].count-=65;
    }
    int request=-1;
    if(!(k&1U)) {
      if(now<=3400 && !(now%100))request=ATLAS_INITIALIZE;
      for(unsigned n=0;n<3;n++)
        if(now==3456+10*n && (stop_mask&(1U<<n)))request=ATLAS_COAST;
      if(now>=second) {
        unsigned t=now-second;
        unsigned resume=400+100*gap;
        if((t<400 && !(t%100)) ||
           (t>=resume+restore_delay && !((t-resume-restore_delay)%100)))
          request=ATLAS_INITIALIZE;
      }
    }
    if(request>=0) {
      uint8_t data[2]={(uint8_t)request,(uint8_t)request};
      assert(dualAtlasReceive(&a,&c,&s,in,0x350,data,2,now,now));
    }
    dualAtlasBeforeTick(&a,&c,&s,in,now,0);
    dualControlTick(&c,&s,in,now,k*500);
    dualAtlasAfterTick(&a,&c,in,now);
    assert(!c.error && c.gui.axis[0].mode==c.gui.axis[1].mode);
    if(c.gui.axis[0].mode==DBG_IDLE) {
      assert(!c.axis[0].output && !c.axis[1].output);
      if(now<second && !cut)cut=now;
      if(now>=second && recut==UINT32_MAX)recut=now-second;
    }
  }
  unsigned expected=3900;
  for(unsigned n=0;n<3;n++) {
    if(stop_mask&(1U<<n)) { expected=3456+10*n;break; }
  }
  assert(cut==expected);
  /* 期限ちょうどに先に受理すれば有効。期限判定後の同じINITで勝手に再始動しない。 */
  bool expired=gap*100+restore_delay>400;
  assert(recut==(!stop_mask?0U:expired?800U:UINT32_MAX));
  assert(a.control_valid && a.axis[0].init_consumed);
  assert((c.gui.axis[0].mode==DBG_IDLE)==(!stop_mask || expired));
}
static void initDeliveryTests(void) {
  for(unsigned mask=0;mask<8;mask++)initDelivery(mask,0,0);
  initDelivery(7,3,0);
  initDelivery(7,4,0);
  initDelivery(7,4,1);
  initDelivery(7,5,0);
}
/* G1の整定中に実測した約±0.04°の揺れを、±2°の両側で入力。
   相3と通常角度指令の出力が同じで、完了境界で駆動が断続しないこと。 */
static void centerBoundary(void) {
  for(int sign=-1;sign<=1;sign+=2) {
    dual_settings_t s;
    dualSettingsDefaults(&s);
    dual_control_t c;
    dualControlInit(&c,&s,0);
    dual_input_t in[2]={0};
    c.gui.source=DBG_ATLAS;
    dual_debug_axis_t *g=c.gui.axis;
    g->mode=DBG_INITIALISE;
    g->motion.counts_per_turn=s.axis[0].counts_per_turn;
    g->motion.state=g->seek.phase=3;
    g->motion.first=-(int32_t)(DUAL_SEEK_WIDTH_DEG*.5f*s.axis[0].counts_per_turn/360.f);
    g->motion.neutral=-g->motion.first;
    g->motion.second=-g->motion.first;
    g->seek.progress_at=200;
    c.gui.axis[1].mode=DBG_ANGLE;
    c.gui.axis[1].angle_duty=350;
    c.gui.axis[1].realtime=true;
    for(unsigned k=0;k<80;k++) {
      uint32_t now=200+k/2;
      c.gui.lease_at=now;
      c.last_us=k*500;
      int32_t count=(int32_t)lroundf(sign*(k%24<12?1.96f:2.04f)*s.axis[0].counts_per_turn/360.f);
      if(!k) {
        g->motion.count=g->seek.mark=count;
        g->previous_count=c.gui.axis[1].previous_count=count;
        for(unsigned j=0;j<4;j++)g->seek.previous[j]=count;
      }
      for(unsigned j=0;j<2;j++) {
        in[j].count=count;
        in[j].current_valid=in[j].magnetic_valid=true;
        in[j].magnetic_at=now;
        in[j].adc_sequence=k;
        in[j].adc_us=c.last_us;
      }
      c.axis[1].angle=-count*(6.28318530718f/s.axis[0].counts_per_turn);
      dualDebugTick(&c,&s,in,now);
      assert(!c.error && sign*c.axis[1].output>0.f);
      assert(fabsf(c.axis[0].output-c.axis[1].output)<.0001f);
    }
  }
}
static void checkTrip(float current,unsigned expected) {
  for(unsigned phase=1;phase<=3;phase++) {
    dual_debug_axis_t g={0};
    g.motion.state=phase;
    g.motion.counts_per_turn=360000;
    dual_input_t in={.current_valid=true,.current=current,.adc_us=500};
    assert(dualSeekTick(&g,&in,0,500)==0);
    assert(g.seek.failure==expected && g.motion.state==(expected?9:phase));
  }
}

static void tripBoundary(void) {
  const float trip=DUAL_SEEK_TRIP_MA==1800?1.8f:1.f;
  checkTrip(nextafterf(trip,0.f),0);
  checkTrip(trip,0);
  checkTrip(nextafterf(trip,2.f),SEEK_OVERCURRENT);
  checkTrip(1.0087732076644897f,DUAL_SEEK_TRIP_MA==1800?0:SEEK_OVERCURRENT);
  checkTrip(NAN,SEEK_ADC_INVALID);
  checkTrip(-.01f,SEEK_ADC_INVALID);
}

static void faultRecord(void) {
  dual_control_t c={0};
  dual_input_t in[2]={0};
  dual_debug_axis_t *g=&c.gui.axis[1];
  c.gui.source=DBG_ATLAS;
  c.tick_count=33;c.last_us=6000;
  g->motion.state=2;
  g->motion.counts_per_turn=360000;
  in[1]=(dual_input_t){.current_valid=true,.current=.98f,.current_raw=1824,.adc_sequence=99,.adc_us=5400};
  dualObserverBeforeAcquire(in);
  const unsigned raw=DUAL_SEEK_TRIP_MA==1800?3350:1861;
  in[1].current=DUAL_SEEK_TRIP_MA/1000.f+.0001f;in[1].current_raw=raw;in[1].adc_us=5900;in[1].adc_sequence++;
  assert(!dualSeekTick(g,&in[1],6,c.last_us));
  assert(g->motion.state==9 && g->motion.reason==2 && g->seek.failure==SEEK_OVERCURRENT);
  dualObserverFault(&c,in,DUAL_ERR_HOME,1,6);
  dualDebugAbort(&c);
  in[1].current=0;
  dualObserverBeforeAcquire(in);
  dualObserverFault(&c,in,DUAL_ERR_REMOTE,255,7);
  uint32_t w[OBS_FAULT_WORDS];
  for(unsigned i=0;i<OBS_FAULT_WORDS;i++)assert(dualObserverRead(1,OBS_FAULT_BASE+i,&w[i]));
  assert(w[0]==0x464c5401U && w[1]==0x03010004U && w[2]==33 && w[3]==6 && w[4]==6000);
  assert((w[5]&65535U)==0x0202 && w[8]==65536+raw && w[12]==65536+1824);
  assert(w[10]==100 && w[11]==5900 && w[14]==99 && w[15]==5400);
  assert(dualObserverRead(0,OBS_FAULT_BASE+1,&w[0]) && w[0]==0x00010004U);
}
int main(void) {
  tripBoundary();
  centerBoundary();
  initDeliveryTests();
  travelLimits();
  currentStep();
  setvbuf(stdout,NULL,_IONBF,0);
  unsigned passed=0,total=0;
  float stroke=DUAL_SEEK_WIDTH_DEG;
  for(int p=-1;p<=1;p++)for(int r=0;r<4;r++)for(int g=-1;g<=1;g++)for(int j=1;j<=2;j++) {
    passed+=run(stroke,p*stroke*.5f,4500.f+g*900.f,r*.08f,j*.012f,NORMAL);
    total++;
  }
  printf("accepted %u/%u peak %.1f deg/s slowest %.3f s\n",passed,total,peak,seconds);
  for(unsigned f=JAM;f<=OBSTACLE;f++)if(f!=RELEASE)assert(!run(stroke,0,4500,.12f,.012f,f));
  for(unsigned f=CENTER_JAM;f<=WEAK;f++)assert(!run(stroke,0,4500,.12f,.012f,f));
  assert(!run(stroke-30,0,4500,.12f,.012f,WIDTH));
  assert(!run(stroke+30,0,4500,.12f,.012f,WIDTH));
  assert(run(stroke+5,0,4500,.24f,.012f,DIRECTIONAL));
  assert(run(stroke-5,0,4500,.24f,.012f,RELEASE));
  printf("including release: peak %.1f deg/s\n",peak);
  assert(run(stroke,0,4500,.02f,.012f,BREAKAWAY));
  assert(run(stroke,0,4500,.18f,.012f,BREAKAWAY));
  assert(run(stroke,0,4500,.02f,.012f,EDGE));
  assert(run(stroke,0,4500,.1f,.012f,STATIC_LOAD));
  assert(run(stroke,55,4500,.1f,.012f,FALSE_FIRST));
  assert(!run(stroke,55,4500,.1f,.012f,DOUBLE_STOP));
  /* 0番で観測した約203度の短幅も、第2候補から1回だけ確認する。 */
  assert(simulate(stroke,5.22f-stroke*.5f,4500,.1f,.012f,RETRY_OK,197.55));
  assert(!simulate(stroke,5.22f-stroke*.5f,4500,.1f,.012f,RETRY_BLOCKED,197.55));
  if(stroke==1015.f) {
    assert(run(stroke,0,4500,.1f,.012f,BOTH_SHORT));
    assert(run(stroke,0,4500,.1f,.012f,SECOND_SHORT));
    assert(run(stroke,-503,4500,.1f,.012f,G1_RETURN));
    assert(run(stroke,-503,4500,.1f,.012f,BOTH_INTERIOR));
    assert(run(stroke,-503,4500,.1f,.012f,G1_CENTER));
    assert(!run(stroke,-503,4500,.1f,.012f,G1_CENTER_JAM));
    assert(run(stroke,0,4500,.1f,.012f,CENTER_FROM_HIGH));
    assert(!run(stroke,-503,4500,.1f,.012f,G1_PERSIST));
    assert(!run(stroke,-503,4500,.1f,.012f,BACK_JAM));
    assert(!run(stroke,-503,4500,.1f,.012f,BACK_OFFLINE));
    /* 第2候補を真の端と仮定。長い初回往復後も再探索し、中立まで復帰する。 */
    assert(simulate(stroke,4.53f-stroke*.5f,4500,.1f,.012f,RETRY_OK,921.85));
    assert(simulate(stroke,32.21f-stroke*.5f,4500,.1f,.012f,RETRY_OK,894.88));
    assert(!simulate(stroke,32.21f-stroke*.5f,4500,.1f,.012f,RETRY_BLOCKED,894.88));
    assert(simulate(stroke,992.22f-stroke*.5f,4500,.1f,.012f,RETRY_OK,6.06));
    assert(simulate(stroke,977.61f-stroke*.5f,4500,.1f,.012f,RETRY_OK,5.83));
  }
  faultRecord();
  assert(saw_position && saw_trim);
  assert(passed==total && peak<800 && (saw_mid==(DUAL_SEEK_FIXED_MA==0)) && saw_high);
}
