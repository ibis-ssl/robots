/* Exercise actual UART records with a busy transmitter, including wrap and first fault. */
#include <assert.h>
#include "dual_diagnostics.c"
#include "dual_switches.h"
#include "dual_boot_id.h"
dual_control_t dual_control;
dual_input_t dual_inputs[2];
dual_spi_diagnostic_t dual_spi_diagnostic[2];
volatile uint32_t dual_led_status, dual_rx_count;
volatile uint32_t dual_isr_cycles, dual_isr_max_cycles, dual_isr_overruns;
float dual_battery;
static dual_settings_t settings, flash;
static dual_atlas_t atlas;
static unsigned writes;
static bool fail_write;
void dualSettingsInit(void) { settings=flash; }
bool dualSettingsStage(const dual_settings_t *s) { settings=*s; return true; }
bool dualSettingsSave(void)
{
  writes++;
  if (fail_write) return false;
  flash=settings;
  return true;
}
const dual_settings_t *dualSettingsGet(void) { return &settings; }
uint16_t dualSettingsOffset(void) { return 16; }
uint32_t dualSettingsBoardId(void) { return flash.board_id; }
uint32_t dualBoardMicros(void) { return 0; }
static unsigned led_writes, last_mask;
bool dualBoardLed(uint8_t mask) { led_writes++; last_mask=mask; return true; }

static void expect_led(uint32_t now,unsigned mask)
{
  updateLeds(now,&atlas);
  if(last_mask!=mask) fprintf(stderr,"t=%u expected=%u actual=%u\n",now,mask,last_mask);
  assert(last_mask==mask);
}
static void test_led(void)
{
  memset(&dual_control,0,sizeof dual_control);
  dual_led_status=3;
  settings.commissioned=1;settings.enabled_mask=3;
  flash.board_id=0;
  dualDiagnosticInit("keep");expect_led(0,LED_GREEN);
  expect_led(100,LED_GREEN);assert(led_writes==1);
  flash.board_id=1;
  dualDiagnosticInit("keep");expect_led(0,LED_BLUE);
  expect_led(1990,LED_BLUE);expect_led(2000,0);expect_led(2500,LED_GREEN);
  expect_led(2650,0);expect_led(2800,0);
  dual_control.gui.axis[0].initialised=true;
  dual_control.gui.axis[1].initialised=true;
  expect_led(2900,LED_GREEN);expect_led(3050,0);expect_led(3200,LED_GREEN);expect_led(3350,0);
  dual_control.gui.axis[0].initialised=false;
  dual_control.gui.axis[0].mode=DBG_INITIALISE;
  expect_led(3400,LED_RED|LED_GREEN);expect_led(3650,0);
  dual_control.gui.axis[0].mode=DBG_ANGLE;
  expect_led(3700,LED_GREEN);
  dual_control.gui.axis[0].mode=DBG_DUTY;
  atlas.jog_override=true;
  expect_led(3800,LED_RED|LED_BLUE);
  dual_control.gui.axis[0].mode=DBG_IDLE;expect_led(3900,LED_GREEN);
  atlas.jog_override=false;
  dual_rx_count=42;expect_led(4000,LED_GREEN);
  atlas.control_valid=true;atlas.control_at=4100;
  expect_led(4100,LED_MONO);
  atlas.axis[0].request=ATLAS_ANGLE;atlas.axis[0].command_valid=true;atlas.axis[0].command_at=4180;
  expect_led(4270,LED_MONO);expect_led(4280,0);expect_led(4500,LED_MONO);
  atlas.axis[0].request=ATLAS_COAST;
  expect_led(4590,LED_MONO);expect_led(4600,0);
  settings.commissioned=0;expect_led(4700,0);
  dual_control.error=1;
  for(unsigned i=0;i<3;i++) {
    dual_control.fault_axis=i<2?i:255;
    for(unsigned j=0;j<6;j++)
      expect_led(5000+2000*i+150*j,j%2==0 && j/2<=i ? LED_RED : 0);
  }
  dualDiagnosticInit("keep");expect_led(0,LED_RED);
}

static const char *line(void)
{
  static char buf[201];
  unsigned n = uart_write - uart_read;
  assert(n >= 2 && n <= 200);
  for (unsigned i=0; i<n; i++) buf[i] = uart_ring[uart_read++ & 4095];
  buf[n] = 0;
  assert(!strstr(buf,"SW"));
  assert(strchr(buf,'\n') == buf+n-1 && buf[n-2]=='\r');
  return buf;
}
static void test_boot_id(void)
{
  uint8_t samples[DUAL_BOOT_SAMPLES];
  for (unsigned initial=0; initial<3; initial++) {
    for (unsigned mask=0; mask<16; mask++) {
      flash=(dual_settings_t){ .board_id=initial==2 ? DUAL_BOARD_UNASSIGNED : initial,
                               .can_offset=16, .enabled_mask=3, .commissioned=1 };
      flash.axis[1].lut[7]=42;
      dualSettingsInit();
      dual_settings_t expected=flash;
      unsigned keys=mask&3;
      if (keys==1 || keys==2) expected.board_id=keys-1;
      bool change=flash.board_id!=expected.board_id;
      writes=0;
      memset(samples,mask,sizeof samples);
      const char *result=dualBootSelectId(samples);
      assert(!strcmp(result,change?"saved":keys==0?"keep":keys==3?"both":"same"));
      assert(writes==(unsigned)change);
      assert(!memcmp(&settings,&expected,sizeof expected));
      assert(!memcmp(&flash,&expected,sizeof expected));
      dualSettingsInit();
      dualBootSelectId(samples);
      assert(writes==(unsigned)change);
    }
  }
  writes=0;
  memset(samples,1,sizeof samples);
  samples[2]=3;
  assert(!strcmp(dualBootSelectId(samples),"unstable") && !writes);
  samples[2]=13; /* SW2 and SW3 do not affect the selection. */
  fail_write=true;
  assert(!strcmp(dualBootSelectId(samples),"failed") && writes==1);
  assert(settings.board_id==DUAL_BOARD_UNASSIGNED && flash.board_id==settings.board_id);
}
int main(void)
{
  test_boot_id();
  dualDiagnosticInit("keep");
  assert(strstr(line(),"BOOT board_id=unassigned offset=16 uid="));
  dualDiagnosticProcess(199, &atlas);
  assert(uart_read==uart_write);
  for (unsigned i=0; i<16; i++) {
    unsigned dual_switches=dualSwitchMask(~((i & 7U) << 13), ~((i >> 3) << 10));
    assert(dual_switches==i);
    dualDiagnosticProcess(200*(i+1), &atlas);
    const char *s=line();
    assert(strstr(s," mV=") && !strstr(s,"board_id") && strstr(s,"M1_mA=NA"));
  }
  dual_inputs[0].temperature=-0.1f;
  dual_inputs[1].temperature=NAN;
  dualDiagnosticProcess(3400, &atlas);
  assert(strstr(line(),"M0_C=-0.1 M1_mrad=NA M1_mA=NA M1_C=NA"));
  dual_inputs[0].temperature=-40.0f;
  dual_inputs[1].temperature=125.0f;
  dual_battery=-100000.0f;
  dual_control.error=UINT16_MAX;
  dual_control.fault_axis=UINT8_MAX;
  dual_rx_count=can_hw_lost=dual_isr_overruns=UINT32_MAX;
  for (unsigned i=0;i<2;i++) {
    dual_inputs[i].magnetic_valid=dual_inputs[i].current_valid=true;
    dual_inputs[i].magnetic=dual_inputs[i].current=dual_battery;
    dual_inputs[i].spi_errors=UINT32_MAX;
  }
  dualDiagnosticProcess(UINT32_MAX, &atlas);
  assert(strstr(line(),"lost=4294967295 error=65535 axis=255"));
  dualDiagnosticFault(&dual_control,UINT16_MAX,UINT8_MAX,UINT32_MAX);
  uint32_t recorded;
  assert(dualObserverRead(0,OBS_FAULT_BASE+1,&recorded) && recorded==0xffffffU);
  dualDiagnosticProcess(198, &atlas);
  assert(uart_read==uart_write);
  dualDiagnosticProcess(199, &atlas);
  assert(strstr(line(),"FAULT_V2 ms=4294967295 error=65535 axis=255"));
  dualDiagnosticProcess(399, &atlas);
  assert(strstr(line(),"ms=399 mV="));
  assert(!uart_dropped);
  test_led();
}
