/* HALに依存しないCAN更新エンジンとFlash領域の契約。 */
#ifndef UPDATE_PROTOCOL_H
#define UPDATE_PROTOCOL_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
/* Flash範囲・識別子・メタデータを変える場合は両リンカと Script/fw_image.py、
 * 確定順序は Script/flash_firmware.py、CAN形式は Script/can_fw_update.py と照合する。
 * 確認手順は doc/guides/development.md「FW変更時のFlashツール確認」。 */
#define UPDATE_APP_ADDRESS 0x08004000UL
#define UPDATE_APP_SIZE 0x18000UL
#define UPDATE_META_ADDRESS 0x0801C000UL
#define UPDATE_META_SIZE 0x1000UL
#define UPDATE_SETTINGS_ADDRESS 0x0801D000UL
#define UPDATE_SETTINGS_SIZE 0x3000UL
#define UPDATE_MAGIC 0x34415050UL
#define UPDATE_HARDWARE_ID 0x34444344UL
#define UPDATE_FORMAT 3U
#define UPDATE_IMAGE_TAG_OFFSET 0x200U
#define UPDATE_BLOCK_SIZE 256U
#define UPDATE_FRAME_COUNT 43U
enum {
  UPDATE_ENTER = 1,
  UPDATE_INFO = 2,
  UPDATE_IMAGE_SIZE = 3,
  UPDATE_IMAGE_CRC = 4,
  UPDATE_HARDWARE = 5,
  UPDATE_TARGET = 6,
  UPDATE_BEGIN = 0x10,
  UPDATE_BLOCK = 0x11,
  UPDATE_COMMIT = 0x12,
  UPDATE_FINISH = 0x13,
  UPDATE_REBOOT = 0x14,
  UPDATE_DATA = 0x20
};
enum { UPDATE_OK = 0, UPDATE_BAD_FRAME = 1, UPDATE_BAD_STATE = 2, UPDATE_RANGE = 3, UPDATE_CRC = 4, UPDATE_FLASH = 5, UPDATE_INCOMPLETE = 6 };
typedef struct
{
  uint32_t magic, magic_inverse, size, crc, size_inverse, crc_inverse, reserved[2];
} update_metadata_t;
typedef struct
{
  bool (*erase)(uint32_t address, uint32_t length);
  bool (*write)(uint32_t address, const uint8_t * bytes, uint32_t length);
  const uint8_t * (*read)(uint32_t address);
} update_flash_t;
typedef struct
{
  update_flash_t flash;
  uint32_t size, crc, received, block_offset, last_crc;
  uint64_t frames;
  bool started, block_open, finished, reboot, target_verified;
  uint8_t block[UPDATE_BLOCK_SIZE];
} update_state_t;
uint32_t updateCrc32(const void * data, size_t length);
bool updateApplicationValid(const update_flash_t * flash);
void updateInit(update_state_t * state, const update_flash_t * flash);
/* Returns a complete 8-byte reply; all inputs are bounded before Flash access. */
void updateHandle(update_state_t * state, bool data_frame, const uint8_t * data, uint8_t length, uint8_t reply[8]);
#endif
