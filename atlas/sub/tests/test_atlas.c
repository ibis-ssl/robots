/* Hardware-free regression checks for command and sensor wire formats. */
#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "atlas.h"

static void set(Drive * d, float value, uint32_t time)
{
  uint8_t data[8] = {0};
  memcpy(data, &value, 4);
  command(d, time, data);
}
int main(void)
{
  Drive d = {0};
  assert(output(&d, 0, false) == 1500);
  set(&d, 1, 100);
  assert(output(&d, 299, false) == 2100);
  assert(output(&d, 300, false) == 1500);
  set(&d, -1, UINT32_MAX - 99);
  assert(output(&d, 99, false) == 900);
  assert(output(&d, 100, false) == 1500);
  set(&d, 0.5f, 400);
  assert(output(&d, 400, false) == 1800);
  assert(output(&d, 401, true) == 1500);
  assert(output(&d, 402, false) == 1500);
  set(&d, -1.01f, 405);
  assert(!d.live);
  set(&d, 1.01f, 406);
  assert(!d.live);
  uint8_t nan[8] = {0, 0, 0xc0, 0x7f};
  set(&d, 0.5f, 410);
  command(&d, 411, nan);
  assert(!d.live);
  RunButton key = {0};
  assert(run_output(&d, &key, 999, false, true) == 1500);
  assert(run_output(&d, &key, 1000, true, true) == 1500);
  assert(run_output(&d, &key, 1500, true, true) == 1500);
  assert(run_output(&d, &key, 1510, true, false) == 1500);
  assert(run_output(&d, &key, 1530, true, false) == 1500);
  assert(run_output(&d, &key, 1540, true, true) == 1500);
  assert(run_output(&d, &key, 1559, true, true) == 1500);
  assert(run_output(&d, &key, 1560, true, true) == 1800 && key.running);
  set(&d, -0.5f, 3000);
  assert(run_output(&d, &key, 3000, true, true) == 1800 && !d.live);
  assert(run_output(&d, &key, 3001, true, false) == 1500 && !key.running);
  assert(run_output(&d, &key, 3021, true, false) == 1500);
  set(&d, -0.5f, 3022);
  assert(run_output(&d, &key, 3022, true, false) == 1200);
  assert(run_output(&d, &key, 3023, true, true) == 1500);
  assert(run_output(&d, &key, 3043, true, true) == 1800);
  assert(run_output(&d, &key, 3044, false, true) == 1500);
  assert(run_output(&d, &key, 3100, true, true) == 1500);
  Ball b = {0};
  uint8_t msg[8];
  // A falling ambient reference alone must not produce a ball.
  detect(&b, 0, 443, 31, msg);
  detect(&b, 1, 443, 36, msg);
  assert(!msg[0] && !msg[1] && b.delta[0] == 412 && b.delta[1] == 407);
  detect(&b, 0, 3800, IR_BLOCK - 1, msg);
  assert(!msg[0]);
  detect(&b, 0, 3800, IR_BLOCK, msg);
  assert(msg[0] == 1 && msg[1] == 5);
  detect(&b, 0, 3800, IR_CLEAR + 1, msg);
  assert(msg[0] == 1 && msg[1] == 5);
  detect(&b, 1, 3800, 3700, msg);
  assert(msg[0] == 1 && msg[1] == 0);
  detect(&b, 0, 3800, IR_CLEAR, msg);
  assert(msg[0] == 1 && msg[1] == 0);
  detect(&b, 1, 3800, IR_CLEAR, msg);
  assert(msg[0] == 0 && msg[1] == 0);
  for (int i = 2; i < 8; i++) assert(!msg[i]);
  for (unsigned mask = 0; mask < 4; mask++) {
    detect(&b, 0, 3800, mask & 1 ? 3700 : 200, msg);
    detect(&b, 1, 3800, mask & 2 ? 3700 : 200, msg);
    Rgb c = ball_color(b.blocked[0] | (b.blocked[1] << 1));
    assert(c.r == (msg[0] ? 64 : 0));
    assert(c.g == (mask < 2 ? 64 : 0));
    assert(c.b == (mask == 2 ? 96 : 0));
  }
  assert(battery(0) == 0 && battery(2048) > 18.149f && battery(2048) < 18.151f);
  Telemetry t = {0};
  uint8_t frame[] = {31, 4, 176, 0, 44, 0, 1, 1, 35, 253};
  for (int i = 0; i < 4; i++) assert(!telemetry(&t, frame[i], 0));
  for (int i = 0; i < 10; i++) assert(telemetry(&t, frame[i], 30) == (i == 9));
  assert(t.speed == 291 && t.good == 1 && t.last_frame == 30);
  assert(t.temperature == 31 && t.centivolts == 1200 && t.centiamps == 44 && t.mah == 1);
  frame[8]++;
  for (int i = 0; i < 10; i++) assert(!telemetry(&t, frame[i], 60));
  assert(t.bad == 1 && t.speed == 291 && t.last_frame == 30);
  frame[8]--;
  for (int i = 0; i < 10; ++i) assert(telemetry(&t, frame[i], 92) == (i == 9));
  assert(t.good == 2 && t.last_frame == 92);
  puts("PASS: SW5 / PWM / timeout / wraparound / invalid input / optics / RGB / voltage / telemetry CRC");
}
