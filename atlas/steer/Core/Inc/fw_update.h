/* CAN更新への停止・再起動要求をISRとmainの間で受け渡す。 */
#ifndef FW_UPDATE_H
#define FW_UPDATE_H
#include <stdbool.h>
#include <stdint.h>
#define FW_UPDATE_CONTROL_ID 0x600U
#define FW_UPDATE_DATA_ID 0x601U
#define FW_UPDATE_REPLY_ID 0x602U
#define FW_UPDATE_BOOT_REQUEST 0x53574254UL
void fwUpdateInit(void);
bool fwUpdateHandleCan(uint32_t id, const uint8_t * data, uint8_t length);
void fwUpdateProcess(void);
bool fwUpdateIsPending(void);
#endif
