/* 4 byte floatと5 byte単発指令を検証する。 */
#include "can_protocol.h"

#include <string.h>
_Static_assert(sizeof(float) == 4, "float32 required");
static bool decode(const uint8_t * p, uint8_t n, float lo, float hi, float * out)
{
  if (!p || !out || n != 4) return false;
  uint32_t bits = (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
  if ((bits & 0x7f800000U) == 0x7f800000U) return false;
  float v;
  memcpy(&v, &bits, 4);
  if (v < lo || v > hi) return false;
  *out = v;
  return true;
}
bool canDecodeDuty(const uint8_t * p, uint8_t n, float * v)
{
  return decode(p, n, -1, 1, v);
}
bool canDecodeCurrentLimit(const uint8_t * p, uint8_t n, float * v)
{
  return decode(p, n, 0, STEERING_CURRENT_LIMIT_MAX_A, v);
}
bool canDecodeAngle(const uint8_t * p, uint8_t n, float * v)
{
  return decode(p, n, -CAN_ANGLE_LIMIT_RAD, CAN_ANGLE_LIMIT_RAD, v);
}
bool canDecodeReset(const uint8_t * p, uint8_t n)
{
  return p && n == 5 && p[0] == 2 && !(p[1] | p[2] | p[3] | p[4]);
}
bool canDecodeHoming(const uint8_t * p, uint8_t n)
{
  return p && n == 5 && p[0] == 1 && !(p[1] | p[2] | p[3] | p[4]);
}
