/* CAN更新要求を記録し、制御を停止してからブートローダーへ再起動する。 */
#include "fw_update.h"

#include <string.h>

#include "can_control.h"
#include "device_settings.h"
#include "fdcan.h"
#include "main.h"
#include "update_protocol.h"
static volatile bool requested;
static uint16_t offset;
static volatile uint8_t query;
void fwUpdateInit(void)
{
  requested = false;
  query = 0U;
  offset = deviceSettingsCanOffset();
}
bool fwUpdateHandleCan(uint32_t id, const uint8_t * data, uint8_t length)
{
  static const uint8_t enter[8] = {1U, 0U, 0U, 0U, 0U, 0U, 0U, 0U};
  if (id != FW_UPDATE_CONTROL_ID + offset) return false;
  if (data != NULL && length == 8U && memcmp(data, enter, 8U) == 0) requested = true;
  if (data != NULL && length == 8U && data[0] >= UPDATE_INFO && data[0] <= UPDATE_IMAGE_CRC && memcmp(data + 1, enter + 1, 7U) == 0) query = data[0];
  return true;
}
bool fwUpdateIsPending(void)
{
  return requested;
}
void fwUpdateProcess(void)
{
  if (query != 0U) {
    uint32_t primask = __get_PRIMASK();
    __disable_irq();
    uint8_t opcode = query;
    query = 0U;
    __set_PRIMASK(primask);
    const update_metadata_t * m = (const void *)UPDATE_META_ADDRESS;
    uint8_t reply[8] = {opcode, UPDATE_OK, 0U, 0U, 0U, 0U, 0U, 0U};
    uint32_t value = UPDATE_APP_SIZE;
    if (opcode != UPDATE_INFO) {
      if (
        m->magic != UPDATE_MAGIC || m->magic_inverse != ~UPDATE_MAGIC || m->size < 8U || m->size > UPDATE_APP_SIZE || m->size_inverse != ~m->size || m->crc_inverse != ~m->crc ||
        m->reserved[0] != 0U || m->reserved[1] != 0U)
        reply[1] = UPDATE_BAD_STATE;
      value = opcode == UPDATE_IMAGE_SIZE ? m->size : m->crc;
    }
    memcpy(reply + 4, &value, 4U);
    if (!canSendStd((uint16_t)(FW_UPDATE_REPLY_ID + offset), reply, 8U)) {
      primask = __get_PRIMASK();
      __disable_irq();
      if (query == 0U) query = opcode;
      __set_PRIMASK(primask);
    }
  }
  if (!requested) return;
  canControlSetMaintenance(true);
  if (!canControlIsStopped()) return;
  __HAL_RCC_PWR_CLK_ENABLE();
  HAL_PWR_EnableBkUpAccess();
  __HAL_RCC_RTCAPB_CLK_ENABLE();
  TAMP->BKP0R = FW_UPDATE_BOOT_REQUEST;
  __DSB();
  NVIC_SystemReset();
}
