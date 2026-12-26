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
static void test_reports(void)
{
  Telemetry esc = {.speed = 0xfffe, .centivolts = 2481, .temperature = -5};
  Reports r = {.volt_due = 1, .ball_due = 2};
  // Validate the full one-second schedule, including an unchanged speed,
  // signed raw values, timeout once and recovery at the deadline.
  for (unsigned tick = 0; tick < 2000; ++tick) {
    report_complete(&r, 0, 7);
    bool rx = tick == 5 || tick == 65 || tick == 400 || tick == 600;
    bool timeout = tick == 265 || tick == 800;
    uint32_t ball = tick < 15 ? 0 : tick < 32 ? 0x501 : tick < 40 ? 1 : 0;
    report_schedule(&r, ball, rx ? &esc : NULL, 24.5f);
    bool expected[] = {tick % 30 == 2 || tick == 15 || tick == 40,
                       rx || timeout, tick % 200 == 1};
    for (unsigned i = 0; i < REPORT_COUNT; ++i) {
      Report *t = &r.tx[i];
      assert(report_due(t, i) == expected[i]);
      if (!expected[i]) continue;
      assert(t->extra == (i == REPORT_SPEED ? (rx ? 0x01fb09b1U : 0x02000000U) : 0));
      if (i == REPORT_BALL) assert(t->payload == ball);
      else {
        float value;
        memcpy(&value, &t->payload, sizeof value);
        assert(value == (i == REPORT_VOLT ? 24.5f : rx ? -2.0f : 0.0f));
      }
      t->mask = 1U << i;
    }
  }
  assert(r.tx[REPORT_VOLT].sent == 10 && r.tx[REPORT_SPEED].sent == 6);
  assert(r.tx[REPORT_BALL].sent == 69 && r.dropped == 0);
  for (unsigned i = REPORT_BALL; i <= REPORT_SPEED; ++i) {
    Reports q = {0};
    Report *t = &q.tx[i];
    report_schedule(&q, 0x501, &esc, 0);
    assert(report_due(t, i));
    t->mask = 4;
    report_complete(&q, 4, 4);
    assert(!report_due(t, i));  // Still pending, ignore stale TXBTO.
    report_complete(&q, 0, 0);
    assert(report_due(t, i) && t->retries == 1);
    t->mask = 1;
    Telemetry next = {.temperature = 42, .centivolts = 2480};
    report_schedule(&q, 0, &next, 0);
    if (i == REPORT_SPEED) assert(t->extra == 0x012a09b0U);
    assert(t->obsolete && !t->payload && !report_due(t, i));
    report_complete(&q, 0, 1);  // Old completion cannot clear new report.
    assert(report_due(t, i));
    t->mask = 2;
    report_complete(&q, 0, 2);
    assert(!report_due(t, i) && !q.dropped);
    report_schedule(&q, 1, &esc, 0);
    for (int j = 0; j < 4; ++j) {
      assert(report_due(t, i));
      t->mask = 2;
      report_complete(&q, 0, 0);
    }
    assert(q.dropped == 1 && !report_due(t, i));
  }
}

int main(void)
{
  test_reports();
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
  puts("PASS: SW5 / PWM / timeout / wraparound / invalid input / optics / RGB / voltage / telemetry CRC / CAN schedule and retries");
}
