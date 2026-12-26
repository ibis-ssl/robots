/* GUI共通RPCの排他、独立Duty、センサー免除、冷却分割初期化と角度範囲を検証する。 */
#include "dual_debug_control.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
static dual_control_t c;static dual_settings_t s;static dual_input_t in[2];static uint32_t answer;
static uint8_t cmd(unsigned op,unsigned axis,uint32_t value,uint32_t now) { return dualDebugCommand(&c,&s,in,DBG_RTT,7,op,axis,value,now,&answer); }
static void tick(uint32_t now) {
  in[0].magnetic_at=in[1].magnetic_at=now;
  c.timing_valid=false;dualControlTick(&c,&s,in,now,now*1000);
}
int main(void) {
 in[0].magnetic_valid=in[1].magnetic_valid=true;
 dualSettingsDefaults(&s);dualControlInit(&c,&s,0);tick(30000);
 assert(cmd(DBG_OPEN,0,1234,30000)==DBG_OK);
 in[0].current_valid=true;in[0].current=.4f;in[0].current_display=.25f;
 assert(cmd(DBG_AXIS,0,9,30000)==DBG_OK && answer==250);
 in[0].current_valid=false;
 assert(cmd(DBG_AXIS,0,9,30000)==DBG_OK && answer==0x80000000U);
 assert(dualDebugCommand(&c,&s,in,DBG_CAN,8,DBG_OPEN,0,5678,30000,&answer)==DBG_BUSY);
 assert(cmd(DBG_CONFIG,0,(2000U<<16)|2000U,30000)==DBG_OK);
 assert(c.gui.axis[0].current_ma==2000);
 assert(cmd(DBG_CONFIG,0,(2000U<<16)|2001U,30000)==DBG_LIMIT);
 assert(cmd(DBG_CONFIG,0,(2000U<<16)|500U,30000)==DBG_OK);
 assert(cmd(DBG_SET_DUTY,0,150,30000)==DBG_OK);assert(cmd(DBG_SET_DUTY,1,(uint32_t)-150,30000)==DBG_OK);
 for(uint32_t t=30000;t<33001;t++) { if(t%50==0)assert(cmd(DBG_PING,0,0,t)==DBG_OK);tick(t);if(t<32000)assert(c.axis[0].output>.14f);if(t>=32000)assert(c.axis[0].output==0);if(t<33000)assert(c.axis[1].output<-.14f); }
 assert(c.gui.source==DBG_RTT && c.axis[1].output==0);
 tick(33100);assert(c.gui.source==0 && !c.axis[0].output && !c.axis[1].output);
 /* Neither policy imposes firmware cooldown; timing and explicit new starts remain. */
 dualControlInit(&c,&s,0);
 assert(cmd(DBG_OPEN,0,1234,0)==DBG_OK);
 assert(cmd(DBG_SET_DUTY,0,150,0)==DBG_OK); /* No firmware boot cooldown. */
 assert(cmd(DBG_STOP_AXIS,0,0,0)==DBG_OK);
 assert(cmd(DBG_POLICY,0,0,0)==DBG_OK);
 assert(dualTrialCoolRemaining(&c.axis[0].trial,0)==0);
 assert(cmd(DBG_SET_DUTY,0,150,0)==DBG_OK);tick(0);
 assert(cmd(DBG_POLICY,0,1,0)==DBG_BAD_STATE); /* No policy change during drive. */
 assert(cmd(DBG_SET_DUTY,0,150,0)==DBG_BAD_STATE); /* Refresh cannot restart the budget. */
 for(uint32_t t=1;t<=3000;t++) { if(t%50==0)assert(cmd(DBG_PING,0,0,t)==DBG_OK);tick(t); }
 assert(c.axis[0].output==0 && dualTrialCoolRemaining(&c.axis[0].trial,3000)==0);
 assert(cmd(DBG_SET_DUTY,0,150,3001)==DBG_OK);tick(3001);
 assert(cmd(DBG_STOP_AXIS,0,0,3002)==DBG_OK);
 assert(dualTrialCoolRemaining(&c.axis[0].trial,3002)==0);
 assert(cmd(DBG_STOP_ALL,0,0,3002)==DBG_OK);
 assert(!c.axis[0].trial.allow_continuous && dualTrialCoolRemaining(&c.axis[0].trial,3002)==0);
 assert(cmd(DBG_OPEN,0,1234,3003)==DBG_OK);
 assert(cmd(DBG_SET_DUTY,0,150,3003)==DBG_OK);
 assert(cmd(DBG_STOP_AXIS,0,0,3003)==DBG_OK);
 assert(cmd(DBG_POLICY,0,0,3003)==DBG_OK);
 assert(cmd(DBG_POLICY,0,1,3003)==DBG_OK);
 assert(dualTrialCoolRemaining(&c.axis[0].trial,3003)==0);
 /* Full new initialisation is allowed without saved commissioning/calibration flags. */
 dualControlInit(&c,&s,0);in[0].magnetic_valid=in[1].magnetic_valid=true;in[0].count=540000;
 tick(30000);assert(cmd(DBG_OPEN,0,1234,30000)==DBG_OK);assert(cmd(DBG_INIT,0,0,30000)==DBG_OK);
 uint32_t now=30000;
 for(unsigned n=0;n<180000 && !c.gui.axis[0].initialised;n++,now++) {
  if(now%50==0)assert(cmd(DBG_PING,0,0,now)==DBG_OK);
  if(c.gui.axis[0].mode==DBG_PAUSED && c.axis[0].trial.state==TRIAL_READY)assert(cmd(DBG_RESUME,0,0,now)==DBG_OK);
  tick(now);
  int32_t movement=(int32_t)(c.axis[0].output*2000);
  in[0].count-=movement;if(in[0].count<0)in[0].count=0;if(in[0].count>1080000)in[0].count=1080000;
  assert(c.axis[1].output==0 && !c.error);
 }
 assert(c.gui.axis[0].initialised && c.axis[0].reference_valid);
 assert(fabsf(c.axis[0].angle)<.035f);
 assert(cmd(DBG_SET_ANGLE,0,600000,now)==DBG_RANGE);
 for(unsigned dt=0;dt<30001;dt++,now++){if(now%50==0)assert(cmd(DBG_PING,0,0,now)==DBG_OK);tick(now);}
 assert(cmd(DBG_SET_ANGLE,0,15000,now)==DBG_OK);
 /* Stale sensor faults stop both. Manual mode above did not need any sensor at all. */
 in[0].magnetic_valid=false;tick(now);assert(c.mode==DUAL_FAULT && !c.axis[0].output && !c.axis[1].output);
 /* A 278-degree friction stop cannot establish an origin or start neutral travel. */
 dualControlInit(&c,&s,0);in[0].magnetic_valid=true;tick(30000);
 assert(cmd(DBG_OPEN,0,1234,30000)==DBG_OK);assert(cmd(DBG_INIT,0,0,30000)==DBG_OK);
 c.gui.axis[0].motion.state=3;c.gui.axis[0].motion.first=0;
 c.gui.axis[0].motion.second=(int32_t)(s.axis[0].counts_per_turn*(278.0f/360.0f));
 tick(30001);
 assert(c.gui.axis[0].mode==DBG_IDLE && !c.gui.axis[0].initialised);
 assert(c.gui.axis[0].result==DBG_RANGE && !c.axis[0].reference_valid && c.axis[0].output==0);
 /* Human live edits continue beyond 3 s; updates never reset the original start. */
 in[0].count=in[1].count=0;dualControlInit(&c,&s,0);tick(0);
 assert(cmd(DBG_OPEN,0,1234,0)==DBG_OK);assert(cmd(DBG_POLICY,0,0,0)==DBG_OK);
 assert(cmd(DBG_LIVE_CONFIG,0,500,0)==DBG_OK);assert(cmd(DBG_LIVE_DUTY,0,150,0)==DBG_OK);tick(0);
 assert(cmd(DBG_LIVE_CONFIG,0,2000,0)==DBG_OK && c.axis[0].current_limit==2.0f);
 assert(cmd(DBG_LIVE_CONFIG,0,2001,0)==DBG_LIMIT);
 assert(cmd(DBG_LIVE_CONFIG,0,500,0)==DBG_OK);
 for(uint32_t t=1;t<=4000;t++) {
   if(t%50==0)assert(cmd(DBG_PING,0,0,t)==DBG_OK);
   if(t==2000)assert(cmd(DBG_LIVE_DUTY,0,(uint32_t)-100,t)==DBG_OK);
   tick(t);assert(c.axis[0].trial.at==0 && c.axis[0].trial.continuous);
 }
 assert(c.axis[0].output<-.09f && c.axis[1].output==0);
 assert(cmd(DBG_STOP_AXIS,1,0,4000)==DBG_OK);tick(4001);assert(c.axis[0].output<-.09f);
 assert(cmd(DBG_STOP_AXIS,0,0,4001)==DBG_OK);assert(!c.axis[0].trial.continuous && c.axis[0].output==0);
 /* A target already reached must arm active holding rather than expire unpowered. */
 c.gui.axis[0].initialised=true;c.gui.axis[0].left=-9;c.gui.axis[0].right=9;
 assert(cmd(DBG_LIVE_CONFIG,0,500,4002)==DBG_OK);assert(cmd(DBG_LIVE_ANGLE,0,0,4002)==DBG_OK);
 for(uint32_t t=4002;t<=8000;t++) { if(t%50==0)assert(cmd(DBG_PING,0,0,t)==DBG_OK);tick(t); }
 assert(c.gui.axis[0].mode==DBG_ANGLE && c.axis[0].trial.continuous && c.axis[0].trial.state==TRIAL_RUNNING);
 assert(cmd(DBG_LIVE_ANGLE,0,15000,8001)==DBG_OK);tick(8001);
 assert(c.axis[0].output>0 && c.axis[0].trial.at==4002);
 tick(8100);assert(c.gui.source==0 && !c.axis[0].trial.continuous && c.axis[0].output==0);
 /* Automated live control keeps 3 s, even if its setpoint keeps changing. */
 dualControlInit(&c,&s,0);tick(30000);assert(cmd(DBG_OPEN,0,1234,30000)==DBG_OK);
 assert(cmd(DBG_LIVE_CONFIG,0,500,30000)==DBG_LIMIT);
 assert(cmd(DBG_LIVE_CONFIG,0,(3000U<<16)|500U,30000)==DBG_OK);
 assert(cmd(DBG_LIVE_DUTY,0,150,30000)==DBG_OK);
 for(uint32_t t=30000;t<=33000;t++) {
   if(t%50==0)assert(cmd(DBG_PING,0,0,t)==DBG_OK);
   if(t==32000)assert(cmd(DBG_LIVE_DUTY,0,100,t)==DBG_OK);
   tick(t);
 }
 assert(c.axis[0].output==0 && dualTrialCoolRemaining(&c.axis[0].trial,33000)==0);
 /* Both initialisers progress independently and their references remain separate. */
 dualControlInit(&c,&s,0);in[0].count=in[1].count=540000;in[1].magnetic_valid=false;tick(0);
 assert(cmd(DBG_OPEN,0,1234,0)==DBG_OK);assert(cmd(DBG_POLICY,0,0,0)==DBG_OK);
 assert(cmd(DBG_INIT_BOTH,0,0,0)==DBG_SENSOR);
 assert(c.gui.axis[0].mode==DBG_IDLE && c.axis[0].trial.state==TRIAL_READY);
 in[1].magnetic_valid=true;assert(cmd(DBG_INIT_BOTH,0,0,0)==DBG_OK);
 now=0;
 for(unsigned n=0;n<180000 && !(c.gui.axis[0].initialised && c.gui.axis[1].initialised);n++,now++) {
   if(now%50==0)assert(cmd(DBG_PING,0,0,now)==DBG_OK);
   for(unsigned k=0;k<2;k++)if(c.gui.axis[k].mode==DBG_PAUSED && c.axis[k].trial.state==TRIAL_READY)assert(cmd(DBG_RESUME,k,0,now)==DBG_OK);
   tick(now);assert(!c.error);
   for(unsigned k=0;k<2;k++) {
     in[k].count-=(int32_t)(c.axis[k].output*2000);
     int32_t limit=k?1040000:1080000;
     if(in[k].count<0)in[k].count=0;if(in[k].count>limit)in[k].count=limit;
   }
 }
 assert(c.gui.axis[0].initialised && c.gui.axis[1].initialised);
 dual_control_t before=c;
 assert(cmd(DBG_ANGLE_BOTH,0,(10000U<<16)|150U,now)==DBG_RANGE);
 assert(memcmp(&c,&before,sizeof c)==0); /* Failed M1 cannot partially start M0. */
 assert(cmd(DBG_ANGLE_BOTH,0,((uint32_t)(uint16_t)-300<<16)|150U,now)==DBG_OK);tick(now);
 assert(c.gui.axis[0].mode==DBG_ANGLE && c.gui.axis[1].mode==DBG_ANGLE);
 assert(c.axis[0].trial.at==c.axis[1].trial.at);
 assert(c.axis[0].output>0 && c.axis[1].output<0);
 assert(cmd(DBG_STOP_AXIS,0,0,now)==DBG_OK);tick(now+1);
 assert(c.axis[0].output==0 && c.axis[1].output<0);
 /* Initialisation settings are explicit, independent from manual current, and bounded. */
 dualControlInit(&c,&s,0);in[0].count=in[1].count=540000;in[0].magnetic_valid=in[1].magnetic_valid=true;tick(0);
 assert(cmd(DBG_OPEN,0,1234,0)==DBG_OK);assert(cmd(DBG_POLICY,0,0,0)==DBG_OK);
 assert(c.gui.axis[0].current_ma==1000 && c.gui.axis[1].current_ma==1000);
 uint32_t init0=250U|(100U<<11)|(50U<<19),init1=2000U|(180U<<11)|(120U<<19);
 assert(cmd(DBG_INIT_CONFIG,0,init0,0)==DBG_OK && answer==init0);
 assert(cmd(DBG_INIT_CONFIG,1,init1,0)==DBG_OK);
 assert(cmd(DBG_AXIS,0,13,0)==DBG_OK && answer==init0);
 before=c;
 assert(cmd(DBG_INIT_CONFIG,0,2001U|(100U<<11)|(50U<<19),0)==DBG_LIMIT);
 assert(memcmp(&before,&c,sizeof c)==0);
 assert(cmd(DBG_INIT_CONFIG,0,250U|(201U<<11)|(50U<<19),0)==DBG_LIMIT);
 assert(cmd(DBG_INIT_CONFIG,0,250U|(100U<<11),0)==DBG_LIMIT);
 assert(cmd(DBG_INIT_CONFIG,0,init0|(1U<<29),0)==DBG_LIMIT);
 in[1].magnetic_valid=false;before=c;
 assert(cmd(DBG_INIT_BOTH,0,0,0)==DBG_SENSOR && memcmp(&before,&c,sizeof c)==0);
 in[1].magnetic_valid=true;assert(cmd(DBG_INIT_BOTH,0,0,0)==DBG_OK);
 assert(cmd(DBG_PING,0,0,50)==DBG_OK);assert(cmd(DBG_PING,0,0,100)==DBG_OK);tick(100);
 assert(fabsf(c.axis[0].current_limit-.25f)<.00001f && fabsf(c.axis[1].current_limit-2.0f)<.00001f);
 assert(fabsf(c.axis[0].output-.10f)<.00001f && fabsf(c.axis[1].output-.18f)<.00001f);
 assert(cmd(DBG_INIT_CONFIG,0,init0,100)==DBG_BAD_STATE);
 assert(cmd(DBG_AXIS,0,10,100)==DBG_OK && answer==250);
 c.gui.axis[0].motion.state=3;c.gui.axis[0].motion.first=0;c.gui.axis[0].motion.second=1080000;
 in[0].count=0;tick(102);
 assert(fabsf(c.axis[0].output)>.049f && fabsf(c.axis[0].output)<=.050001f); /* The 8% anti-friction floor cannot exceed a 5% setting. */
 uint32_t trial_at=c.axis[0].trial.at;
 assert(cmd(DBG_ANGLE_CONFIG,0,30,102)==DBG_OK && answer==30);tick(102);
 assert(fabsf(c.axis[0].output)>.029f && fabsf(c.axis[0].output)<=.030001f);
 assert(c.axis[0].trial.at==trial_at && c.gui.axis[0].init_duty==100);
 assert(cmd(DBG_STOP_ALL,0,0,102)==DBG_OK);assert(cmd(DBG_OPEN,0,1234,102)==DBG_OK);
 assert(cmd(DBG_AXIS,0,13,102)==DBG_OK && answer==(1000U|(150U<<11)|(200U<<19)));
 assert(cmd(DBG_ANGLE_CONFIG,0,30,102)==DBG_OK && c.axis[0].output==0);
 assert(cmd(DBG_ANGLE_CONFIG,0,0,102)==DBG_LIMIT);
 assert(cmd(DBG_ANGLE_CONFIG,0,801,102)==DBG_LIMIT);
 c.gui.axis[0].initialised=true;c.gui.axis[0].left=-20;c.gui.axis[0].right=20;
 c.axis[0].reference_angle=0;c.axis[0].reference_count=in[0].count;c.axis[0].reference_valid=true;
 assert(cmd(DBG_SET_ANGLE,0,1000000,103)==DBG_OK);tick(103);
 assert(c.axis[0].output>.029f && c.axis[0].output<=.030001f);
 trial_at=c.axis[0].trial.at;
 assert(cmd(DBG_ANGLE_CONFIG,0,70,104)==DBG_OK);tick(104);
 assert(c.axis[0].output>.069f && c.axis[0].output<=.070001f && c.axis[0].trial.at==trial_at);
 assert(c.gui.axis[1].angle_duty==200);
 assert(cmd(DBG_ANGLE_CONFIG,0,800,105)==DBG_OK);tick(105);
 assert(c.axis[0].output>.79f && c.axis[0].output<=.8f); /* Must fit the real output boundary at exactly 80%. */
 assert(cmd(DBG_AXIS,0,14,105)==DBG_OK && answer==800);
 assert(cmd(DBG_STOP_AXIS,0,0,105)==DBG_OK);
 uint32_t expanded=1000U|(150U<<11)|(800U<<19);
 assert(cmd(DBG_INIT_CONFIG,0,expanded,105)==DBG_OK);
 assert(cmd(DBG_AXIS,0,13,105)==DBG_OK && answer==expanded);
 dualControlFault(&c,DUAL_ERR_SENSOR,1,106);
 assert(cmd(DBG_OPEN,0,1234,106)==DBG_BAD_STATE);
 assert(cmd(DBG_BOARD,0,1,106)==DBG_OK && answer==DUAL_ERR_SENSOR);
 assert(cmd(DBG_BOARD,0,18,106)==DBG_OK && answer==1);
 assert(cmd(DBG_BOARD,0,19,106)==DBG_OK && answer==DUAL_FAULT);
 assert(cmd(DBG_AXIS,1,0,106)==DBG_OK); /* Read-only access survives loss of the driving session. */
 assert(cmd(DBG_STOP_ALL,0,0,106)==DBG_OK && c.error==DUAL_ERR_SENSOR);
 assert(cmd(DBG_OPEN,0,1234,106)==DBG_BAD_STATE);
 puts("gui RPC: latched fault diagnostics, initialisation configuration, simultaneous operations and watchdog passed");
}
