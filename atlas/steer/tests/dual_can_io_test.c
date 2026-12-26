/* Reject invalid lengths and verify real TX header uses this HAL's unshifted DLC. */
#include "dual_can_test_hal.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static CanRegs regs;
static uint8_t payload[8];
FDCAN_HandleTypeDef dual_can={&regs};
uint32_t HAL_FDCAN_GetLatestTxFifoQRequestBuffer(const FDCAN_HandleTypeDef *h) {
 assert(h==&dual_can);return 2;
}
static unsigned free_slots=1,calls;static int result;
static FDCAN_TxHeaderTypeDef saved;
uint32_t HAL_FDCAN_GetTxFifoFreeLevel(FDCAN_HandleTypeDef *h) { assert(h==&dual_can);return free_slots; }
int HAL_FDCAN_AddMessageToTxFifoQ(FDCAN_HandleTypeDef *h,FDCAN_TxHeaderTypeDef *tx,uint8_t *data) {
 assert(h==&dual_can && data && tx->DataLength<=8);saved=*tx;memcpy(payload,data,tx->DataLength);calls++;return result;
}
int main(void) {
 uint8_t frame[8]={0xd4};
#if DUAL_NO_MOTOR_TEST
 assert(!dualBoardCanSend(0x5d1,frame,8) && calls==0);
 assert(dualBoardTemperatureDone(0x292,frame,0,true) && calls==0);
 assert(dualBoardResetAckDone(0x5d1,frame,0,true) && calls==0);
 (void)saved;(void)result;
#else
 assert(dualBoardCanSend(0x5d1,frame,8));assert(calls==1 && saved.Identifier==0x5d1 && saved.DataLength==8);
 assert(saved.IdType==FDCAN_STANDARD_ID && saved.FDFormat==FDCAN_CLASSIC_CAN);
 assert(!dualBoardCanSend(0x5d1,frame,9) && calls==1);
 free_slots=0;assert(!dualBoardCanSend(0x5d1,frame,8) && calls==1);
 free_slots=1;
 #define TEMP(t) dualBoardTemperatureDone(0x292,frame,t,t==0)
 assert(!TEMP(0) && calls==2 && saved.DataLength==6);
 regs.TXBRP=2;assert(!TEMP(100) && calls==2);
 regs.TXBRP=0;assert(!TEMP(200) && !TEMP(1569) && calls==2);
 assert(!TEMP(1570) && calls==3);
 assert(!TEMP(1700) && !TEMP(4290) && calls==4 && saved.DataLength==6);
 assert(TEMP(4500) && calls==4);
 assert(!TEMP(0));regs.TXBTO=2;assert(TEMP(150) && calls==5);
 free_slots=0;assert(!TEMP(0) && TEMP(10000) && calls==5);
 /* RESET応答の初回が調停負け。保留中と送信成功後は同じ応答を積まない。 */
 uint8_t ack[8]={0xd4,0x9f,0xf6,2};
 #define ACK(t) dualBoardResetAckDone(0x5e1,ack,(UINT32_MAX-500U)+(t),(t)==0)
 regs=(CanRegs){0};free_slots=1;calls=0;
 assert(!ACK(0) && calls==1 && saved.DataLength==8 && saved.Identifier==0x5e1);
 regs.TXBRP=2;assert(!ACK(2000) && calls==1);
 regs.TXBRP=0;assert(!ACK(2100) && !ACK(3469) && calls==1);
 assert(!ACK(3470) && calls==2 && !memcmp(payload,ack,8));
 regs.TXBTO=2;assert(ACK(3600) && calls==2);
 regs.TXBTO=0;calls=0;
 assert(!ACK(0) && !ACK(100) && !ACK(1470) && !ACK(1570));
 assert(!ACK(4160) && ACK(4260) && calls==3);
 free_slots=0;assert(!ACK(0) && ACK(10000) && calls==3);
 free_slots=1;result=1;assert(!dualBoardCanSend(0x5d1,frame,8));
#endif
 puts("CAN: installed HAL DLC, FIFO busy/error and no-motor inhibition passed");
}
