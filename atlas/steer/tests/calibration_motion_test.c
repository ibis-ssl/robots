/* 自動校正の端探索、未校正開始、中断、期限とint32周回をホスト検証する。 */
#include "calibration_motion.h"
#include <assert.h>
#include <limits.h>
#include <stdio.h>
static int32_t add(int32_t a,int32_t b) { return (int32_t)((uint32_t)a+(uint32_t)b); }
static void run(int32_t base) {
  calibration_motion_t c={0};
  int32_t position=400000; uint32_t t=0;
  assert(calibrationMotionStart(&c,false,t,add(base,position),387286));
  assert(!calibrationMotionStart(&c,false,t,add(base,position),387286));
  for(t=1;t<30000 && c.state!=4;t++) {
    int32_t duty=calibrationMotionTick(&c,t,add(base,position),1234);
    if(duty>0) position-=100; else if(duty<0) position+=100;
    if(position<0) position=0;
    if(position>800000) position=800000;
  }
  assert(c.state==4 && c.neutral==400000.0f && c.neutral_raw==1234);
  assert(calibrationMotionStart(&c,true,t,add(base,position),387286));
  for(t++;t<60000 && c.state!=8;t++) {
    int32_t duty=calibrationMotionTick(&c,t,add(base,position),4567);
    if(duty>0) position-=100; else if(duty<0) position+=100;
  }
  assert(c.state==8);
  calibrationMotionAbort(&c,1); assert(!calibrationMotionActive(&c));
  assert(calibrationMotionTick(&c,t,0,0)==0);
}
int main(void) {
  run(0); run(INT_MAX-300000); run(INT_MIN+1000);
  calibration_motion_t c={0};
  assert(!calibrationMotionStart(&c,true,0,0,387286));
  assert(calibrationMotionStart(&c,false,0,0,387286));
  assert(calibrationMotionTick(&c,30000,0,0)==0 && c.reason==3);
  assert(calibrationMotionStart(&c,false,0,0,387286));
  assert(calibrationMotionTick(&c,1,1100000,0)==0 && c.reason==0); /* Expanded range passes old limit. */
  assert(calibrationMotionTick(&c,2,1400000,0)==0 && c.reason==4);
  /* Cooling leaves cumulative budgets intact; phase transitions wait for explicit resume. */
  c=(calibration_motion_t){0};
  uint32_t now=UINT_MAX-2000U;
  assert(calibrationMotionStart(&c,false,now,400000,387286));
  c.segmented=true; c.duty_limit=100;
  int32_t position=400000;
  for(unsigned dt=1;dt<100000 && c.state!=4;dt++) {
    now++;
    int32_t duty=calibrationMotionTick(&c,now,position,1234);
    assert(duty>=-100 && duty<=100);
    if(c.paused) {
      uint32_t travel=c.total_travel,active=c.active_ms,phase_time=c.phase_ms;
      now+=30000;
      assert(calibrationMotionTick(&c,now,position,1234)==0);
      assert(c.total_travel==travel && c.active_ms==active && c.phase_ms==phase_time);
      assert(!calibrationMotionStart(&c,false,now,position,387286));
      assert(calibrationMotionResume(&c,now));
    }
    if(duty>0) position-=300; else if(duty<0) position+=300;
    if(position<0)position=0;
    if(position>800000)position=800000;
    if(dt%2500==0)calibrationMotionPause(&c,2);
  }
  assert(c.state==4 && c.first==0 && c.second==800000);
  assert(c.total_travel>=1599000 && c.active_ms<30000);
  /* A pause cannot replenish either distance or active-time limits. */
  assert(calibrationMotionStart(&c,false,0,0,387286));
  c.segmented=true;c.phase_ms=29999;c.last_tick=0;
  calibrationMotionPause(&c,1);calibrationMotionTick(&c,30000,0,0);
  assert(calibrationMotionResume(&c,30000));
  assert(calibrationMotionTick(&c,30001,0,0)==0 && c.reason==3);
  assert(calibrationMotionStart(&c,false,0,0,387286));
  c.segmented=true;c.travel=c.travel_limit-10;
  calibrationMotionPause(&c,1);calibrationMotionTick(&c,30000,0,0);
  assert(calibrationMotionResume(&c,30000));
  assert(calibrationMotionTick(&c,30001,100,0)==0 && c.reason==4);
  /* 1080 degrees is a cumulative phase budget, including after resume. */
  assert(calibrationMotionStart(&c,false,0,0,387286));
  c.segmented=true;
  assert(c.travel_limit==(uint32_t)(387286.0f*3.0f));
  assert(calibrationMotionTick(&c,100,1000000,0)==200);
  calibrationMotionPause(&c,1);calibrationMotionTick(&c,30100,1000000,0);
  assert(calibrationMotionResume(&c,30100));
  assert(calibrationMotionTick(&c,30200,1161858,0)==0 && c.reason==4);
  /* A reduced first-search budget remains in force across a cooling pause. */
  assert(calibrationMotionStart(&c,false,0,0,387286));
  c.segmented=true;c.duty_limit=100;c.travel_limit=1000;
  assert(calibrationMotionTick(&c,100,-900,0)==100);
  calibrationMotionPause(&c,1);
  calibrationMotionTick(&c,30100,-900,0);
  assert(c.travel==900 && c.travel_limit==1000);
  assert(calibrationMotionResume(&c,30100));
  assert(calibrationMotionTick(&c,30200,-1001,0)==0 && c.reason==4);
  /* Segmented LUT keeps progress over cooling and stops at each sweep transition. */
  c=(calibration_motion_t){0};c.state=4;c.segmented=true;c.counts_per_turn=387286;
  c.first=0;c.second=1080000;c.neutral=540000;c.active_ms=20000;c.total_travel=2000000;
  assert(calibrationMotionStart(&c,true,0,540000,387286));c.duty_limit=100;
  assert(!c.active_ms && !c.total_travel);
  position=540000;now=0;unsigned pauses=0;
  for(unsigned i=1;i<30000 && c.state!=8;i++) {
    now++;int32_t duty=calibrationMotionTick(&c,now,position,1234);
    if(duty>0)position-=200;else if(duty<0)position+=200;
    if(i%2500==0)calibrationMotionPause(&c,2);
    if(c.paused) {
      uint32_t travel=c.total_travel,active=c.active_ms;
      now+=30000;calibrationMotionTick(&c,now,position,1234);
      assert(c.total_travel>=travel && c.active_ms==active);
      assert(calibrationMotionResume(&c,now));pauses++;
    }
  }
  assert(c.state==8 && pauses>=4 && c.first==0 && c.second==1080000);
  assert(c.active_ms<30000 && c.total_travel<3000000);
  puts("calibration motion: all tests passed");
}
