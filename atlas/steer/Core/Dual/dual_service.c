/* RTTの限定読出しとCANの個体設定。RTTから駆動・設定書込み・制御権取得を行わない。 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef DUAL_SERVICE_HOST_TEST
#include "dual_service_test_hal.h"
#else
#include "dual_app.h"
#include "rtt_transport.h"
#endif
#include "dual_debug_control.h"
#include "dual_observer.h"
static char line[128];
static unsigned used;
static bool overflow;
static struct {
  uint32_t words[4], started;
  uint8_t token, parts;
} steering_write;
static uint32_t steering_changed_at;
enum { STEERING_SAVED, STEERING_PENDING, STEERING_SAVE_FAILED };
static uint8_t steering_save_status;

static bool steeringSaveAllowed(void) {
  return !dual_control.error && !dual_control.axis[0].output && !dual_control.axis[1].output &&
         dual_control.gui.axis[0].mode==DBG_IDLE && dual_control.gui.axis[1].mode==DBG_IDLE;
}

bool dualServiceSteeringSaveDue(uint32_t now) {
  return steering_save_status==STEERING_PENDING && now-steering_changed_at>=800U &&
         !dualAppUpdatePending() && steeringSaveAllowed();
}

void dualServiceSaveSteering(void) {
  if(!dualServiceSteeringSaveDue(HAL_GetTick())) return;
  steering_save_status=dualSettingsSave()?STEERING_SAVED:STEERING_SAVE_FAILED;
}

static uint8_t steeringRpc(uint8_t token,unsigned op,unsigned axis,uint32_t value,uint32_t *reply_value) {
  if(!token || axis>=2) return DBG_BAD_COMMAND;
  if(op==DBG_READ_STEERING) {
    if(value==4) { *reply_value=steering_save_status;return DBG_OK; }
    if(value>4) return DBG_LIMIT;
    const uint8_t *data=(const void *)&dualSettingsGet()->steering[axis];
    memcpy(reply_value,data+4*value,4);
    return DBG_OK;
  }
  if(dual_control.error) return DBG_BAD_STATE;
  for(unsigned i=0;i<2;i++) {
    uint8_t mode=dual_control.gui.axis[i].mode;
    if(mode!=DBG_IDLE && mode!=DBG_ANGLE) return DBG_BAD_STATE;
  }
  uint32_t now=HAL_GetTick();
  if(op==DBG_STAGE_STEERING && axis==0) {
    steering_write.words[0]=value;
    steering_write.started=now;
    steering_write.token=token;
    steering_write.parts=1;
    *reply_value=value;
    return DBG_OK;
  }
  if(steering_write.token!=token || now-steering_write.started>=2000U) return DBG_BAD_STATE;
  if(op==DBG_STAGE_STEERING) {
    if(!steering_write.parts || steering_write.parts>=4) return DBG_BAD_STATE;
    steering_write.words[steering_write.parts++]=value;
    *reply_value=value;
    return DBG_OK;
  }
  if(axis || steering_write.parts!=4) return DBG_BAD_STATE;
  steering_write.parts=0;
  if(dualCrc(steering_write.words,sizeof steering_write.words)!=value) return DBG_LIMIT;
  dual_steering_t profile;
  memcpy(&profile,steering_write.words,sizeof profile);
  if(!dualSteeringValid(&profile)) return DBG_LIMIT;
  const dual_steering_t *active=dualSettingsGet()->steering;
  if(memcmp(&active[0],&profile,sizeof profile) || memcmp(&active[1],&profile,sizeof profile)) {
    dualSettingsSetSteering(&profile);
    dual_control.gui.axis[0].steering_integral=0;
    dual_control.gui.axis[1].steering_integral=0;
    steering_save_status=STEERING_PENDING;
    steering_changed_at=now;
  } else if(steering_save_status==STEERING_SAVE_FAILED) {
    steering_save_status=STEERING_PENDING;
    steering_changed_at=now;
  }
  *reply_value=value;
  return DBG_OK;
}
static void reply(unsigned seq,bool ok,const char *data) {
  char out[320];int n=snprintf(out,sizeof out,"{\"v\":3,\"seq\":%u,\"ok\":%u,%s}\n",seq,ok?1:0,data);
  if(n>0 && (size_t)n<sizeof out) (void)rttTransportWrite((const uint8_t *)out,(uint32_t)n);
}
void dualServiceTick(uint32_t now) {
  /* 廃止したDOWN1緊急停止を読み捨てる。RTTの接続/切断で通常CANを変更しない。 */
  (void)rttTransportTakeEmergencyStop();(void)now;
}
uint8_t dualAppDebugRpc(uint8_t source,uint8_t token,unsigned op,unsigned axis,uint32_t value,uint32_t *reply_value) {
  if(dualAppUpdatePending()) return DBG_BUSY;
  if(source!=DBG_CAN && source!=DBG_RTT) return DBG_BAD_COMMAND;
  if(op==DBG_INFO) { *reply_value=DUAL_HW;return DBG_OK; }
  if(op>=DBG_STAGE_STEERING && op<=DBG_READ_STEERING)
    return source==DBG_CAN ? steeringRpc(token,op,axis,value,reply_value) : DBG_BAD_COMMAND;
  if(op==DBG_SET_BOARD_ID || op==DBG_SET_POLARITY) {
    /* 同じ旧offsetの基板を複数接続しない。1台ずつUIDを確認して保存する。 */
    if(source!=DBG_CAN || !token || dual_control.error || dual_control.axis[0].output || dual_control.axis[1].output ||
       dual_control.gui.axis[0].mode || dual_control.gui.axis[1].mode) return DBG_BAD_STATE;
    dual_settings_t candidate=*dualSettingsGet();
    uint32_t old_id=candidate.board_id;
    int32_t old_mag=axis<2?candidate.axis[axis].magnetic_direction:1,old_encoder=axis<2?candidate.axis[axis].encoder_direction:1,old_motor=axis<2?candidate.axis[axis].motor_direction:1;
    if(op==DBG_SET_BOARD_ID) { if(value>1)return DBG_LIMIT;candidate.board_id=value; }
    if(op==DBG_SET_POLARITY) {
      if(axis>=2 || value>7)return DBG_LIMIT;
      candidate.axis[axis].magnetic_direction=(value&1)?-1:1;
      candidate.axis[axis].encoder_direction=(value&2)?-1:1;
      candidate.axis[axis].motor_direction=(value&4)?-1:1;
    }
    if(!dualSettingsStage(&candidate)) return DBG_BAD_STATE;
    if(!dualSettingsSave()) {
      candidate.board_id=old_id;
      if(axis<2) {
        candidate.axis[axis].magnetic_direction=old_mag;
        candidate.axis[axis].encoder_direction=old_encoder;candidate.axis[axis].motor_direction=old_motor;
      }
      (void)dualSettingsStage(&candidate);return DBG_BAD_STATE;
    }
    *reply_value=value;dualAppRequestReset();return DBG_OK;
  }
  if(op==DBG_RESET) {
    if(!token || source!=DBG_CAN || value!=0) return DBG_BAD_COMMAND;
    dualAppRequestReset();*reply_value=0;return DBG_OK;
  }
  if(op!=DBG_INFO && op!=DBG_AXIS && op!=DBG_BOARD) return DBG_BAD_COMMAND;
  if(op==DBG_AXIS && source==DBG_CAN && (value&0xffff0000U)==OBS_WORD_BASE) {
    if(axis>=2 || dual_control.axis[0].output || dual_control.axis[1].output)return DBG_BUSY;
    uint32_t index=value-OBS_WORD_BASE;
    if(index==10 || index==11) {
      *reply_value=index==10?dual_isr_max_cycles:dual_isr_overruns;
      return DBG_OK;
    }
    return dualObserverRead(axis,index,reply_value)?DBG_OK:DBG_BAD_STATE;
  }
  if(op==DBG_BOARD && value>=5) {
    switch(value) {
      case 20:*reply_value=dualSettingsBoardId();break;
      case 21:*reply_value=HAL_GetUIDw0();break;
      case 22:*reply_value=HAL_GetUIDw1();break;
      case 23:*reply_value=HAL_GetUIDw2();break;
      /* 旧ツールの照会にはFlash値ではなく通常FWの固定値を返す。 */
      case 24:*reply_value=3;break;
      case 25:*reply_value=1;break;
      case 26:case 27:*reply_value=DUAL_TRIAL_CURRENT_MA;break;
      case 28:case 29: {
        const dual_axis_settings_t *axis_settings=&dualSettingsGet()->axis[value-28];
        *reply_value=(axis_settings->magnetic_direction<0?1:0)|(axis_settings->encoder_direction<0?2:0)|(axis_settings->motor_direction<0?4:0);break;
      }
      case 30:*reply_value=2;break; /* floatゲイン・運転中反映に対応。 */
      case 18:*reply_value=dual_control.fault_axis;break;
      case 19:*reply_value=dual_control.mode;break;
      case 5:*reply_value=(uint32_t)(dual_battery*1000);break;
      case 6:*reply_value=dual_isr_max_cycles;break;
      case 7:*reply_value=dual_isr_overruns;break;
      case 8:*reply_value=dual_adc_frames;break;
      case 9:*reply_value=dual_adc_errors;break;
      case 10:*reply_value=dual_adc_discarded;break;
      case 11:*reply_value=dual_adc_skipped;break;
      case 12:*reply_value=dual_adc_period_us;break;
      case 13:*reply_value=dual_adc_min_period_us;break;
      case 14:*reply_value=dual_adc_max_period_us;break;
      case 17:*reply_value=dual_adc_max_cycles;break;
      case 15:case 16: {
        const dual_input_t *in=&dual_inputs[value-15];
        *reply_value=in->current_valid?(uint32_t)(int32_t)(in->current*1000):0x80000000U;
        break;
      }
      default:return DBG_BAD_COMMAND;
    }
    return DBG_OK;
  }
  return dualDebugCommand(&dual_control,dualSettingsGet(),dual_inputs,source,token,op,axis,value,HAL_GetTick(),reply_value);
}
static void command(char *p) {
  unsigned seq=0,op=0,axis=0;unsigned long arg=0;char tag[8]={0},extra;
  int fields=sscanf(p,"%7s %u %u %u %lu %c",tag,&seq,&op,&axis,&arg,&extra);
  if(fields!=5 || strcmp(tag,"D4") || axis>=2) { reply(seq,false,"\"error_text\":\"D4 seq op axis arg required\"");return; }
  if(op==0) {
    char data[240];
    snprintf(data,sizeof data,"\"hw\":%lu,\"axes\":2,\"settings_size\":%u,\"settings_version\":%u,\"offset\":%u,\"board_id\":%lu,\"uid\":[%lu,%lu,%lu],\"read_only\":true,\"control_hz\":2000",
      (unsigned long)DUAL_HW,(unsigned)sizeof(dual_settings_t),DUAL_SETTINGS_VERSION,dualSettingsOffset(),(unsigned long)dualSettingsBoardId(),
      (unsigned long)HAL_GetUIDw0(),(unsigned long)HAL_GetUIDw1(),(unsigned long)HAL_GetUIDw2());
    reply(seq,true,data);return;
  }
  if(op==9) {
    if(arg>=sizeof(dual_settings_t) || arg%32) { reply(seq,false,"\"error_text\":\"offset\"");return; }
    unsigned n=sizeof(dual_settings_t)-(unsigned)arg;if(n>32)n=32;
    char data[110],hex[65];const uint8_t *b=(const uint8_t *)dualSettingsGet()+arg;
    for(unsigned i=0;i<n;i++)snprintf(hex+i*2,3,"%02x",b[i]);
    snprintf(data,sizeof data,"\"offset\":%lu,\"hex\":\"%s\"",arg,hex);reply(seq,true,data);return;
  }
  if(op==1) {
    uint32_t irq=__get_PRIMASK();__disable_irq();
    uint16_t error=dual_control.error;uint8_t mode=dual_control.mode,fault=dual_control.fault_axis;
    uint32_t tick=dual_control.tick_count;__set_PRIMASK(irq);
    char data[120];snprintf(data,sizeof data,"\"error\":%u,\"mode\":%u,\"fault_axis\":%u,\"tick\":%lu",error,mode,fault,(unsigned long)tick);
    reply(seq,true,data);return;
  }
  reply(seq,false,"\"error_text\":\"RTT read-only: supported ops 0,1,9\"");
}
void dualServiceProcess(void) {
  uint8_t b;
  for(unsigned n=0;n<128 && rttTransportReadByte(&b);n++) {
    if(b=='\n') {
      if(!overflow) { line[used]=0;command(line); }
      else reply(0,false,"\"error_text\":\"line too long\"");
      used=0;overflow=false;
    } else if(b!='\r') {
      if(used+1<sizeof line && !overflow)line[used++]=(char)b;
      else { used=0;overflow=true; }
    }
  }
}
