/* Atlas CANの割込入口・2 kHz制御・500 Hz最新値送信と既存FW更新を管理する。 */
#include <string.h>
#include <math.h>

#include "dual_app.h"
#include "dual_atlas.h"
#include "dual_observer.h"
#include "dual_switches.h"
#include "dual_debug_control.h"
#include "dual_diagnostics.h"
#include "fw_update.h"
#include "rtt_transport.h"
#include "ofw.h"
extern const uint8_t fw_build_id;
__attribute__((section(".fwvr"), used)) const uint32_t fw_version[2] = {0x52565746U, (uint32_t)&fw_build_id};
static volatile bool ofw_requested;
static uint32_t version[2][2];
__attribute__((section(".hardware"), used)) const uint32_t dual_image_identity[2] = {DUAL_HW, UPDATE_FORMAT};
dual_control_t dual_control;
dual_input_t dual_inputs[2];
bool dual_can_active;
volatile uint32_t dual_rx_count, dual_rx_fault;
typedef struct
{
  uint32_t at;
  uint16_t id;
  uint8_t length, data[8];
} rx_t;
static rx_t rx[32];
static volatile uint32_t rx_write, rx_read;
static volatile bool update_requested, reset_requested;
static volatile uint8_t update_query;
static volatile uint32_t reset_at;
static bool ready;
static dual_atlas_t atlas;
typedef struct { uint8_t data[8]; } debug_rx_t;
static debug_rx_t debug_rx[8];
static volatile uint32_t debug_write,debug_read;
static volatile bool debug_overflow, bus_off;


void Error_Handler(void)
{
  dualBoardSafe();
  __disable_irq();
  for (;;) {
  }
}
void HAL_MspInit(void)
{
  __HAL_RCC_SYSCFG_CLK_ENABLE();
  __HAL_RCC_PWR_CLK_ENABLE();
  HAL_PWREx_DisableUCPDDeadBattery();
}
void SysTick_Handler(void)
{
  HAL_IncTick();
}
void HardFault_Handler(void)
{
  Error_Handler();
}
void MemManage_Handler(void)
{
  Error_Handler();
}
void BusFault_Handler(void)
{
  Error_Handler();
}
void UsageFault_Handler(void)
{
  Error_Handler();
}
void NMI_Handler(void)
{
  Error_Handler();
}
void FDCAN1_IT0_IRQHandler(void)
{
  HAL_FDCAN_IRQHandler(&dual_can);
}
void HAL_FDCAN_ErrorStatusCallback(FDCAN_HandleTypeDef * h, uint32_t flags)
{
  if (h == &dual_can && dual_can_active && (flags & FDCAN_IT_BUS_OFF)) bus_off = true;
}
void HAL_FDCAN_RxFifo0Callback(FDCAN_HandleTypeDef * h, uint32_t flags)
{
  if (h != &dual_can) return;
  if (flags & FDCAN_IT_RX_FIFO0_MESSAGE_LOST) { dualDiagnosticCanLost();if(dual_control.gui.source==DBG_CAN)debug_overflow=true; }
  if (dual_can_active && (flags & FDCAN_IT_RX_FIFO0_MESSAGE_LOST)) dual_rx_fault = 1;
  for (unsigned n = 0; n < 3 && HAL_FDCAN_GetRxFifoFillLevel(h, FDCAN_RX_FIFO0); n++) {
    FDCAN_RxHeaderTypeDef hdr;
    uint8_t bytes[64];
    if (HAL_FDCAN_GetRxMessage(h, FDCAN_RX_FIFO0, &hdr, bytes) != HAL_OK) break;
    dual_rx_count++;
#if DUAL_NO_MOTOR_TEST
    continue; /* Observe commands, reset and update frames without executing them. */
#endif
    if(hdr.IdType==FDCAN_STANDARD_ID && hdr.RxFrameType==FDCAN_DATA_FRAME && hdr.FDFormat==FDCAN_CLASSIC_CAN &&
       hdr.Identifier==0x5d0U+dualSettingsOffset() && hdr.DataLength==FDCAN_DLC_BYTES_8 && bytes[0]==0xd4 && bytes[1]<=DBG_READ_STEERING) {

      if(debug_write-debug_read>=8) debug_overflow=true;
      else { memcpy(debug_rx[debug_write&7].data,bytes,8);__DMB();debug_write++; }
      continue;
    }
    if (hdr.IdType != FDCAN_STANDARD_ID || hdr.RxFrameType != FDCAN_DATA_FRAME || hdr.FDFormat != FDCAN_CLASSIC_CAN) continue;
    uint32_t id = hdr.Identifier - dualSettingsOffset(), len = hdr.DataLength;
    if (len == 8 && dualSettingsBoardId()<=1) {
      if (hdr.Identifier==0x611 && bytes[0]==32+dualSettingsBoardId() && bytes[1]<=1 &&
          !(bytes[2]|bytes[3]|bytes[4]|bytes[5]|bytes[6]|bytes[7])) {
        update_query=0x80+bytes[1];
        continue;
      }
      if (version[1][1] && ofwEnter(hdr.Identifier, bytes, dualSettingsBoardId())) {
        ofw_requested=update_requested=true;
        dualBoardSafe();
        continue;
      }
    }
    if (id == 0x600 && len == 8 && !(bytes[1] | bytes[2] | bytes[3] | bytes[4] | bytes[5] | bytes[6] | bytes[7])) {
      if (bytes[0] == UPDATE_ENTER) {
        update_requested = true;
        dualBoardSafe();
      } else if (bytes[0] >= UPDATE_INFO && bytes[0] <= UPDATE_HARDWARE)
        update_query = bytes[0];
      continue;
    }
    if (!dual_can_active) continue;
    unsigned first=dualSettingsBoardId()*2U;
    uint16_t raw_id=(uint16_t)hdr.Identifier;
    if(!((raw_id==0 && len==8) ||
         ((raw_id==0x120U+first || raw_id==0x130U+first) && len==8) ||
         (raw_id==0x350U+first && len==2))) continue;
    rx_t e={.at=HAL_GetTick(),.id=raw_id,.length=(uint8_t)len};
    memcpy(e.data,bytes,len);
    if (rx_write - rx_read >= 32) {
      dual_rx_fault = 1;
      continue;
    }
    rx[rx_write & 31] = e;
    __DMB();
    rx_write++;
  }
}
void TIM6_DAC_IRQHandler(void)
{
  TIM6->SR = 0;
  if (!ready) return;
  uint32_t start = DWT->CYCCNT, now = HAL_GetTick();
  dualServiceTick(now);
  if(debug_overflow) { debug_overflow=false;if(dual_control.gui.source==DBG_CAN)dualControlFault(&dual_control,DUAL_ERR_CAN,255,now); }

  if (reset_requested || update_requested) {
    dualControlUpdate(&dual_control, HAL_GetTick());
    rx_read = rx_write;
  }
  if (dual_rx_fault && dual_can_active && dual_control.mode != DUAL_UPDATING) {
    dual_rx_fault = 0;
    dualControlFault(&dual_control, DUAL_ERR_CAN, 255, now);
  }
  dualObserverBeforeAcquire(dual_inputs);
  dualBoardAcquire(dual_inputs, dualSettingsGet(), now);
  for (unsigned n = 0; n < 32 && rx_read != rx_write; n++) {
    rx_t e = rx[rx_read & 31];
    __DMB();
    rx_read++;
    if(!dualAppUpdatePending()) (void)dualAtlasReceive(&atlas,&dual_control,dualSettingsGet(),dual_inputs,e.id,e.data,e.length,e.at,now);
  }
  /* Bus Off中の指令は再利用しない。共通異常の受信処理後にCAN復帰を開始する。 */
  if(bus_off && dual_can_active && !dualAppUpdatePending()) {
    bus_off = false;
    dualAtlasBusOff(&atlas,&dual_control,now);
    CLEAR_BIT(dual_can.Instance->CCCR, FDCAN_CCCR_INIT);
  }
  if(dual_can_active && !dualAppUpdatePending())
    dualAtlasBeforeTick(&atlas,&dual_control,dualSettingsGet(),dual_inputs,now,
                        dualSwitchMask(GPIOC->IDR,GPIOA->IDR));
  dualControlTick(&dual_control, dualSettingsGet(), dual_inputs, now, dualBoardMicros());
  if(dual_can_active) dualAtlasAfterTick(&atlas,&dual_control,dual_inputs,now);
  dualBoardOutput(&dual_control);
  dualObserverTick(&dual_control,dual_inputs,dual_observed_duty,dual_battery,dual_control.last_us);
  dual_isr_cycles = DWT->CYCCNT - start;
  if (dual_isr_cycles > dual_isr_max_cycles) dual_isr_max_cycles = dual_isr_cycles;
  if (dual_isr_cycles > 21000U) dual_isr_overruns++;
  if (dual_isr_cycles >= 84000U && (dual_control.mode == DUAL_NORMAL || dual_control.gui.source || dual_control.debug_duty || calibrationMotionActive(&dual_control.calibration))) {
    dualControlFault(&dual_control, DUAL_ERR_DELAY, 255, now);
    dualBoardOutput(&dual_control);
  }
}
void dualAppRequestUpdate(void)
{
  update_requested = true;
}
bool dualAppUpdatePending(void)
{
  return update_requested || reset_requested;
}
void dualAppRequestReset(void)
{
  dualControlUpdate(&dual_control,HAL_GetTick());
  dualBoardOutput(&dual_control);
  dualBoardSafe();
  reset_at=HAL_GetTick()+20U; /* Allow CAN/RTT acknowledgement to leave before reset. */
  reset_requested=true;
}
void dualAppDiscardCommands(void)
{
  uint32_t irq = __get_PRIMASK();
  __disable_irq();
  rx_read = rx_write;
  __DMB();
  __set_PRIMASK(irq);
}
void dualAppSetCan(bool active)
{
#if DUAL_NO_MOTOR_TEST
  active = false;
#endif
  dualBoardTimer(false);
  dualControlStop(&dual_control, dualSettingsGet(), HAL_GetTick());
  dualBoardOutput(&dual_control);
  dual_can_active = false;
  HAL_NVIC_DisableIRQ(FDCAN1_IT0_IRQn);
  rx_read = rx_write = 0;
  dual_rx_fault = 0;
  bus_off = false;
  update_query = 0;
  dualBoardCan(active, dualSettingsOffset());
  dual_can_active = active;
  dual_control.timing_valid = false;
  dualBoardTimer(true);
}
typedef struct { uint16_t id;uint8_t len,data[8];uint32_t at;bool pending; } tx_t;
static tx_t tx[4];
static void publish(unsigned slot,uint16_t id,const uint8_t *data,unsigned len,uint32_t now) {
  tx[slot].id=id;tx[slot].len=(uint8_t)len;tx[slot].at=now;
  memcpy(tx[slot].data,data,len);tx[slot].pending=true;
}
static void telemetry(uint32_t now) {
  static bool new_temperature;
  static uint32_t fast,slow,cal_at;static uint16_t reported_error;
  if(!dual_can_active || dualSettingsBoardId()>1) { memset(tx,0,sizeof tx);return; }
  unsigned first=dualSettingsBoardId()*2;
  if(now-fast>=2) {
    fast=now;uint8_t data[8];
    uint32_t irq=__get_PRIMASK();__disable_irq();
    dualAtlasFeedback(&atlas,&dual_control,dual_inputs,now,data);
    __set_PRIMASK(irq);publish(1,0x230U+first,data,8,now);
  }
  if(now-slow>=1000) {
    slow=now;uint8_t temp[6];
    uint32_t irq=__get_PRIMASK();__disable_irq();
    dualAtlasTemperature(dual_inputs,dual_battery,temp);
    __set_PRIMASK(irq);
    publish(2,0x290U+first,temp,6,now);
    new_temperature=true;
  }
  /* 温度・高速帰還と同時に集中しないよう周期をずらす。再送は蓄積せず毎回状態を取得する。 */
  if(now-cal_at>=199U && now!=slow) {
    cal_at=now;
    uint8_t cal[8];
    uint32_t irq=__get_PRIMASK();__disable_irq();
    dualAtlasCalibration(&atlas,&dual_control,dualSettingsGet(),cal);
    __set_PRIMASK(irq);
    publish(3,0x510U+first,cal,8,now);
  }
  if(dual_control.error && !reported_error && !atlas.remote_error) {
    uint8_t data[8]={0};uint16_t node=(uint16_t)(first+(dual_control.fault_axis<2?dual_control.fault_axis:0));
    uint16_t error=dual_control.error;
    memcpy(data,&node,2);memcpy(data+2,&error,2);publish(0,0,data,8,now);
    reported_error=error;
  }
  /* エラーを先に送る。高速値は置換し、遅延したフレームを蓄積しない。 */
  for(unsigned i=0;i<4;i++) {
    if(!tx[i].pending) continue;
    if(i && now-tx[i].at>=(i==1?2U:1000U)) { tx[i].pending=false;continue; }
    if(i==2) {
      tx[i].pending=!dualBoardTemperatureDone(tx[i].id,tx[i].data,dualBoardMicros(),new_temperature);
      new_temperature=false;
      continue;
    }
    if(!dualBoardCanSend(tx[i].id,tx[i].data,tx[i].len)) return;
    tx[i].pending=false;
  }
}
static void debugCanProcess(uint32_t now) {
  static uint8_t last[8],answer[8];static bool cached,pending;static uint32_t answer_at;
  if(reset_requested && answer[1]==(DBG_RESET|0x80U)) {
    if(pending) pending=!dualBoardResetAckDone(0x5d1+dualSettingsOffset(),answer,dualBoardMicros(),false);
    return;
  }
  if(pending) {
    if(now-answer_at>=100 || dualBoardCanSend(0x5d1+dualSettingsOffset(),answer,8)) pending=false;
    else return;
  }
  if(debug_read!=debug_write) {
    uint8_t request[8];memcpy(request,debug_rx[debug_read&7].data,8);__DMB();debug_read++;
    if(!cached || memcmp(request,last,8)) {
      uint32_t value,response=0;memcpy(&value,request+4,4);
      bool maintenance=request[1]==DBG_RESET || (request[1]>=DBG_SET_BOARD_ID && request[1]<=DBG_SET_POLARITY);
      uint32_t irq=__get_PRIMASK();
      if(maintenance) dualBoardTimer(false);else __disable_irq();
      uint8_t code=dualAppDebugRpc(DBG_CAN,request[2]>>1,request[1],request[2]&1U,value,&response);
      if(maintenance) { dualBoardOutput(&dual_control);dual_control.timing_valid=false;dualBoardTimer(true); }
      else __set_PRIMASK(irq);
      answer[0]=0xd4;answer[1]=request[1]|(code==DBG_OK?0x80:0x40);answer[2]=request[2];answer[3]=request[3];
      if(code!=DBG_OK) response=code;
      memcpy(answer+4,&response,4);memcpy(last,request,8);cached=true;
    }
    if(answer[1]==(DBG_RESET|0x80U)) {
      pending=!dualBoardResetAckDone(0x5d1+dualSettingsOffset(),answer,dualBoardMicros(),true);
    } else {
      pending=true;answer_at=now;
    }
  }
}
static void updateProcess(void)
{
  if (reset_requested || update_requested) {
    if(reset_requested && reset_at && (int32_t)(HAL_GetTick()-reset_at)<0) return;
    dualBoardTimer(false);
    dualControlUpdate(&dual_control, HAL_GetTick());
    dualBoardOutput(&dual_control);
    dualBoardSafe();
    if (update_requested) {
      __HAL_RCC_PWR_CLK_ENABLE();
      HAL_PWR_EnableBkUpAccess();
      __HAL_RCC_RTCAPB_CLK_ENABLE();
      TAMP->BKP0R = ofw_requested ? OFW_REQUEST : FW_UPDATE_BOOT_REQUEST;
    }
    __DSB();
    NVIC_SystemReset();
  }
  if (update_query>=0x80) {
    unsigned page=update_query & 1;
    if (dualBoardCanSend((page ? 0x6a0 : 0x660)+32+dualSettingsBoardId(), (uint8_t *)version[page], 8)) update_query=0;
  } else if (update_query) {
    uint8_t op = update_query, reply[8] = {op, 0, 0, 0, 0, 0, 0, 0};
    uint32_t value = UPDATE_APP_SIZE;
    const update_metadata_t * m = (const void *)UPDATE_META_ADDRESS;
    if (op == UPDATE_HARDWARE)
      value = DUAL_HW;
    else if (op != UPDATE_INFO) {
      value = op == UPDATE_IMAGE_SIZE ? m->size : m->crc;
      if (m->magic != UPDATE_MAGIC || m->reserved[0] != DUAL_HW || m->reserved[1] != UPDATE_FORMAT) reply[1] = UPDATE_BAD_STATE;
    }
    memcpy(reply + 4, &value, 4);
    if (dualBoardCanSend(0x602 + dualSettingsOffset(), reply, 8)) update_query = 0;
  }
}
int main(void)
{
  dualBoardSafe();
  HAL_Init();
  dualBoardClock();
  const update_metadata_t *meta=(const void *)UPDATE_META_ADDRESS;
  if (meta->size>=0x408 && meta->size<=UPDATE_APP_SIZE && meta->size_inverse==~meta->size) {
    version[0][0]=(uint32_t)&fw_build_id;
    version[0][1]=ofwCrc((const uint8_t *)UPDATE_APP_ADDRESS, meta->size);
    version[1][0]=meta->size;
    version[1][1]=*(const volatile uint32_t *)0x0800020C == OFW_MARK;
  }
  dualSettingsInit();
  const char *id_result = dualBoardBootId();
  rttTransportInit();
  dualBoardInit();
  dual_inputs[0].temperature = dual_inputs[1].temperature = NAN;
  dualControlInit(&dual_control, dualSettingsGet(), HAL_GetTick());
  dualAtlasInit(&atlas);
  dual_can_active=dualSettingsBoardId()<=1 && !DUAL_NO_MOTOR_TEST;
  dualBoardCan(true, dualSettingsOffset());
  dualDiagnosticInit(id_result);
  ready = true;
  dualBoardTimer(true);
  for (;;) {
    updateProcess();
    dualServiceProcess();
    debugCanProcess(HAL_GetTick());
    if(dualServiceSteeringSaveDue(HAL_GetTick())) {
      dualBoardTimer(false);
      dualServiceSaveSteering();
      dual_control.timing_valid=false;
      dualBoardTimer(true);
    }
    if(!reset_requested) telemetry(HAL_GetTick());
    dualBoardSlow(HAL_GetTick(), dual_inputs);
    dualDiagnosticProcess(HAL_GetTick(), &atlas);
  }
}
