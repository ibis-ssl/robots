/* 更新の範囲、再送、CRC、確定順序を検証する共通エンジン。 */
#include "update_protocol.h"

#include <string.h>
static uint32_t read32(const uint8_t * p)
{
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static void put32(uint8_t * p, uint32_t v)
{
  for (unsigned i = 0; i < 4; i++) p[i] = (uint8_t)(v >> (8 * i));
}
uint32_t updateCrc32(const void * data, size_t length)
{
  const uint8_t * p = data;
  uint32_t crc = 0xFFFFFFFFUL;
  while (length--) {
    crc ^= *p++;
    for (unsigned i = 0; i < 8; i++) crc = (crc >> 1) ^ ((0U - (crc & 1U)) & 0xEDB88320UL);
  }
  return ~crc;
}
static bool vectorsValid(const uint8_t * p, uint32_t size)
{
  if (size < UPDATE_IMAGE_TAG_OFFSET + 8U || read32(p + UPDATE_IMAGE_TAG_OFFSET) != UPDATE_HARDWARE_ID || read32(p + UPDATE_IMAGE_TAG_OFFSET + 4U) != UPDATE_FORMAT) return false;
  uint32_t sp = read32(p), reset = read32(p + 4);
  return size >= 8U && sp > 0x20000000UL && sp <= 0x20020000UL && (sp & 7U) == 0U && (reset & 1U) != 0U && (reset & ~1U) >= UPDATE_APP_ADDRESS && (reset & ~1U) < UPDATE_APP_ADDRESS + size;
}
bool updateApplicationValid(const update_flash_t * flash)
{
  update_metadata_t m;
  memcpy(&m, flash->read(UPDATE_META_ADDRESS), sizeof m);
  if (
    m.magic != UPDATE_MAGIC || m.magic_inverse != ~UPDATE_MAGIC || m.size < 8U || m.size > UPDATE_APP_SIZE || m.size_inverse != ~m.size || m.crc_inverse != ~m.crc ||
    m.reserved[0] != UPDATE_HARDWARE_ID || m.reserved[1] != UPDATE_FORMAT)
    return false;
  const uint8_t * app = flash->read(UPDATE_APP_ADDRESS);
  return vectorsValid(app, m.size) && updateCrc32(app, m.size) == m.crc;
}
void updateInit(update_state_t * s, const update_flash_t * flash)
{
  memset(s, 0, sizeof *s);
  s->flash = *flash;
}
void updateHandle(update_state_t * s, bool data_frame, const uint8_t * p, uint8_t length, uint8_t out[8])
{
  memset(out, 0, 8);
  out[0] = data_frame ? UPDATE_DATA : ((length && p != NULL) ? p[0] : 0U);
  out[1] = UPDATE_BAD_FRAME;
  if (length != 8U || p == NULL) return;
  uint32_t arg = (uint32_t)p[1] | ((uint32_t)p[2] << 8) | ((uint32_t)p[3] << 16);
  uint32_t value = read32(p + 4);
  uint8_t status = UPDATE_OK;
  if (data_frame) {
    uint16_t index = (uint16_t)p[0] | ((uint16_t)p[1] << 8);
    out[2] = (uint8_t)index;
    out[3] = (uint8_t)(index >> 8);
    if (!s->block_open)
      status = UPDATE_BAD_STATE;
    else if (index >= UPDATE_FRAME_COUNT)
      status = UPDATE_RANGE;
    else {
      unsigned at = index * 6U, n = (at + 6U > UPDATE_BLOCK_SIZE) ? UPDATE_BLOCK_SIZE - at : 6U;
      if ((s->frames & (1ULL << index)) && memcmp(s->block + at, p + 2, n) != 0)
        status = UPDATE_BAD_FRAME;
      else {
        memcpy(s->block + at, p + 2, n);
        s->frames |= 1ULL << index;
      }
    }
  } else
    switch (p[0]) {
      case UPDATE_ENTER:
      case UPDATE_INFO:
      case UPDATE_IMAGE_SIZE:
      case UPDATE_IMAGE_CRC:
      case UPDATE_HARDWARE:
        if (arg != 0U || value != 0U)
          status = UPDATE_BAD_FRAME;
        else if ((p[0] == UPDATE_IMAGE_SIZE || p[0] == UPDATE_IMAGE_CRC) && !updateApplicationValid(&s->flash))
          status = UPDATE_BAD_STATE;
        break;
      case UPDATE_TARGET:
        s->target_verified = arg == UPDATE_FORMAT && value == UPDATE_HARDWARE_ID;
        if (!s->target_verified) status = UPDATE_BAD_FRAME;
        break;
      case UPDATE_BEGIN:
        if (arg < 8U || arg > UPDATE_APP_SIZE) {
          status = UPDATE_RANGE;
          break;
        }
        if (!s->target_verified) {
          status = UPDATE_BAD_STATE;
          break;
        }
        /* Invalid metadata is durable BEFORE any executable byte is erased. */
        s->started = false;
        s->finished = false;
        s->block_open = false;
        if (!s->flash.erase(UPDATE_META_ADDRESS, UPDATE_META_SIZE) || !s->flash.erase(UPDATE_APP_ADDRESS, UPDATE_APP_SIZE)) {
          status = UPDATE_FLASH;
          break;
        }
        s->size = arg;
        s->crc = value;
        s->received = 0U;
        s->started = true;
        break;
      case UPDATE_BLOCK:
        if (!s->started || s->finished) {
          status = UPDATE_BAD_STATE;
          break;
        }
        if (value != 0U || arg != s->received || arg >= s->size || (arg % UPDATE_BLOCK_SIZE) != 0U) {
          status = UPDATE_RANGE;
          break;
        }
        /* Repeated opening of the same incomplete block does not discard data. */
        if (!s->block_open || s->block_offset != arg) {
          s->block_offset = arg;
          s->frames = 0U;
          memset(s->block, 0xFF, sizeof s->block);
          s->block_open = true;
        }
        break;
      case UPDATE_COMMIT: {
        if (!s->started || s->finished) {
          status = UPDATE_BAD_STATE;
          break;
        }
        /* A lost commit reply may be retried without programming a doubleword twice. */
        if (!s->block_open && s->received > 0U && arg == s->block_offset && value == s->last_crc) break;
        if (!s->block_open || arg != s->block_offset) {
          status = UPDATE_BAD_STATE;
          break;
        }
        if (s->frames != ((1ULL << UPDATE_FRAME_COUNT) - 1ULL)) {
          status = UPDATE_INCOMPLETE;
          break;
        }
        if (updateCrc32(s->block, sizeof s->block) != value) {
          status = UPDATE_CRC;
          break;
        }
        uint32_t n = s->size - arg;
        if (n > UPDATE_BLOCK_SIZE) n = UPDATE_BLOCK_SIZE;
        /* Last block padding must not hide bytes outside the declared image. */
        for (uint32_t i = n; i < UPDATE_BLOCK_SIZE; i++)
          if (s->block[i] != 0xFFU) status = UPDATE_BAD_FRAME;
        if (status != UPDATE_OK) break;
        if (!s->flash.write(UPDATE_APP_ADDRESS + arg, s->block, (n + 7U) & ~7U)) {
          status = UPDATE_FLASH;
          s->started = false;
          break;
        }
        if (memcmp(s->flash.read(UPDATE_APP_ADDRESS + arg), s->block, n) != 0) {
          status = UPDATE_FLASH;
          s->started = false;
          break;
        }
        s->received += n;
        s->last_crc = value;
        s->block_open = false;
        break;
      }
      case UPDATE_FINISH: {
        if (arg != 0U || value != 0U) {
          status = UPDATE_BAD_FRAME;
          break;
        }
        if (s->finished && updateApplicationValid(&s->flash)) break;
        if (!s->started || s->received != s->size || s->block_open) {
          status = UPDATE_BAD_STATE;
          break;
        }
        const uint8_t * app = s->flash.read(UPDATE_APP_ADDRESS);
        if (!vectorsValid(app, s->size) || updateCrc32(app, s->size) != s->crc) {
          status = UPDATE_CRC;
          break;
        }
        update_metadata_t m = {UPDATE_MAGIC, ~UPDATE_MAGIC, s->size, s->crc, ~s->size, ~s->crc, {UPDATE_HARDWARE_ID, UPDATE_FORMAT}};
        /* Final commit marker occupies its own last-programmed 64-bit word. */
        if (!s->flash.write(UPDATE_META_ADDRESS + 8U, ((const uint8_t *)&m) + 8U, sizeof m - 8U) || !s->flash.write(UPDATE_META_ADDRESS, (const uint8_t *)&m, 8U)) {
          status = UPDATE_FLASH;
          s->started = false;
          break;
        }
        if (!updateApplicationValid(&s->flash)) {
          status = UPDATE_FLASH;
          break;
        }
        s->finished = true;
        break;
      }
      case UPDATE_REBOOT:
        if (arg != 0U || value != 0U)
          status = UPDATE_BAD_FRAME;
        else if (!updateApplicationValid(&s->flash))
          status = UPDATE_BAD_STATE;
        else
          s->reboot = true;
        break;
      default:
        status = UPDATE_BAD_FRAME;
        break;
    }
  out[1] = status;
  put32(out + 4, (p[0] == UPDATE_INFO && !data_frame) ? UPDATE_APP_SIZE : s->received);
  if (!data_frame && status == UPDATE_OK && p[0] == UPDATE_HARDWARE) put32(out + 4, UPDATE_HARDWARE_ID);
  if (!data_frame && status == UPDATE_OK && (p[0] == UPDATE_IMAGE_SIZE || p[0] == UPDATE_IMAGE_CRC)) {
    const uint8_t * m = s->flash.read(UPDATE_META_ADDRESS);
    put32(out + 4, read32(m + (p[0] == UPDATE_IMAGE_SIZE ? 8U : 12U)));
  }
}
