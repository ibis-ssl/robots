/* V4 nonblocking UART/LED diagnostics and immutable pre-clear first-fault capture; ISR never formats text. */
#include "dual_diagnostics.h"
#include "dual_observer.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "dual_app.h"
static volatile uint32_t can_hw_lost;
static uint32_t last_report_rx;
enum { UART_LINE_MAX = 200 }; /* ASCII、CRLFを含む */
static uint8_t uart_ring[4096];
static uint32_t uart_write, uart_read, uart_dropped, started, reported;
enum { LED_RED = 1, LED_GREEN = 2, LED_BLUE = 4, LED_MONO = 8 };
static uint8_t startup_led, led_mask = UINT8_MAX;
enum { RGB_BOOT, RGB_GAP, RGB_DISABLED, RGB_JOG, RGB_INIT, RGB_ACTIVE, RGB_IDLE,
       RGB_READY, RGB_M0_ERROR, RGB_M1_ERROR, RGB_BOARD_ERROR };
static uint8_t rgb_state;
static uint32_t led_checked, rgb_since;
static bool boot_display;
static bool enqueue(const char *text,size_t length);
typedef struct {
  uint32_t now_ms,hal_ms,us,cycles,tick,last_us,isr_cycles,isr_max,overruns;
  uint32_t spi_sr,spi_cr1,tim6_cr1,tim6_sr,lease_at;
  uint16_t error;
  uint8_t axis,mode,source,token,gui_mode[2],trial_state[2];
  float output[2],target[2],current_limit[2];
  dual_input_t input[2];
  dual_spi_diagnostic_t spi[2];
} fault_capture_t;
static fault_capture_t fault_capture;
static volatile bool fault_captured;
static bool fault_reported;
void dualDiagnosticFault(const dual_control_t *c,uint16_t error,uint8_t axis,uint32_t now)
{
  if(fault_captured)return;
  dualObserverFault(c,dual_inputs,error,axis,now);
  fault_capture_t *f=&fault_capture;
  f->now_ms=now;f->hal_ms=HAL_GetTick();f->us=dualBoardMicros();f->cycles=DWT->CYCCNT;
  f->tick=c->tick_count;f->last_us=c->last_us;f->isr_cycles=dual_isr_cycles;
  f->isr_max=dual_isr_max_cycles;f->overruns=dual_isr_overruns;
  f->spi_sr=SPI2->SR;f->spi_cr1=SPI2->CR1;f->tim6_cr1=TIM6->CR1;f->tim6_sr=TIM6->SR;
  f->error=error;f->axis=axis;f->mode=c->mode;f->source=c->gui.source;f->token=c->gui.token;f->lease_at=c->gui.lease_at;
  for(unsigned i=0;i<2;i++) {
    f->input[i]=dual_inputs[i];f->spi[i]=dual_spi_diagnostic[i];
    f->gui_mode[i]=c->gui.axis[i].mode;f->trial_state[i]=c->axis[i].trial.state;
    f->output[i]=c->axis[i].output;f->target[i]=c->gui.axis[i].target;f->current_limit[i]=c->axis[i].current_limit;
  }
  __DMB();fault_captured=true;
}
static void formatTemperature(char out[16], float value)
{
  if (!(value >= -40.0f && value <= 125.0f)) {
    memcpy(out, "NA", 3);
    return;
  }
  int t = (int)lroundf(value * 10.0f);
  unsigned magnitude = (unsigned)(t < 0 ? -t : t);
  (void)snprintf(out, 16, "%s%u.%u", t < 0 ? "-" : "", magnitude / 10, magnitude % 10);
}
static void formatMilli(char out[16], float value)
{
  /* Integer formatting avoids printf float support; invalid samples remain explicit. */
  if (value >= -100000.0f && value <= 100000.0f)
    (void)snprintf(out, 16, "%ld", (long)(value * 1000.0f));
  else
    memcpy(out, "NA", 3);
}
static bool enqueue(const char * text, size_t length)
{
  if (length > UART_LINE_MAX || length > sizeof uart_ring - (uart_write - uart_read)) {
    uart_dropped++;
    return false;
  }
  for (size_t i = 0; i < length; i++) uart_ring[(uart_write + i) & 4095] = text[i];
  uart_write += (uint32_t)length;
  return true;
}
static void pump(void)
{
  /* Poll ready bytes only. Never wait for UART or put printf in an ISR. */
  for (unsigned i = 0; i < 32 && uart_read != uart_write && (USART3->ISR & USART_ISR_TXE); i++) {
    USART3->TDR = uart_ring[uart_read & 4095];
    uart_read++;
  }
}
void dualDiagnosticInit(const char *id_result)
{
  started = HAL_GetTick();
  reported = started;
  led_checked = started - 10U;
  rgb_since = started;
  rgb_state = RGB_BOOT;
  boot_display = true;
  const char *id;
  switch (dualSettingsBoardId()) {
    case 0:
      id = "0";
      startup_led = LED_GREEN;
      break;
    case 1:
      id = "1";
      startup_led = LED_BLUE;
      break;
    default:
      id = "unassigned";
      startup_led = LED_RED | LED_GREEN;
      break;
  }
  char text[UART_LINE_MAX + 1];
  int n = snprintf(text, sizeof text,
      "BOOT board_id=%s offset=%u uid=%08lx-%08lx-%08lx no_motor=%u id_select=%s\r\n",
      id, (unsigned)dualSettingsOffset(), (unsigned long)HAL_GetUIDw0(), (unsigned long)HAL_GetUIDw1(),
      (unsigned long)HAL_GetUIDw2(), (unsigned)DUAL_NO_MOTOR_TEST, id_result);
  if (n > 0) enqueue(text, (size_t)n);
}
void dualDiagnosticCanLost(void)
{
  can_hw_lost++;
}
/* D8の状態とD5の有効期限を同じ制御周期から読む。I2Cは割り込みを戻してから扱う。 */
static void updateLeds(uint32_t now, const dual_atlas_t *a)
{
  if (dual_led_status != 3 || now - led_checked < 10U) return;
  led_checked = now;
  bool active = false, initializing = false, calibrated = true, missing = false;
  uint32_t irq = __get_PRIMASK();
  __disable_irq();
  const bool fault = dual_control.error != 0;
  const unsigned axis = dual_control.fault_axis;
  const bool local = a->jog_override;
  const bool control = !local && a->control_valid && now - a->control_at < ATLAS_CONTROL_MS;
  for (unsigned i = 0; i < 2; i++) {
    const dual_debug_axis_t *g = &dual_control.gui.axis[i];
    const dual_atlas_axis_t *v = &a->axis[i];
    active |= g->mode == DBG_DUTY || g->mode == DBG_ANGLE;
    initializing |= g->mode == DBG_INITIALISE || g->mode == DBG_PAUSED;
    calibrated &= g->initialised;
    if (v->request == ATLAS_DUTY || v->request == ATLAS_ANGLE)
      missing |= !v->command_valid || now - v->command_at >= ATLAS_COMMAND_MS;
  }
  __set_PRIMASK(irq);

  uint32_t elapsed = now - started;
  if (elapsed >= 2500U || fault || active || initializing) boot_display = false;
  uint8_t state;
  if (fault) state = axis == 0 ? RGB_M0_ERROR : axis == 1 ? RGB_M1_ERROR : RGB_BOARD_ERROR;
  else if (boot_display && dualSettingsBoardId() <= 1) state = elapsed < 2000U ? RGB_BOOT : RGB_GAP;
  else if (DUAL_NO_MOTOR_TEST || dualSettingsBoardId() > 1)
    state = RGB_DISABLED;
  else if (active && local) state = RGB_JOG;
  else if (initializing) state = RGB_INIT;
  else if (active) state = RGB_ACTIVE;
  else state = calibrated ? RGB_READY : RGB_IDLE;

  if (state != rgb_state) {
    rgb_state = state;
    rgb_since = now;
  }
  uint32_t phase = (now - rgb_since) % 2000U;
  uint8_t mask = 0;
  switch (state) {
    case RGB_BOOT: mask = startup_led; break;
    case RGB_GAP: break;
    case RGB_DISABLED: mask = LED_RED | LED_GREEN; break;
    case RGB_JOG: mask = LED_RED | LED_BLUE; break;
    case RGB_INIT: if (phase % 500U < 250U) mask = LED_RED | LED_GREEN; break;
    case RGB_ACTIVE: mask = LED_GREEN; break;
    default: {
      bool error = state >= RGB_M0_ERROR;
      unsigned count = error ? state - RGB_M0_ERROR + 1U : (state == RGB_READY ? 2U : 1U);
      if (phase < count * 300U && phase % 300U < 150U) mask = error ? LED_RED : LED_GREEN;
      break;
    }
  }
  if (control && (!missing || elapsed % 500U < 250U)) mask |= LED_MONO;
  if (led_mask != mask && dualBoardLed(mask)) led_mask = mask;
}
void dualDiagnosticProcess(uint32_t now, const dual_atlas_t *atlas)
{
  pump();
  updateLeds(now, atlas);
  if (now - reported >= 200) {
    reported = now;
    uint32_t received = dual_rx_count;
    uint32_t interval_rx = received - last_report_rx;
    last_report_rx = received;
    char text[UART_LINE_MAX + 1];
    int n;
    if (fault_captured && !fault_reported) {
      /* 初回だけ通常行と差し替える。詳細は停止処理前のRAM退避値を保持する。 */
      __DMB();
      const fault_capture_t *f = &fault_capture;
      n = snprintf(text, sizeof text,
          "FAULT_V2 ms=%lu error=%u axis=%u "
          "age_ms=%lu/%lu spi_errors=%lu/%lu overruns=%lu\r\n",
          (unsigned long)f->now_ms, f->error, f->axis,
          (unsigned long)(f->now_ms - f->input[0].magnetic_at),
          (unsigned long)(f->now_ms - f->input[1].magnetic_at),
          (unsigned long)f->input[0].spi_errors, (unsigned long)f->input[1].spi_errors,
          (unsigned long)f->overruns);
      fault_reported = n > 0 && enqueue(text, (size_t)n);
    } else {
      dual_input_t input[2];
      uint32_t irq = __get_PRIMASK();
      __disable_irq();
      memcpy(input, dual_inputs, sizeof input);
      const float battery = dual_battery;
      const unsigned error = dual_control.error, axis = dual_control.fault_axis;
      __set_PRIMASK(irq);
      char voltage[16], current[2][16], magnetic[2][16], temp[2][16];
      formatMilli(voltage, battery);
      for (unsigned i = 0; i < 2; i++) {
        formatTemperature(temp[i], input[i].temperature);
        formatMilli(current[i], input[i].current_valid ? input[i].current : NAN);
        formatMilli(magnetic[i], input[i].magnetic_valid ? input[i].magnetic : NAN);
      }
      n = snprintf(text, sizeof text,
          "ms=%lu mV=%s M0_mrad=%s M0_mA=%s M0_C=%s "
          "M1_mrad=%s M1_mA=%s M1_C=%s rx=%lu lost=%lu error=%u axis=%u\r\n",
          (unsigned long)now, voltage,
          magnetic[0], current[0], temp[0], magnetic[1], current[1], temp[1],
          (unsigned long)interval_rx, (unsigned long)can_hw_lost, error, axis);
      if (n > 0) enqueue(text, (size_t)n);
    }
  }
  pump();
}
