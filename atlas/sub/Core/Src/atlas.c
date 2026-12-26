/* Orion CAN payloads, bidirectional PWM limits and optical demodulation. */
#include "atlas.h"

#include <string.h>
_Static_assert(sizeof(float) == 4, "32 bit CAN float required");

void command(Drive * d, uint32_t now, const uint8_t data[8])
{
  float duty;
  memcpy(&duty, data, 4);
  if (!(duty >= -1.0f && duty <= 1.0f)) {  // includes NaNs
    d->live = false;
    return;
  }
  d->pulse = (int)(NEUTRAL_US + SPAN_US * duty + 0.5f);
  d->last = now;
  d->live = true;
}

int output(Drive * d, uint32_t now, bool inhibit)
{
  if (inhibit || now - d->last >= TIMEOUT_MS) d->live = false;
  return d->live ? d->pulse : NEUTRAL_US;
}

// SW5 (SW_0) overrides CAN while held. Require a stable release after reset
// or inhibition. Stop on the very first release sample, not after debounce.
int run_output(Drive *d, RunButton *key, uint32_t now, bool enabled, bool pressed)
{
  if (!enabled) {
    *key = (RunButton){.changed = now};
    return output(d, now, true);
  }
  if (key->pressed != pressed) {
    key->pressed = pressed;
    key->changed = now;
  }
  bool stable = now - key->changed >= 20U;
  if (!pressed && stable) key->ready = true;
  key->running = key->ready && pressed && stable;
  if (pressed || !stable) {
    d->live = false;
    return key->running ? NEUTRAL_US + SPAN_US / 2 : NEUTRAL_US;
  }
  return output(d, now, false);
}

// A clear path saturates the receiver near zero. Ambient light can pull
// the shared dark reference down, so keep the difference for logs only.
void detect(Ball * b, unsigned path, int dark, int on, uint8_t msg[8])
{
  b->delta[path] = dark - on;
  if (on >= IR_BLOCK) b->blocked[path] = true;
  if (on <= IR_CLEAR) b->blocked[path] = false;
  memset(msg, 0, 8);
  msg[0] = b->blocked[0] || b->blocked[1];
  msg[1] = b->blocked[0] && !b->blocked[1] ? 5 : 0;  // IR1 first
}

// Bit 0 = IR0 blocked, bit 1 = IR1 blocked. Red is on iff CAN reports ball.
Rgb ball_color(uint8_t blocked)
{
  static const Rgb color[4] = {
    {0,64,0}, {64,64,0}, {64,0,96}, {64,0,0}
  };
  return color[blocked & 3U];
}

float battery(uint16_t raw) { return raw * (3.3f * 11.0f / 4096.0f); }

/* KISS serial telemetry. A gap separates packets. Never publish a partial frame. */
bool telemetry(Telemetry * t, uint8_t byte, uint32_t now)
{
  if (now - t->last_byte > 2) t->used = 0;
  t->last_byte = now;
  t->data[t->used++] = byte;
  if (t->used < 10) return false;
  t->used = 0;
  uint8_t crc = 0;
  for (int i = 0; i < 9; i++) {
    crc ^= t->data[i];
    for (int j = 0; j < 8; j++) crc = (crc << 1) ^ ((crc & 128) ? 7 : 0);
  }
  if (crc != byte) {
    t->bad++;
    return false;
  }
  t->temperature = (int8_t)t->data[0];
  t->centivolts = ((uint16_t)t->data[1] << 8) | t->data[2];
  t->centiamps = ((uint16_t)t->data[3] << 8) | t->data[4];
  t->mah = ((uint16_t)t->data[5] << 8) | t->data[6];
  t->speed = ((uint16_t)t->data[7] << 8) | t->data[8];
  t->last_frame = now;
  t->good++;
  return true;
}

static uint32_t float_bits(float value)
{
  uint32_t bits;
  memcpy(&bits, &value, sizeof bits);
  return bits;
}

// Called once per TIM6 tick before any new FIFO submissions.
void report_complete(Reports *r, uint32_t pending, uint32_t sent)
{
  for (unsigned i = 0; i < REPORT_COUNT; ++i) {
    Report *t = &r->tx[i];
    if (!t->mask || (pending & t->mask)) continue;
    if (sent & t->mask) {
      t->sent++;
      if (!t->obsolete) t->remaining = 0;
    } else if (!t->obsolete && !t->remaining) {
      r->dropped++;
    }
    t->mask = 0;
    t->obsolete = false;
  }
}

static void schedule(Report *t, uint32_t payload, unsigned ticks)
{
  t->obsolete = t->mask != 0;
  t->payload = payload;
  t->remaining = ticks;
}

void report_schedule(Reports *r, uint32_t ball, const Telemetry *esc, float voltage)
{
  Report *b = &r->tx[REPORT_BALL];
  Report *s = &r->tx[REPORT_SPEED];
  bool periodic = !r->ball_due;
  if (periodic) r->ball_due = 30;
  --r->ball_due;
  if (periodic || b->payload != ball) schedule(b, ball, 4);
  if (esc) {
    // CAN1 0x204 bytes 4..7: centivolts LE, signed Celsius, status.
    s->extra = esc->centivolts | ((uint32_t)(uint8_t)esc->temperature << 16) | (1UL << 24);
    schedule(s, float_bits((float)(int16_t)esc->speed), 4);
    r->speed_timeout = 2 * TLM_TIMEOUT_MS;
  } else if (r->speed_timeout && !--r->speed_timeout) {
    s->extra = 2UL << 24;  // Timeout, no last-known reading.
    schedule(s, 0, 4);
  }
  if (!r->volt_due) {
    schedule(&r->tx[REPORT_VOLT], float_bits(voltage), 1);
    r->volt_due = 200;
  }
  --r->volt_due;
}

// A pending frame consumes time but must never be queued twice.
bool report_due(Report *t, unsigned id)
{
  if (!t->remaining) return false;
  --t->remaining;
  if (t->mask) return false;
  if (id != REPORT_VOLT && t->remaining < 3) ++t->retries;
  return true;
}
