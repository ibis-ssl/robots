/* 元の一定Duty探索・中立復帰と、Atlas校正専用の電流保護を実機なしで確認する。 */
#include "dual_atlas.h"
#include "dual_observer.h"
#include "dual_diagnostics.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

static dual_control_t c;
static dual_settings_t s;
static dual_atlas_t a;
static dual_input_t in[2];

/* 実機の停止処理が状態を消す前に、診断の保存部分だけを実行する。 */
void dualDiagnosticFault(const dual_control_t *ctrl,uint16_t error,uint8_t axis,uint32_t now) {
  dualObserverFault(ctrl,in,error,axis,now);
}
static void start(void) {
  dualSettingsDefaults(&s);
  s.board_id=0;
  dualControlInit(&c,&s,0);
  dualAtlasInit(&a);
  for(unsigned i=0;i<2;i++)
    in[i]=(dual_input_t){.magnetic_valid=true,.current_valid=true,.current=1.0087732f};
}
static void tick(unsigned k) {
  uint32_t now=k/2;
  for(unsigned i=0;i<2;i++) {
    in[i].magnetic_at=in[i].adc_at=now;
    in[i].adc_us=k*500;
    in[i].adc_sequence++;
  }
  const uint8_t both[2]={ATLAS_INITIALIZE,ATLAS_INITIALIZE};
  if(k%100==0)assert(dualAtlasReceive(&a,&c,&s,in,0x350,both,2,now,now));
  dualAtlasBeforeTick(&a,&c,&s,in,now,0);
  dualControlTick(&c,&s,in,now,k*500);
  dualAtlasAfterTick(&a,&c,in,now);
  for(unsigned i=0;i<2;i++) {
    float duty=c.axis[i].output;
    assert(fabsf(duty)<=.30001f);
    assert(fabsf(c.axis[i].current_limit-(duty!=0?1.5f:1.f))<.00001f);
  }
}
/* AB入力は出力方向に追従し、両端で止まる。実機の力・速度は模擬しない。 */
static void stroke(float width) {
  start();
  int32_t end=(int32_t)lroundf(s.axis[0].counts_per_turn*width/720.f);
  int highest=0;
  for(unsigned k=0;k<24000;k++) {
    tick(k);
    if(c.error)break;
    int phase=c.gui.axis[0].motion.state;
    assert(phase>=highest && phase<=highest+1);
    highest=phase;
    if(phase==4)break;
    for(unsigned i=0;i<2;i++) {
      float out=c.axis[i].output;
      if(out && phase<=2)assert(fabsf(out-(phase==1?.3f:-.3f))<.00001f);
      in[i].count-=(int32_t)lroundf(out*1000.f);
      if(in[i].count>end)in[i].count=end;
      if(in[i].count< -end)in[i].count=-end;
    }
  }
  if(width<600)assert(c.error==DUAL_ERR_HOME && !c.axis[0].reference_valid);
  else assert(!c.error && highest==4 && c.axis[0].reference_valid && c.axis[1].reference_valid);
}
static void guard(unsigned phase,float amps,bool fail) {
  start();
  tick(0);
  dual_debug_axis_t *g=&c.gui.axis[1];
  g->motion.state=phase;
  g->motion.second=(int32_t)(s.axis[1].counts_per_turn*2);
  in[1].current=amps;
  tick(1);
  if(fail)assert(c.error==DUAL_ERR_HOME && c.fault_axis==1 && !c.axis[0].output && !c.axis[1].output);
  else assert(!c.error);
}
int main(void) {
  start();
  for(unsigned k=0;k<300;k++)tick(k);
  assert(c.axis[0].output>0 && c.axis[1].output>0);
  in[1].current_raw=1824;in[1].current=.98f;
  dualObserverBeforeAcquire(in);
  in[1].current_raw=3350;in[1].current=nextafterf(1.8f,2.f);
  tick(300);
  assert(c.error==DUAL_ERR_HOME && c.fault_axis==1 && !c.axis[0].output && !c.axis[1].output);
  uint32_t w[OBS_FAULT_WORDS];
  for(unsigned j=0;j<OBS_FAULT_WORDS;j++)assert(dualObserverRead(1,OBS_FAULT_BASE+j,&w[j]));
  assert(w[1]==0x03010004U && (w[5]&65535U)==0x0201);
  assert(w[8]==65536+3350 && w[12]==65536+1824 && w[10]==301 && w[14]==300);
  stroke(760);stroke(1015);stroke(278);
  for(unsigned phase=1;phase<=3;phase++) {
    guard(phase,nextafterf(1.8f,0.f),false);
    guard(phase,1.8f,false);
    guard(phase,nextafterf(1.8f,2.f),true);
    guard(phase,NAN,true);
    guard(phase,-.01f,true);
  }
  start();
  for(unsigned k=0;k<300;k++)tick(k);
  assert(c.axis[0].output>0);
  dualAtlasBusOff(&a,&c,150);
  assert(!c.axis[0].output && c.axis[0].current_limit==1.f);
  start();tick(0);
  in[1].adc_sequence++;tick(1);
  assert(c.error==DUAL_ERR_HOME && c.fault_axis==1);
  puts("Atlas homing motion and ADC guard passed");
}
