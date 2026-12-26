/* Classic CANの送信と、温度・電圧通知とRESET応答の完了確認・再試行を担当する。 */
#ifdef DUAL_CAN_HOST_TEST
#include "dual_can_test_hal.h"
#else
#include "dual_board.h"
#endif
#include "dual_build_config.h"
bool dualBoardCanSend(uint16_t id, const void * data, uint8_t length)
{
#if DUAL_NO_MOTOR_TEST
  (void)id;
  (void)data;
  (void)length;
  return false;
#else
  if (length > 8 || !HAL_FDCAN_GetTxFifoFreeLevel(&dual_can)) return false;
  FDCAN_TxHeaderTypeDef tx = {0};
  tx.Identifier = id;
  tx.IdType = FDCAN_STANDARD_ID;
  tx.TxFrameType = FDCAN_DATA_FRAME;
  tx.DataLength = (uint32_t)length;
  tx.ErrorStateIndicator = FDCAN_ESI_ACTIVE;
  tx.BitRateSwitch = FDCAN_BRS_OFF;
  tx.FDFormat = FDCAN_CLASSIC_CAN;
  return HAL_FDCAN_AddMessageToTxFifoQ(&dual_can, &tx, (uint8_t *)data) == HAL_OK;
#endif
}

/* 送信要求の受付後もTXBRPとTXBTOで結果を確認する。保留中の重複投入はしない。 */
typedef struct {
  uint32_t mask, first, wait_from;
  uint16_t delay;
  uint8_t attempts;
} retry_t;

static bool sendDone(retry_t *tx, uint16_t id, const uint8_t *data, uint8_t length,
                     uint32_t now, bool start)
{
#if DUAL_NO_MOTOR_TEST
  (void)tx; (void)id; (void)data; (void)length; (void)now; (void)start;
  return true;
#else
  if (start) *tx = (retry_t){.first=now, .wait_from=now};
  if (now - tx->first >= 10000U) return true;
  if (tx->mask) {
    if (dual_can.Instance->TXBRP & tx->mask) return false;
    if ((dual_can.Instance->TXBTO & tx->mask) || tx->attempts >= 3U) return true;
    /* 1 kHzのC610帰還と位相をずらす。 */
    tx->mask = 0;
    tx->wait_from = now;
    tx->delay = tx->attempts == 1U ? 1370U : 2590U;
    return false;
  }
  if (now - tx->wait_from >= tx->delay && dualBoardCanSend(id, data, length)) {
    tx->mask = HAL_FDCAN_GetLatestTxFifoQRequestBuffer(&dual_can);
    ++tx->attempts;
  }
  return false;
#endif
}

bool dualBoardTemperatureDone(uint16_t id, const uint8_t data[6], uint32_t now_us, bool start)
{
  static retry_t temperature;
  return sendDone(&temperature, id, data, 6, now_us, start);
}

/* RESET実行は1回のまま、再起動までの20 ms内に同一応答だけを再試行する。 */
bool dualBoardResetAckDone(uint16_t id, const uint8_t data[8], uint32_t now_us, bool start)
{
  static retry_t reset_ack;
  return sendDone(&reset_ack, id, data, 8, now_us, start);
}
