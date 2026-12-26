/* Minimal installed-HAL contract for exercising the actual CAN transmit boundary. */
#ifndef DUAL_CAN_TEST_HAL_H
#define DUAL_CAN_TEST_HAL_H
#include <stdint.h>
#include <stdbool.h>
typedef struct { uint32_t TXBRP,TXBTO; } CanRegs;
typedef struct { CanRegs *Instance; } FDCAN_HandleTypeDef;
uint32_t HAL_FDCAN_GetLatestTxFifoQRequestBuffer(const FDCAN_HandleTypeDef *h);
bool dualBoardResetAckDone(uint16_t id, const uint8_t data[8], uint32_t now_us, bool start);
bool dualBoardTemperatureDone(uint16_t id, const uint8_t data[6], uint32_t now_us, bool start);
typedef struct { uint32_t Identifier,IdType,TxFrameType,DataLength,ErrorStateIndicator,BitRateSwitch,FDFormat; } FDCAN_TxHeaderTypeDef;
extern FDCAN_HandleTypeDef dual_can;
#define FDCAN_STANDARD_ID 0U
#define FDCAN_DATA_FRAME 0U
#define FDCAN_ESI_ACTIVE 0U
#define FDCAN_BRS_OFF 0U
#define FDCAN_CLASSIC_CAN 0U
#define HAL_OK 0
uint32_t HAL_FDCAN_GetTxFifoFreeLevel(FDCAN_HandleTypeDef *h);
int HAL_FDCAN_AddMessageToTxFifoQ(FDCAN_HandleTypeDef *h,FDCAN_TxHeaderTypeDef *tx,uint8_t *data);
bool dualBoardCanSend(uint16_t id,const void *data,uint8_t length);
#endif
