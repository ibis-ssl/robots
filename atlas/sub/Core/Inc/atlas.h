/* Board policy and hardware-independent signal processing. Times in ms. */
#pragma once
#include <stdbool.h>
#include <stdint.h>
enum { CMD_ID = 0x104, SPEED_ID = 0x204, VOLT_ID = 0x214, BALL_ID = 0x240, NEUTRAL_US = 1500, SPAN_US = 600, ARM_MS = 1000, TIMEOUT_MS = 200, IR_BLOCK = 500, IR_CLEAR = 300, TLM_TIMEOUT_MS = 100 };
typedef struct
{
  uint32_t last;
  int pulse;
  bool live;
} Drive;
typedef struct
{
  int delta[2];
  bool blocked[2];
} Ball;
typedef struct
{
  uint8_t data[10], used;
  uint32_t last_byte, good, bad, last_frame;
  uint16_t speed, centivolts, centiamps, mah;
  uint8_t temperature;
} Telemetry;
typedef struct {
  bool ready, pressed, running;
  uint32_t changed;
} RunButton;
int run_output(Drive *d, RunButton *key, uint32_t now, bool enabled, bool pressed);
void command(Drive * d, uint32_t now, const uint8_t data[8]);
int output(Drive * d, uint32_t now, bool inhibit);
void detect(Ball * b, unsigned path, int dark, int on, uint8_t msg[8]);
typedef struct { uint8_t r, g, b; } Rgb;
Rgb ball_color(uint8_t blocked);
float battery(uint16_t raw);
bool telemetry(Telemetry * t, uint8_t byte, uint32_t now);

// TIM6 owns the transmit state. One tick is 500 us.
enum { REPORT_BALL, REPORT_SPEED, REPORT_VOLT, REPORT_COUNT, SPEED_READY = 1U << 16 };
typedef struct {
  uint32_t payload, mask, sent, retries;
  uint8_t remaining;
  bool obsolete;
} Report;
typedef struct {
  Report tx[REPORT_COUNT];
  uint16_t ball_due, volt_due, speed_timeout;
  uint32_t dropped;
} Reports;
void report_schedule(Reports *r, uint32_t ball, uint32_t speed_event, float voltage);
void report_complete(Reports *r, uint32_t pending, uint32_t sent);
bool report_due(Report *t, unsigned id);
