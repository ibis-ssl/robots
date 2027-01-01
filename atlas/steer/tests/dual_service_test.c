/* RTTからの全旧操作の拒否、LUT読出しとCAN保守操作の入口を検証する。 */
#include "dual_service_test_hal.h"
#include "dual_debug_control.h"
#include "dual_observer.h"
#include <assert.h>
#include <float.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
dual_control_t dual_control;
dual_input_t dual_inputs[2];
float dual_battery;
volatile uint32_t dual_isr_max_cycles,dual_isr_overruns;
volatile uint32_t dual_adc_frames,dual_adc_errors,dual_adc_discarded,dual_adc_skipped;
volatile uint32_t dual_adc_period_us,dual_adc_min_period_us,dual_adc_max_period_us,dual_adc_max_cycles;
static const char *input;static unsigned position;static char output[400];static bool emergency,pending,reset;
static uint32_t tick=100;
uint32_t HAL_GetTick(void) { return tick; }
bool dualAppUpdatePending(void) { return pending; }
void dualAppRequestReset(void) { reset=true; }
bool rttTransportTakeEmergencyStop(void) { bool v=emergency;emergency=false;return v; }
bool rttTransportWrite(const uint8_t *p,uint32_t n) { assert(n<sizeof output);memcpy(output,p,n);output[n]=0;return true; }
bool rttTransportReadByte(uint8_t *v) { if(!input[position])return false;*v=(uint8_t)input[position++];return true; }
static void request(const char *text) { input=text;position=0;output[0]=0;dualServiceProcess(); }
static void testObserver(void) {
  dual_control_t control={0};
  dual_input_t in[2]={0};
  int16_t applied[2]={150,-150};
  control.gui.source=DBG_ATLAS;
  for(unsigned i=0;i<2;i++) {
    control.gui.axis[i].mode=DBG_ANGLE;
    control.axis[i].rad_per_count=-6.28318530718f/360000.f;
    control.axis[i].output=i?-.15f:.15f;
    in[i].current_valid=true;
    in[i].current=i?.2f:.5f;
  }
  dual_control_t before=control;
  uint32_t value;
  for(unsigned n=0;n<=4012;n++) {
    for(unsigned i=0;i<2;i++) {
      in[i].count=(int32_t)n*(i?40:-40);
      in[i].adc_us=n*500;in[i].adc_sequence=n;
    }
    in[0].current_valid=n!=12;
    dualObserverTick(&control,in,applied,24,n*500+10);
    assert(!dualObserverRead(0,0,&value));
    assert(memcmp(&control,&before,sizeof control)==0);
  }
  control.gui.source=DBG_NONE;
  dualObserverTick(&control,in,applied,24,2010000);
  assert(dualObserverRead(0,4,&value) && value==1003);
  assert(dualObserverRead(0,5,&value) && value==1000);
  assert(dualObserverRead(0,6,&value) && value==1);
  assert(dualObserverRead(1,6,&value) && value==0);
  assert(dualObserverRead(0,OBS_HEAD,&value) && value==8000);
  assert(dualObserverRead(0,OBS_HEAD+3,&value) && value==0x80008000U);
  assert(dualAppDebugRpc(DBG_CAN,124,DBG_AXIS,0,OBS_WORD_BASE+5010,&value)==DBG_OK);
  assert((int16_t)value==800 && (int16_t)(value>>16)==340);
  assert(dualObserverRead(1,5010,&value) && (int16_t)value==-800 && (int16_t)(value>>16)==40);
  assert(dualObserverRead(0,5012,&value) && value==0);
  assert(!dualObserverRead(0,5028,&value) && !dualObserverRead(2,0,&value));
}
int main(void) {
  testObserver();
  dualSettingsInit();dual_settings_t settings=*dualSettingsGet();settings.axis[0].lut[0]=1;
  assert(dualSettingsStage(&settings));dualControlInit(&dual_control,&settings,0);
  /* 読出し・不正コマンド・DOWN1が出力や設定を停止/変更しないことも検証する。 */
  dual_control.axis[0].output=.1f;dual_control_t before=dual_control;
  request("D4 1 0 0 0\n");assert(strstr(output,"\"ok\":1") && strstr(output,"\"read_only\":true") && strstr(output,"\"settings_size\":1192"));
  request("D4 2 1 0 0\n");assert(strstr(output,"\"error\":0"));
  request("D4 3 9 0 64\n");assert(strstr(output,"\"offset\":64") && strstr(output,"01000000"));
  for(unsigned op=2;op<=50;op++) {
    if(op==9)continue;
    char line[80];snprintf(line,sizeof line,"D4 4 %u 0 0\n",op);request(line);
    assert(strstr(output,"\"ok\":0"));assert(!memcmp(&dual_control,&before,sizeof before));
    assert(!memcmp(dualSettingsGet(),&settings,sizeof settings));
  }
  request("D4 5 40 0 257 00000000\n");assert(strstr(output,"\"ok\":0"));
  emergency=true;dualServiceTick(100);assert(!emergency && !memcmp(&dual_control,&before,sizeof before));
  uint32_t value=0;
  assert(dualAppDebugRpc(DBG_CAN,1,DBG_INFO,0,0,&value)==DBG_OK && value==DUAL_HW);
  for(unsigned op=1;op<=32;op++) {
    if(op==DBG_AXIS || op==DBG_BOARD || op==DBG_RESET)continue;
    assert(dualAppDebugRpc(DBG_CAN,1,op,0,0,&value)==DBG_BAD_COMMAND);
  }
  assert(dualAppDebugRpc(DBG_RTT,1,DBG_RESET,0,0,&value)==DBG_BAD_COMMAND && !reset);
  assert(dualAppDebugRpc(DBG_RTT,1,33,0,0,&value)==DBG_BAD_STATE);
  dual_control.axis[0].output=0;
  assert(dualAppDebugRpc(DBG_CAN,1,33,0,1,&value)==DBG_BAD_STATE); /* Host flash save deliberately fails. */
  assert(dualSettingsGet()->board_id==DUAL_BOARD_UNASSIGNED && !reset);
  assert(dualAppDebugRpc(DBG_CAN,1,34,0,7,&value)==DBG_BAD_COMMAND);
  assert(dualAppDebugRpc(DBG_CAN,1,35,0,1000,&value)==DBG_BAD_COMMAND);
  assert(dualAppDebugRpc(DBG_CAN,1,36,0,8,&value)==DBG_LIMIT);
  assert(dualAppDebugRpc(DBG_CAN,1,36,0,4,&value)==DBG_BAD_STATE);
  assert(dualSettingsGet()->axis[0].motor_direction==1);
  dual_control.gui.axis[0].mode=DBG_ANGLE;
  dual_control.axis[0].output=.1f;
  dual_steering_t gains={25.0f,0,.01f,50,16,0};
  uint32_t words[4];memcpy(words,&gains,sizeof words);
  assert(dualAppDebugRpc(DBG_CAN,1,DBG_STAGE_STEERING,0,words[0],&value)==DBG_OK);
  assert(dualAppDebugRpc(DBG_CAN,1,DBG_APPLY_STEERING,0,0,&value)==DBG_BAD_STATE);
  assert(dualAppDebugRpc(DBG_CAN,2,DBG_STAGE_STEERING,1,words[1],&value)==DBG_BAD_STATE);
  for(unsigned i=1;i<4;i++) assert(dualAppDebugRpc(DBG_CAN,1,DBG_STAGE_STEERING,1,words[i],&value)==DBG_OK);
  assert(dualAppDebugRpc(DBG_CAN,1,DBG_APPLY_STEERING,0,dualCrc(words,sizeof words),&value)==DBG_OK);
  assert(dualSettingsGet()->steering[0].kp==25.0f && dualSettingsGet()->steering[1].kd==.01f);
  assert(dual_control.axis[0].output==.1f && !reset);
  tick=1000;assert(!dualServiceSteeringSaveDue(tick));
  dual_control.gui.axis[0].mode=DBG_IDLE;dual_control.axis[0].output=0;
  assert(dualServiceSteeringSaveDue(tick));dualServiceSaveSteering();
  assert(dualAppDebugRpc(DBG_CAN,1,DBG_READ_STEERING,0,4,&value)==DBG_OK && value==2);
  gains.kp=NAN;memcpy(words,&gains,sizeof words);
  for(unsigned i=0;i<4;i++) assert(dualAppDebugRpc(DBG_CAN,1,DBG_STAGE_STEERING,i!=0,words[i],&value)==DBG_OK);
  assert(dualAppDebugRpc(DBG_CAN,1,DBG_APPLY_STEERING,0,dualCrc(words,sizeof words),&value)==DBG_LIMIT);
  assert(dualSettingsGet()->steering[0].kp==25.0f);
  gains.kp=FLT_MAX;assert(!dualSteeringValid(&gains));
  gains.kp=.5f;gains.kd=.5f;gains.deadband=1;assert(dualSteeringValid(&gains));
  gains.ki=.001f;assert(!dualSteeringValid(&gains));
  assert(dualAppDebugRpc(DBG_CAN,1,DBG_RESET,0,0,&value)==DBG_OK && reset);
  pending=true;assert(dualAppDebugRpc(DBG_CAN,1,DBG_INFO,0,0,&value)==DBG_BUSY);
  puts("RTT read-only: all legacy writes/drive rejected, LUT read and CAN maintenance guards passed");
}
