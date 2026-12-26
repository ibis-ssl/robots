/* Atlas V1 real-time sensor/pulse loop. Diagnostics never block control. */
#include <stdio.h>

#include "board.h"

#if !defined(ATLAS_IR_DARK) && !defined(ATLAS_BENCH) && !defined(ATLAS_MOTOR)
#define ATLAS_BALL_SENSOR
#endif

typedef struct
{
  uint32_t ticks, missed, decisions, positive;
  int delta0, delta1, mv, pulse;
  bool live, ball, manual;
  uint8_t blocked;
} Status;
static volatile Status state;
static Reports reports;
static volatile bool speed_ready;
static volatile uint32_t last_speed, valid_frames, errors;
static volatile uint32_t received, crc_errors, activity, spacing;
static volatile Telemetry published;
static uint32_t started;
static volatile uint32_t adc_ball, adc_batt;
#ifdef ATLAS_IR_TRACE
#ifdef ATLAS_IR_RECOVERY
/* 時刻は消灯から連続変換値の読み出し直前まで。 */
typedef struct {
  uint16_t us[11], value[10];
} Recovery;
static volatile Recovery wave;
static volatile unsigned points;
static volatile uint32_t off_cycle;

static uint16_t since_off(void)
{
  return (DWT->CYCCNT - off_cycle) / 160U;
}

static void read_point(void)
{
  unsigned i = points;
  uint16_t value, unused;
  if (i >= 10) return;
  wave.us[i] = since_off();
  sample(&value, &unused);
  wave.value[i] = value;
  points = i + 1;
  if (points == 10) TIM7->CR1 = 0;
}

void TIM7_IRQHandler(void)
{
  TIM7->SR = 0;
  read_point();
}
#endif
/* TIM6は記録のみ。UARTが遅れた場合は新着を捨て、連番の欠落で検出する。 */
typedef struct {
  uint32_t seq;
  uint16_t dark, ir0, ir1, blocked;
#ifdef ATLAS_IR_RECOVERY
  Recovery recovery;
#endif
} IrSample;
static volatile IrSample ir_queue[32];
static volatile unsigned ir_head, ir_tail;
static uint32_t ir_seq;

static void trace_ir(void)
{
  if (ir_tail == ir_head) return;
  IrSample s = ir_queue[ir_tail];
  ir_tail = (ir_tail + 1U) % 32U;
#ifdef ATLAS_IR_RECOVERY
  char line[176];
  int len = snprintf(line, sizeof line, "RC,%lu,%u,%u,%u,%u,%u",
                     (unsigned long)s.seq, s.dark, s.ir0, s.ir1, s.blocked, s.recovery.us[10]);
  for (unsigned i = 0; i < 10; ++i)
    len += snprintf(line + len, sizeof line - len, ",%u,%u", s.recovery.us[i], s.recovery.value[i]);
  snprintf(line + len, sizeof line - len, "\r\n");
#else
  char line[48];
  snprintf(line, sizeof line, "IR,%lu,%u,%u,%u,%u\r\n",
           (unsigned long)s.seq, s.dark, s.ir0, s.ir1, s.blocked);
#endif
  debug_log(line);
}
#endif
#ifdef ATLAS_BENCH
static volatile uint32_t loop_pass, loop_fail;
static void loop_test(void)
{
  const float checks[] = {0.0f, 0.5f, -0.5f};
  const int expected[] = {1500, 1800, 1200};
  for (int i = 0; i < 3; i++) {
    Drive d = {0};
    uint32_t t = HAL_GetTick();
    bool sent = can_send(CMD_ID, &checks[i], sizeof(float));
    HAL_Delay(2);
    bool bus = can_receive(&d, t);
    if (sent && bus && d.live && output(&d, t, false) == expected[i] &&
        output(&d, t + TIMEOUT_MS, false) == NEUTRAL_US && !d.live)
      loop_pass++;
    else
      loop_fail++;
  }
}
#endif

void USART1_IRQHandler(void)
{
  static Telemetry t;
  uint32_t sr = USART1->ISR;
  if (sr & (USART_ISR_ORE | USART_ISR_FE | USART_ISR_NE | USART_ISR_PE)) {
    USART1->ICR = USART_ICR_ORECF | USART_ICR_FECF | USART_ICR_NECF | USART_ICR_PECF;
    USART1->RQR = USART_RQR_RXFRQ;
    t.used = 0;
    errors++;
  } else if (sr & USART_ISR_RXNE_RXFNE) {
    uint32_t now = HAL_GetTick();
    received++;
    uint32_t bad = t.bad;
    if (telemetry(&t, (uint8_t)USART1->RDR, now)) {
      spacing = valid_frames ? now - last_speed : 0;
      // Publish one coherent ESC frame to the higher-priority TIM6 handler.
      __disable_irq();
      published = t;
      speed_ready = true;
      __enable_irq();
      last_speed = now;
      valid_frames++;
    }
    crc_errors += t.bad - bad;
    errors += t.bad - bad;
  }
}

#ifdef ATLAS_MOTOR
static volatile uint32_t ack, locked = 1, last_packet;
static volatile int request;
// D5 5A, signed duty percent + 128, complement, sequence, CRC8-ATM.
void USART2_IRQHandler(void)
{
  static uint8_t frame[6], n;
  static uint32_t prev;
  uint32_t now=HAL_GetTick();
  uint32_t sr=USART2->ISR;
  if (sr & (USART_ISR_ORE | USART_ISR_FE | USART_ISR_NE | USART_ISR_PE)) {
    USART2->ICR=USART_ICR_ORECF | USART_ICR_FECF | USART_ICR_NECF | USART_ICR_PECF;
    USART2->RQR=USART_RQR_RXFRQ;
    n=0;
    locked=1;
    return;
  }
  if (!(sr & USART_ISR_RXNE_RXFNE)) return;
  uint8_t b=USART2->RDR;
  if (now-prev>10) n=0;
  prev=now;
  if ((!n && b!=0xd5) || (n==1 && b!=0x5a)) { n=0; return; }
  frame[n++]=b;
  if (n!=6) return;
  n=0;
  uint8_t crc=0;
  for (int i=0;i<5;i++) {
    crc^=frame[i];
    for(int j=0;j<8;j++) crc=(crc<<1)^((crc&128)?7:0);
  }
  int offset=((int)frame[2]-128)*6;
  if (crc!=b || (frame[2]^frame[3])!=255 || offset < -600 || offset > 600) {
    locked=1;
    return;
  }
  if (offset==0) locked=0;
  else if (now-last_packet>=150 || (request<0 && offset>0) || (request>0 && offset<0))
    locked=1;
  request=offset;
  last_packet=now;
  ack=frame[4];
}
#endif

#ifdef ATLAS_IR_STEP
// One 4.5 ms interruption per 10.525 ms. Shift by 25 us per trial
// relative to TIM6, covering all 60 offsets before changing the mask.
typedef struct { uint32_t seq, mask, offset, latency, wrong, dropout; } Trial;
static volatile Trial trial, result;
static volatile unsigned active, lit;
static volatile uint32_t epoch, onset;
static volatile bool ready;

void TIM7_IRQHandler(void)
{
  static unsigned tick;
  TIM7->SR = 0;
  if (++tick == 421) {
    tick = 0;
    trial = (Trial){.seq = trial.seq + 1, .mask = 1 + (trial.seq / 60) % 3};
    onset = DWT->CYCCNT;
    trial.offset = ((onset - epoch) / 160U) % 1500;
    active = trial.mask;
    if (lit & active) emit(-1);
  } else if (tick == 180 && active) {
    active = 0;
    result = trial;
    ready = true;
  }
}

static void step_emit(unsigned phase)
{
  lit = phase == 2 ? 0 : 1U << phase;
  emit((lit & active) || !lit ? -1 : (int)phase);
  if (phase == 0) epoch = DWT->CYCCNT;
}

static void step_result(const Ball *b)
{
  unsigned mask = b->blocked[0] | (b->blocked[1] << 1);
  if (!active) return;
  uint32_t elapsed = DWT->CYCCNT - onset;
  if (mask & ~active) trial.wrong++;
  if (mask && !trial.latency) trial.latency = elapsed;
  if (elapsed > 320000 && mask != active) trial.dropout++;
}

static void step_log(void)
{
  if (!ready) return;
  __disable_irq();
  Trial t = result;
  ready = false;
  __enable_irq();
  char line[96];
  snprintf(line, sizeof line, "STEP,%lu,%lu,%lu,%lu,%lu,%lu\r\n",
           t.seq, t.mask, t.offset, t.latency, t.wrong, t.dropout);
  debug_log(line);
}
#endif

void TIM6_DAC_IRQHandler(void)
{
  static Drive drive;
#ifdef ATLAS_BALL_SENSOR
  static Ball ball;
  static int dark;
#endif
  static unsigned phase;
#ifdef ATLAS_IR_TRACE
  static int ir0;
#endif
  static float voltage;
  static bool armed;
  TIM6->SR = 0;
  if (EXTI->PR1 & EXTI_PR1_PIF10) {
    EXTI->PR1 = EXTI_PR1_PIF10;
    activity++;
  }
  uint32_t now = HAL_GetTick();
  uint16_t raw, bat;
#ifdef ATLAS_IR_RECOVERY
  if (phase == 0) {
    TIM7->CR1 = 0;
    TIM7->SR = 0;
    NVIC_ClearPendingIRQ(TIM7_IRQn);
    wave.us[10] = since_off();
  }
#endif
#ifdef ATLAS_IR_DARK
  emit(-1);
#elif defined(ATLAS_IR_STEP)
  step_emit(phase);
#else
  /* 切替直後に直前の光路の変換済み値を読む。 */
  emit(phase == 0 ? 0 : (phase == 1 ? 1 : -1));
#endif
#ifdef ATLAS_IR_RECOVERY
  uint32_t edge = DWT->CYCCNT;
#endif
  sample(&raw, &bat);
  adc_ball = raw;
  adc_batt = bat;
  poll_reports(&reports);
  bool bus = can_receive(&drive, now);
  if (!armed && now - started >= ARM_MS) armed = true;
  bool sw5 = !(GPIOB->IDR & GPIO_PIN_5);
#ifdef ATLAS_MOTOR
  (void)bus;
  if (sw5 || !armed || now-last_packet>=150) locked=1;
  drive.live=!locked && request!=0;
  state.pulse=NEUTRAL_US+(drive.live ? request : 0);
#elif defined(ATLAS_IR_DARK) || defined(ATLAS_IR_STEP)
  (void)bus;
  drive.live = false;
  state.manual = sw5;
  state.pulse = NEUTRAL_US;
#elif defined(ATLAS_BENCH)
  state.pulse = output(&drive, now, !bus || !armed || sw5);
#else
  static RunButton key;
  state.pulse = run_output(&drive, &key, now, bus && armed, sw5);
  state.manual = key.running;
#endif
  TIM1->CCR2 = state.pulse;
  state.live = drive.live;

  static uint8_t data[8];
#ifdef ATLAS_BALL_SENSOR
  if (phase != 0) {
    detect(&ball, phase - 1, dark, raw, data);
#ifdef ATLAS_IR_STEP
    step_result(&ball);
    data[0] = data[1] = 0;
#else
    state.delta0 = ball.delta[0];
    state.delta1 = ball.delta[1];
    state.ball = data[0] != 0;
    state.decisions++;
    if (state.ball) state.positive++;
    state.blocked = ball.blocked[0] | (ball.blocked[1] << 1);
    GPIOB->BSRR = state.ball ? GPIO_PIN_6 : (GPIO_PIN_6 << 16);
#endif
  }
#endif
  if (phase == 0) {
#ifdef ATLAS_BALL_SENSOR
    dark = raw;
#endif
  } else if (phase == 1) {
#ifdef ATLAS_IR_TRACE
    ir0 = raw;
#endif
    float v = battery(bat);
    voltage = state.ticks < 3 ? v : voltage + 0.1f * (v - voltage);
    state.mv = (int)(1000 * voltage + 0.5f);
  } else {
#ifdef ATLAS_IR_TRACE
    unsigned next = (ir_head + 1U) % 32U;
    ++ir_seq;
    if (next != ir_tail) {
#ifdef ATLAS_IR_RECOVERY
      if (points == 10) {
        ir_queue[ir_head] = (IrSample){ir_seq, dark, ir0, raw, state.blocked, wave};
        ir_head = next;
      }
#else
      ir_queue[ir_head] = (IrSample){ir_seq, dark, ir0, raw, state.blocked};
      ir_head = next;
#endif
    }
#ifdef ATLAS_IR_RECOVERY
    off_cycle = edge;
    points = 0;
    TIM7->CNT = since_off();
    TIM7->CR1 = TIM_CR1_CEN;
    read_point();
#endif
#endif
  }
  Telemetry esc;
  bool ready = speed_ready;
  if (ready) {
    esc = published;
    speed_ready = false;
  }
  report_schedule(&reports, data[0] | ((uint32_t)data[1] << 8), ready ? &esc : NULL, voltage);
  send_reports(&reports);
  state.missed = reports.dropped;
  phase = (phase + 1) % 3;
  state.ticks++;
}

#ifndef ATLAS_BENCH
// Measure the first complete neutral pulse at the GPIO input buffer.
// TIM6 remains active and output stays inhibited for ARM_MS.
static void check_pwm(void)
{
  CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
  DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
  uint32_t edge[4], start = HAL_GetTick();
  for (unsigned i = 0; i < 4; ++i) {
    while (!!(GPIOA->IDR & GPIO_PIN_9) != (i & 1U)) {
      if (HAL_GetTick() - start > 60U) {
        debug_log("PA9 edge timeout\r\n");
        return;
      }
    }
    edge[i] = DWT->CYCCNT;
  }
  char buf[96];
  snprintf(buf, sizeof buf, "PA9 high=%lu period=%lu cycles @%lu Hz\r\n",
           (unsigned long)(edge[2]-edge[1]), (unsigned long)(edge[3]-edge[1]),
           (unsigned long)SystemCoreClock);
  debug_log(buf);
}
#endif

int main(void)
{
#ifdef ATLAS_LINKER
  extern void linker_main(void) __attribute__((noreturn));
  linker_main();
#else
#ifdef ATLAS_RESIDENT
  bool service=esc_start_requested();
#endif
  board_init();
#ifdef ATLAS_RESIDENT
  if(service) esc_start();
#endif
#endif
#ifdef ATLAS_BENCH
  loop_test();
#endif
  debug_log(esc_bias == 3 ? "TLM PA10 high with both pulls\r\n" :
            esc_bias == 2 ? "TLM PA10 follows internal pulls\r\n" :
            esc_bias == 0 ? "TLM PA10 low with both pulls\r\n" : "TLM PA10 varying\r\n");
  started = HAL_GetTick();
#if defined(ATLAS_IR_RECOVERY) || defined(ATLAS_IR_STEP)
  CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
  DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
  __HAL_RCC_TIM7_CLK_ENABLE();
  TIM7->PSC = 159;
#ifdef ATLAS_IR_STEP
  TIM7->ARR = 24;
#else
  TIM7->ARR = 49;
#endif
  TIM7->EGR = TIM_EGR_UG;
  TIM7->SR = 0;
  TIM7->DIER = TIM_DIER_UIE;
  HAL_NVIC_SetPriority(TIM7_IRQn, 1, 0);
  HAL_NVIC_EnableIRQ(TIM7_IRQn);
#endif
  reports.volt_due = 1;  // First filtered voltage at phase 1.
  reports.ball_due = 2;  // First complete optical scan at phase 2.
  start_control();
#ifdef ATLAS_IR_STEP
  TIM7->CR1 = TIM_CR1_CEN;
#endif
#ifdef ATLAS_MOTOR
  HAL_NVIC_SetPriority(USART2_IRQn, 2, 0);
  HAL_NVIC_EnableIRQ(USART2_IRQn);
  USART2->CR1 |= USART_CR1_RXNEIE_RXFNEIE;
#endif
#ifndef ATLAS_BENCH
  check_pwm();
#endif
  uint32_t prev = 0;
#ifndef ATLAS_IR_DARK
  uint32_t log_tick = started;
  uint32_t led_tick = started;
  uint8_t shown = 255;
#endif
  for (;;) {
    __WFI();
    if (prev == state.ticks) continue;
    prev = state.ticks;
    watchdog();
#ifdef ATLAS_RESIDENT
    if (update_requested) enter_update();
#endif
#ifdef ATLAS_IR_TRACE
    trace_ir();
#elif defined(ATLAS_IR_STEP)
    step_log();
#endif
    uint32_t now = HAL_GetTick();
#ifdef ATLAS_IR_DARK
    dark_capture(now);
#else
    // Keep I2C outside the control interrupt. Refresh unchanged state at 10 Hz.
    uint8_t indicator = (GPIOB->IDR & GPIO_PIN_3) ? state.blocked : 4;
    if ((indicator != shown && now - led_tick >= 10) || now - led_tick >= 100) {
      Rgb color = indicator == 4 ? (Rgb){64,64,64} : ball_color(indicator);
      lights(color.r, color.g, color.b);
      shown = indicator;
      led_tick = now;
    }
    if (now - log_tick < 100) continue;
    log_tick = now;
    __disable_irq();
    Status s = state;
    Telemetry report = published;
    uint32_t interval = spacing;
    bool fresh = valid_frames && HAL_GetTick() - report.last_frame < TLM_TIMEOUT_MS;
#if !defined(ATLAS_BENCH) && !defined(ATLAS_MOTOR)
    uint32_t ball_ok = reports.tx[REPORT_BALL].sent, speed_ok = reports.tx[REPORT_SPEED].sent;
    uint32_t volt_ok = reports.tx[REPORT_VOLT].sent;
    uint32_t ball_retry = reports.tx[REPORT_BALL].retries, speed_retry = reports.tx[REPORT_SPEED].retries;
#endif
    __enable_irq();
    char line[224];
    snprintf(
      line, sizeof line, "Atlas mV=%d ir=%d,%d ball=%d cmd=%d us=%d tlm=%lu ok=%lu err=%lu txdrop=%lu sw5=%d rgb=%d blocked=%u opt=%lu/%lu\r\n", s.mv, s.delta0, s.delta1, s.ball, s.live, s.pulse, (unsigned long)(fresh ? report.speed : 0),
      (unsigned long)valid_frames, (unsigned long)errors, (unsigned long)s.missed, s.manual, rgb_ready, (unsigned)s.blocked, (unsigned long)s.positive, (unsigned long)s.decisions);
    debug_log(line);
    snprintf(line, sizeof line,
      "ESC fresh=%u rx=%lu crc=%lu edgeslots=%lu pin=%lu dt=%lu T=%d cV=%u cA=%u mAh=%u eRPM=%lu\r\n",
      (unsigned)fresh, (unsigned long)received, (unsigned long)crc_errors,
      (unsigned long)activity, (GPIOA->IDR >> 10) & 1UL, (unsigned long)interval,
      (unsigned)report.temperature, (unsigned)report.centivolts, (unsigned)report.centiamps,
      (unsigned)report.mah, fresh ? report.speed * 100UL : 0UL);
    debug_log(line);
#if !defined(ATLAS_BENCH) && !defined(ATLAS_MOTOR)
    uint32_t ecr = FDCAN1->ECR;
    snprintf(line, sizeof line, "CAN rx=%lu tec=%lu rec=%lu bo=%lu tx=%lu,%lu,%lu retry=%lu,%lu\r\n",
             (unsigned long)can_commands, ecr & 255UL, (ecr >> 8) & 127UL,
             (FDCAN1->PSR & FDCAN_PSR_BO) ? 1UL : 0UL, ball_ok, speed_ok, volt_ok, ball_retry, speed_retry);
    debug_log(line);
#endif
#ifdef ATLAS_MOTOR
    snprintf(line,sizeof line,"Duty ack=%lu lock=%lu stop=%lu us=%d\r\n",
      (unsigned long)ack,(unsigned long)locked,(unsigned long)!(GPIOB->IDR & GPIO_PIN_5),s.pulse);
    debug_log(line);
#endif
#ifdef ATLAS_BENCH
    snprintf(line, sizeof line, "Bench ticks=%lu adc=%lu,%lu rgb=%u loop=%lu/%lu PA9=off IR=off PB3=%lu PB5=%lu\r\n",
      (unsigned long)s.ticks, (unsigned long)adc_ball, (unsigned long)adc_batt, (unsigned)rgb_ready,
      (unsigned long)loop_pass, (unsigned long)loop_fail, (GPIOB->IDR >> 3) & 1UL, (GPIOB->IDR >> 5) & 1UL);
    debug_log(line);
#endif
#endif /* ATLAS_IR_DARK */
  }
}
