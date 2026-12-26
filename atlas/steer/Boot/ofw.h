/* Orion CAN更新とV4のFlash確定処理を接続する。 */
#ifndef OFW_H
#define OFW_H
#include "update_protocol.h"
#define OFW_MARK 0x3257464FUL
#define OFW_REQUEST 0x53574F46UL
#define OFW_CHUNK 896U
typedef struct
{
  update_state_t image;
  uint8_t block[OFW_CHUNK], seen[128], token;
  bool have_crc, open, incomplete;
} ofw_state_t;
static inline bool ofwEnter(uint32_t id, const uint8_t * p, uint32_t board)
{
  return board <= 1 && id == 0x600 && p[0] == 'O' && p[1] == 'F' && p[2] == 'W' && p[3] == 'U' && p[4] == 'P' && p[5] == 32 + board && !p[6];
}
uint32_t ofwCrc(const uint8_t * p, uint32_t n);
bool ofwHandle(ofw_state_t * s, uint8_t node, uint32_t id, const uint8_t p[8], uint8_t out[8]);
#endif
