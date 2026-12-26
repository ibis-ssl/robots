/* 対象ノードとオフセットを照合し、896 byte単位で書込み後にV4メタデータを確定する。 */
#include "ofw.h"

#include <string.h>

uint32_t ofwCrc(const uint8_t * p, uint32_t n)
{
  uint32_t crc = UINT32_MAX;
  while (n--) {
    crc ^= *p++;
    for (unsigned i = 0; i < 8; i++) crc = (crc >> 1) ^ ((0U - (crc & 1U)) & 0x82f63b78U);
  }
  return ~crc;
}

#ifndef OFW_VERSION_ONLY
static uint8_t command(ofw_state_t * s, uint8_t op, uint8_t token, uint32_t arg)
{
  update_state_t * a = &s->image;
  uint32_t n = a->size - a->received;
  if (n > OFW_CHUNK) n = OFW_CHUNK;
  switch (op) {
    case 1:
      return 0;
    case 2:
      if (arg < 0x408 || arg > UPDATE_APP_SIZE) return 2;
      s->incomplete = s->have_crc = s->open = a->finished = a->started = false;
      a->received = 0;
      if (!a->flash.erase(UPDATE_META_ADDRESS, UPDATE_META_SIZE) || !a->flash.erase(UPDATE_APP_ADDRESS, UPDATE_APP_SIZE)) return 5;
      a->started = true;
      a->size = arg;
      return 0;
    case 3:
      if (!a->started || a->received || s->open) return 1;
      s->incomplete = false;
      s->have_crc = true;
      a->crc = arg;
      return 0;
    case 4:
      if (!a->started || !s->have_crc || arg != a->received || !n) return 1;
      /* 欠落時のみ、同じ位置・tokenの再送で前回分を補完する。 */
      if (!s->incomplete || token != s->token) {
        memset(s->seen, 0, sizeof s->seen);
        memset(s->block, 255, sizeof s->block);
      }
      s->incomplete = false;
      s->open = true;
      s->token = token;
      return 0;
    case 5: {
      if (!a->started || !s->open || token != s->token) return 1;
      s->open = false;
      for (unsigned i = 0; i < (n + 6) / 7; i++)
        if (!s->seen[i]) {
          s->incomplete = true;
          return 3;
        }
      if (ofwCrc(s->block, n) != arg) return 4;
      uint32_t at = UPDATE_APP_ADDRESS + a->received;
      if (!a->flash.write(at, s->block, (n + 7) & ~7U) || memcmp(a->flash.read(at), s->block, n)) {
        a->started = false;
        return 5;
      }
      a->received += n;
      return 0;
    }
    case 6: {
      if (a->finished) return 0;
      if (!a->started || !s->have_crc || a->received != a->size) return 1;
      const uint8_t * app = a->flash.read(UPDATE_APP_ADDRESS);
      if (ofwCrc(app, a->size) != a->crc || memcmp(app + 0x400, "FWVR", 4)) return 4;
      /* 既存ブート用のIEEE CRCと機種検査を維持する。 */
      uint32_t expected = a->crc;
      a->crc = updateCrc32(app, a->size);
      uint8_t finish[8] = {UPDATE_FINISH}, reply[8];
      updateHandle(a, false, finish, 8, reply);
      a->crc = expected;
      return reply[1];
    }
    case 7:
      if (!updateApplicationValid(&a->flash)) return 1;
      a->reboot = true;
      return 0;
    default:
      return 1;
  }
}

bool ofwHandle(ofw_state_t * s, uint8_t node, uint32_t id, const uint8_t p[8], uint8_t out[8])
{
  if (id >= 0x480 && id <= 0x4ff && s->open && p[0] == s->token) {
    unsigned i = id - 0x480;
    memcpy(s->block + i * 7, p + 1, 7);
    s->seen[i] = 1;
  }
  if (id != 0x610 || p[1] != node || p[3]) return false;
  uint32_t arg;
  memcpy(&arg, p + 4, 4);
  out[0] = p[0] | 0x80;
  out[1] = command(s, p[0], p[2], arg);
  out[2] = node;
  out[3] = p[2];
  memcpy(out + 4, &s->image.received, 4);
  return true;
}
#endif
