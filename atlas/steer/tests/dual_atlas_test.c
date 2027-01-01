/* Atlasの2軸一括指令・期限境界・SPI帰還・基板FAULTと旧Flash移行を実機なしで検証する。 */
#include "dual_atlas.h"
#include "dual_thermistor.h"
#include "dual_debug_control.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
static dual_settings_t s;
static dual_control_t c;
static dual_atlas_t a;
static dual_input_t in[2];
static void init(unsigned id) {
  dualSettingsDefaults(&s);s.board_id=id;
  dualControlInit(&c,&s,0);dualAtlasInit(&a);memset(in,0,sizeof in);
  for(unsigned i=0;i<2;i++) { in[i].magnetic_valid=true;in[i].current_valid=true;in[i].current=.8f;in[i].temperature=NAN; }
}
static void tickKeys(uint32_t now,uint8_t switches) {
  for(unsigned i=0;i<2;i++) { in[i].magnetic_at=now;in[i].adc_at=now;in[i].adc_us=now*1000U;in[i].adc_sequence++; }
  c.timing_valid=false;
  dualAtlasBeforeTick(&a,&c,&s,in,now,switches);
  dualControlTick(&c,&s,in,now,now*1000U);
  dualAtlasAfterTick(&a,&c,in,now);
}
static void tick(uint32_t now) { tickKeys(now,0); }
static void hold(uint32_t now,uint8_t switches) {
  for(unsigned i=0;i<80;i++) tickKeys(now+i/2,switches);
}
static bool board(unsigned x,unsigned y,uint32_t at) {
  uint8_t d[2]={(uint8_t)x,(uint8_t)y};
  return dualAtlasReceive(&a,&c,&s,in,0x350+(uint16_t)s.board_id*2,d,2,at,at);
}
static const uint8_t duty[8]={0xe8,3,50,40,0x18,0xfc,25,160};
static bool command(const uint8_t d[8],uint32_t at) {
  return dualAtlasReceive(&a,&c,&s,in,0x130+(uint16_t)s.board_id*2,d,8,at,at);
}
static void near(float actual,float expected) {
  if(fabsf(actual-expected)>=.0001f)fprintf(stderr,"near: actual=%g expected=%g control_at=%lu command_at=%lu mode=%u gui=%u trial=%u error=%u\n",actual,expected,(unsigned long)a.control_at,(unsigned long)a.axis[0].command_at,c.mode,c.gui.axis[0].mode,c.axis[0].trial.state,c.error);
  assert(fabsf(actual-expected)<.0001f);
}
/* Match both production dispatch paths at the same AB error/velocity/profile,
   including the 1..2 degree region which the old neutral PD ignored. */
static void neutralMatchesAngle(unsigned i,float error,float velocity,float kp,float kd,unsigned deadband,unsigned minimum) {
  init(0);c.gui.source=DBG_ATLAS;c.tick_count=1;
  s.steering[i]=(dual_steering_t){kp,0,kd,(uint8_t)deadband,(uint8_t)minimum,0};
  dual_debug_axis_t *g=&c.gui.axis[i];
  in[i].count=(int32_t)lroundf(error*s.axis[i].counts_per_turn/360.0f);
  g->previous_count=in[i].count;g->velocity=velocity;g->mode=DBG_INITIALISE;g->angle_duty=300;
  g->motion.state=3;g->motion.first=-(int32_t)s.axis[i].counts_per_turn;g->motion.second=(int32_t)s.axis[i].counts_per_turn;
  dual_control_t normal=c;
  dualDebugTick(&c,&s,in,0);
  normal.axis[i].angle=c.axis[i].angle;normal.gui.axis[i].mode=DBG_ANGLE;normal.gui.axis[i].target=0;
  dualDebugTick(&normal,&s,in,0);
  near(c.axis[i].output,normal.axis[i].output);assert(fabsf(c.axis[i].output)<=.3f);
  if(error>1 && error<2 && deadband<10)assert(c.axis[i].output>.01f);
}
static void testJog(void) {
  enum { S2=4, S3=8 };
  init(0);s.axis[1].current_limit=.75f;
  hold(0,S2);near(c.axis[0].output,0);near(c.axis[1].output,0);
  hold(40,0);
  assert(board(2,2,80) && command(duty,80));
  tickKeys(80,S2);near(c.axis[0].output,.1f);
  hold(81,S2);near(c.axis[0].output,.2f);near(c.axis[1].output,.2f);
  near(c.axis[0].current_limit,1);near(c.axis[1].current_limit,1.0f);
  assert(!board(0,0,121) && !command(duty,121));
  tickKeys(4000,S2|3);near(c.axis[0].output,.2f);near(c.axis[1].output,.2f);
  tick(4001);near(c.axis[0].output,0);near(c.axis[1].output,0);
  hold(4002,0);assert(!command(duty,4042));
  assert(board(2,2,4042) && command(duty,4042));tick(4042);near(c.axis[0].output,.1f);
  hold(4043,S3);near(c.axis[0].output,-.2f);near(c.axis[1].output,-.2f);
  tickKeys(4083,S2|S3);near(c.axis[0].output,0);near(c.axis[1].output,0);
  hold(4084,S2);near(c.axis[0].output,0);
  hold(4124,0);hold(4164,S2);near(c.axis[0].output,.2f);
  tickKeys(4204,S3);near(c.axis[0].output,0);near(c.axis[1].output,0);
  hold(4205,S3);near(c.axis[0].output,0);
  init(1);hold(0,0);assert(board(3,3,40));tick(40);
  hold(41,S3);near(c.axis[0].output,-.2f);near(c.axis[1].output,-.2f);
  assert(!c.gui.axis[0].initialised && !c.gui.axis[1].initialised);
  assert(dualAtlasReceive(&a,&c,&s,in,0,duty,8,81,81));
  tickKeys(81,S3);assert(c.error==DUAL_ERR_REMOTE);near(c.axis[0].output,0);near(c.axis[1].output,0);
  /* 角度保持を中断しても、解放後は再指令までcoast。確定済みの原点は残す。 */
  init(0);hold(0,0);assert(board(1,0,40));
  c.gui.axis[0].initialised=true;c.axis[0].reference_valid=true;
  c.gui.axis[0].left=-10;c.gui.axis[0].right=10;
  uint8_t angle[8]={0xe8,3,50,100};
  assert(dualAtlasReceive(&a,&c,&s,in,0x120,angle,8,40,40));
  tick(40);assert(c.gui.axis[0].mode==DBG_ANGLE);
  hold(41,S3);near(c.axis[0].output,-.2f);near(c.axis[1].output,-.2f);
  assert(!dualAtlasReceive(&a,&c,&s,in,0x120,angle,8,81,81));
  hold(81,0);near(c.axis[0].output,0);near(c.axis[1].output,0);
  assert(c.gui.axis[0].initialised && c.axis[0].reference_valid);
  assert(board(1,0,121));tick(121);near(c.axis[0].output,0);
  assert(dualAtlasReceive(&a,&c,&s,in,0x120,angle,8,122,122));tick(122);
  assert(c.gui.axis[0].mode==DBG_ANGLE && c.axis[0].output>0);
  init(0);hold(0,0);hold(40,S2);in[1].magnetic_valid=false;tickKeys(80,S2);
  assert(c.error==DUAL_ERR_SENSOR);near(c.axis[0].output,0);near(c.axis[1].output,0);
  init(0);hold(0,0);hold(40,S3);dualControlUpdate(&c,80);tickKeys(80,S3);
  assert(c.mode==DUAL_UPDATING);near(c.axis[0].output,0);near(c.axis[1].output,0);
  init(0);s.enabled_mask=1;hold(0,0);hold(40,S2);dualAtlasBusOff(&a,&c,80);tickKeys(80,S2);near(c.axis[0].output,.2f);near(c.axis[1].output,.2f);
  init(0);s.axis[1].current_limit=0;hold(0,0);hold(40,S3);dualAtlasBusOff(&a,&c,80);tickKeys(80,S3);near(c.axis[0].output,-.2f);near(c.axis[1].output,-.2f);
}
int main(void) {
  testJog();
  neutralMatchesAngle(0,3,0,5,.1f,10,16);
  neutralMatchesAngle(0,3,0,2,.1f,10,0);
  neutralMatchesAngle(1,3,50,5,.5f,10,0);
  neutralMatchesAngle(1,-3,0,.5f,.1f,10,40);
  neutralMatchesAngle(0,1.5f,0,5,.1f,5,0);
  neutralMatchesAngle(1,1.5f,0,5,.1f,20,0);
  neutralMatchesAngle(0,30,0,25,.1f,10,16);
  /* The fixed completion predicate still requires 100 ms at neutral. */
  init(0);c.gui.source=DBG_ATLAS;c.tick_count=1;
  c.gui.axis[0].mode=DBG_INITIALISE;c.gui.axis[0].angle_duty=300;
  c.gui.axis[0].motion.state=3;c.gui.axis[0].motion.first=-(int32_t)s.axis[0].counts_per_turn;
  c.gui.axis[0].motion.second=(int32_t)s.axis[0].counts_per_turn;
  dualDebugTick(&c,&s,in,0);assert(!c.gui.axis[0].initialised);near(c.axis[0].output,0);
  c.gui.lease_at=99;in[0].magnetic_at=in[1].magnetic_at=99;
  in[0].adc_sequence++;
  dualDebugTick(&c,&s,in,99);assert(!c.gui.axis[0].initialised);
  c.gui.lease_at=100;in[0].magnetic_at=in[1].magnetic_at=100;
  in[0].adc_sequence++;
  dualDebugTick(&c,&s,in,100);assert(c.gui.axis[0].initialised && c.axis[0].reference_valid);
  assert(c.gui.axis[0].mode==DBG_IDLE);near(c.axis[0].output,0);
  init(0);assert(board(2,2,0));assert(command(duty,0));tick(0);
  near(c.axis[0].output,.1f);near(c.axis[1].output,-.1f);near(c.axis[0].current_limit,.5f);
  uint8_t full[8];memcpy(full,duty,8);full[2]=full[6]=200;
  assert(command(full,1));tick(1);
  near(c.axis[0].current_limit,2);near(c.axis[1].current_limit,2);
  full[6]=201;assert(!command(full,2));
  dualAtlasBusOff(&a,&c,2);tick(2);
  assert(!a.control_valid && !c.error && !command(duty,2));
  near(c.axis[0].output,0);near(c.axis[1].output,0);
  init(0);assert(board(2,2,0));assert(command(duty,0));tick(0);
  tick(99);near(c.axis[0].output,.1f);tick(100);near(c.axis[0].output,0);assert(!c.error);
  assert(command(duty,101));tick(101);near(c.axis[0].output,.1f);
  assert(command(duty,499));tick(499);near(c.axis[0].output,.1f);
  tick(500);assert(!a.control_valid && !c.error);near(c.axis[0].output,0);
  assert(!command(duty,501));assert(board(2,2,502));assert(command(duty,502));tick(502);near(c.axis[1].output,-.1f);
  uint8_t invalid[8];memcpy(invalid,duty,8);invalid[6]=255;
  assert(!command(invalid,503));assert(a.axis[0].command_at==502);near(c.axis[0].current_limit,.5f);
  memcpy(invalid,duty,8);invalid[0]=0;invalid[1]=128;assert(!command(invalid,503));
  memcpy(invalid,duty,8);invalid[3]=161;assert(!command(invalid,503));
  assert(!dualAtlasReceive(&a,&c,&s,in,0x130,duty,7,503,503));
  assert(!dualAtlasReceive(&a,&c,&s,in,0x120,duty,8,503,503));
  memcpy(invalid,duty,8);invalid[2]=0;assert(command(invalid,504));tick(504);
  near(c.axis[0].output,0);near(c.axis[0].current_limit,0);near(c.axis[1].output,-.1f);
  assert(command(duty,505));tick(505);near(c.axis[0].output,.1f);
  /* 上限を超える有効なDuty目標は同送上限へ制限する。 */
  memcpy(invalid,duty,8);invalid[3]=10;assert(command(invalid,506));tick(506);near(c.axis[0].output,.05f);
  /* Duty 0の長時間待機後も、後続の指令でアームを取り直す。 */
  init(0);assert(board(2,2,0));memcpy(invalid,duty,8);invalid[0]=invalid[1]=0;
  for(unsigned t=0;t<=4000;t+=2) { if(t%100==0)assert(board(2,2,t));assert(command(invalid,t));tick(t); }
  assert(command(duty,4002));tick(4002);near(c.axis[0].output,.1f);
  /* 通常運転は3秒で切れず、最新の指令が届く間は継続する。 */
  for(unsigned t=4004;t<=8000;t+=2) { if(t%100==0)assert(board(2,2,t));assert(command(duty,t));tick(t);near(c.axis[0].output,.1f); }
  init(1);assert(board(2,2,0));assert(!dualAtlasReceive(&a,&c,&s,in,0x130,duty,8,0,0));assert(command(duty,0));tick(0);
  assert(!dualAtlasReceive(&a,&c,&s,in,0x351,duty,2,0,0));
  uint8_t out[8];dualAtlasFeedback(&a,&c,in,0,out);assert(out[0]==0 && out[1]==128 && out[2]==0x20 && out[3]==3);
  dualAtlasTemperature(in,23.456f,out);assert(out[0]==0 && out[1]==128);
  assert(isnan(dualThermistorC(0)) && isnan(dualThermistorC(4095)));
  assert(isnan(dualThermistorC(206)) && isnan(dualThermistorC(3899)));
  near(dualThermistorC(207),125);near(dualThermistorC(3898),-40);
  near(dualThermistorC(3001),0);near(dualThermistorC(1203),50);
  near(dualThermistorC(1953),27.5f);near(dualThermistorC(364),100);
  for(unsigned raw=208;raw<=3898;raw++) assert(dualThermistorC(raw)<dualThermistorC(raw-1));
  in[0].temperature=dualThermistorC(2048);in[1].temperature=dualThermistorC(3321);
  dualAtlasTemperature(in,23.456f,out);assert(!memcmp(out,(uint8_t[]){250,0,156,255,0xa0,0x5b},6));
  dualAtlasTemperature(in,NAN,out);assert(out[4]==255 && out[5]==255);
  dualAtlasTemperature(in,-1,out);assert(out[4]==255 && out[5]==255);
  dualAtlasTemperature(in,65.535f,out);assert(out[4]==255 && out[5]==255);
  dualAtlasTemperature(in,65.534f,out);assert(out[4]==254 && out[5]==255);
  dualAtlasTemperature(in,0,out);assert(out[4]==0 && out[5]==0);
  in[0].temperature=NAN;dualAtlasTemperature(in,23.456f,out);assert(!memcmp(out,(uint8_t[]){0,128,156,255},4));
  /* 初期校正完了を模擬し、SPIの0/2pi境界を連続角として返す。内部AB角は変えない。 */
  c.gui.axis[0].initialised=true;c.axis[0].reference_valid=true;in[0].magnetic=6.2f;
  dualAtlasAfterTick(&a,&c,in,0);in[0].magnetic=.1f;dualAtlasAfterTick(&a,&c,in,0);
  dualAtlasFeedback(&a,&c,in,0,out);assert((out[0]|out[1]<<8)==183);near(c.axis[0].angle,0);
  assert(board(0,2,1));assert(c.gui.axis[0].initialised);assert(dualAtlasState(&a,&c,0)==3);
  dualAtlasCalibration(&a,&c,&s,out);assert((out[2]&1) && out[3]==3);
  /* 累積角がint16 mradの範囲外でも、初期位相と相対帰還は有効。 */
  a.axis[0].initial_angle=6.28318530718f*8+.25f;
  a.axis[0].spi_continuous=a.axis[0].initial_angle+.1f;
  dualAtlasCalibration(&a,&c,&s,out);assert((out[0]|out[1]<<8)==250 && (out[2]&1) && out[3]==3);
  dualAtlasFeedback(&a,&c,in,0,out);assert((out[0]|out[1]<<8)==100);
  in[0].current_valid=false;dualAtlasFeedback(&a,&c,in,2,out);assert(out[2]==255 && out[3]==255);
  /* 片軸初期化・周期再送・中断後の再要求。 */
  init(0);assert(board(0,0,0));memcpy(invalid,duty,8);invalid[3]=0;assert(command(invalid,0));
  assert(board(3,0,0));tick(0);assert(c.gui.axis[0].mode==DBG_INITIALISE && a.axis[0].init_consumed);
  assert(c.gui.axis[0].angle_duty==300);
  assert(c.gui.axis[0].init_duty==300);
  near(c.axis[0].current_limit,1.0f);
  c.gui.axis[0].motion.travel=123;assert(board(3,0,1));tick(1);assert(c.gui.axis[0].motion.travel>=123);
  assert(board(0,0,2));assert(!c.gui.axis[0].initialised);assert(board(3,0,3));tick(3);assert(c.gui.axis[0].mode==DBG_INITIALISE);
  tick(503);assert(c.gui.axis[0].mode==DBG_IDLE);assert(board(3,0,504));tick(504);assert(c.gui.axis[0].mode==DBG_IDLE);
  assert(board(0,0,505));assert(board(3,0,506));tick(506);assert(c.gui.axis[0].mode==DBG_INITIALISE);
  /* 旧保存上限にかかわらず両軸とも初期化の駆動時だけ1.5 A。 */
  init(1);s.axis[1].current_limit=.75f;
  assert(board(3,3,0));tick(0);
  assert(c.gui.axis[0].mode==DBG_INITIALISE && c.gui.axis[1].mode==DBG_INITIALISE);
  near(c.axis[0].current_limit,1.0f);near(c.axis[1].current_limit,1.0f);
  tick(100);near(c.axis[0].output,.3f);near(c.axis[1].output,.3f);
  near(c.axis[0].current_limit,1.5f);near(c.axis[1].current_limit,1.5f);
  c.gui.axis[0].motion.state=3;c.gui.axis[0].motion.first=0;
  c.gui.axis[0].motion.second=(int32_t)(s.axis[0].counts_per_turn*2);
  tick(101);near(c.axis[0].current_limit,1.5f);near(c.axis[0].output,-.3f); /* Neutral return uses the same 30% ceiling. */
  /* 角度パケットは現行AB制御へ入り、同送Duty上限と電流上限を守る。 */
  init(0);assert(board(1,0,0));c.gui.axis[0].initialised=true;c.gui.axis[0].left=-10;c.gui.axis[0].right=10;
  c.axis[0].reference_valid=true;
  uint8_t angle_command[8]={0xd0,7,25,10,0,0,0,0};
  assert(dualAtlasReceive(&a,&c,&s,in,0x120,angle_command,8,0,0));tick(0);
  near(c.axis[0].output,.05f);near(c.axis[0].current_limit,.25f);assert(c.gui.axis[0].target==2);
  angle_command[3]=200;
  assert(dualAtlasReceive(&a,&c,&s,in,0x120,angle_command,8,0,0));tick(0);
  assert(c.axis[0].output>.8f && c.axis[0].output<=1.0f);
  angle_command[3]=201;assert(!dualAtlasReceive(&a,&c,&s,in,0x120,angle_command,8,0,0));
  angle_command[3]=10;assert(dualAtlasReceive(&a,&c,&s,in,0x120,angle_command,8,0,0));tick(0);
  memcpy(invalid,angle_command,8);invalid[0]=255;invalid[1]=127;
  assert(!dualAtlasReceive(&a,&c,&s,in,0x120,invalid,8,1,1));assert(c.gui.axis[0].target==2);
  tick(100);near(c.axis[0].output,0);assert(c.gui.axis[0].initialised);
  assert(dualAtlasReceive(&a,&c,&s,in,0x120,angle_command,8,101,101));tick(101);near(c.axis[0].output,.05f);
  s.steering[0].kp=25.0f;
  tick(102);near(c.axis[0].output,.05f);
  assert(board(2,0,102));tick(102);near(c.axis[0].output,0); /* モード変更だけで再生しない。 */
  /* どちらかのSPI異常でも基板全体のエラーと両軸coastになる。 */
  init(0);assert(board(2,2,0));assert(command(duty,0));tick(0);in[1].magnetic_valid=false;tick(20);
  assert(c.error==DUAL_ERR_SENSOR && c.fault_axis==1);near(c.axis[0].output,0);near(c.axis[1].output,0);
  /* 時刻周回でも期限は符号なし差分で判定する。 */
  init(0);uint32_t start=UINT32_MAX-49U;assert(board(2,2,start));assert(command(duty,start));tick(49);near(c.axis[0].output,.1f);tick(50);near(c.axis[0].output,0);
  init(0);s.board_id=DUAL_BOARD_UNASSIGNED;assert(!command(duty,0));s.board_id=0;s.commissioned=0;assert(board(2,2,0));
  init(0);assert(board(2,2,0));assert(command(duty,0));tick(0);
  uint8_t error[8]={0};assert(dualAtlasReceive(&a,&c,&s,in,0,error,8,1,1));tick(1);
  assert(c.error==DUAL_ERR_REMOTE && a.remote_error);assert(dualAtlasState(&a,&c,0)==6 && dualAtlasState(&a,&c,1)==6);
  assert(!command(duty,2));near(c.axis[0].output,0);near(c.axis[1].output,0);
  /* V3設定の軸情報・旧更新offsetを維持し、board_idを勝手に推定しない。 */
  init(1);s.can_offset=16;s.axis[1].lut[20]=1;
  uint8_t old[1184]={0};uint32_t header[4]={DUAL_SETTINGS_MAGIC,3,8,1152};
  memcpy(old,header,16);memcpy(old+16,&s,1152);uint32_t crc=dualCrc(old,1168);memcpy(old+1168,&crc,4);
  uint64_t commit=DUAL_SETTINGS_COMMIT;memcpy(old+1176,&commit,8);dual_settings_t decoded;
  assert(dualSettingsDecode(old,&decoded,NULL));assert(decoded.board_id==DUAL_BOARD_UNASSIGNED && decoded.can_offset==16 && decoded.axis[1].lut[20]==1);
  old[1170]^=1;assert(!dualSettingsDecode(old,&decoded,NULL));
  dual_settings_record_t record={.magic=DUAL_SETTINGS_MAGIC,.version=DUAL_SETTINGS_VERSION,.size=sizeof s,.payload=s,.commit=DUAL_SETTINGS_COMMIT};
  record.crc=dualCrc(&record,offsetof(dual_settings_record_t,crc));assert(dualSettingsDecode(&record,&decoded,NULL) && decoded.board_id==1);
  uint8_t page[4096];memset(page,255,sizeof page);
  old[1170]^=1;memcpy(page,old,sizeof old);record.generation=8;
  record.payload.steering[0].kp=6.0f;
  record.payload.steering[1].kd=.25f;
  record.payload.steering[1].deadband=0;
  record.crc=dualCrc(&record,offsetof(dual_settings_record_t,crc));
  memcpy(page+DUAL_SETTINGS_EXTENDED_OFFSET,&record,sizeof record);
  assert(dualSettingsPageDecode(page,&decoded,NULL) && decoded.board_id==1 && decoded.can_offset==16);
  assert(decoded.steering[0].kp==6.0f && decoded.steering[1].deadband==10 && decoded.steering[1].kd==.25f);
  uint8_t v4[1192]={0};uint32_t v4_header[4]={DUAL_SETTINGS_MAGIC,4,8,1160};
  memcpy(v4,v4_header,16);memcpy(v4+16,&s,1160);crc=dualCrc(v4,1176);memcpy(v4+1176,&crc,4);
  memcpy(v4+1184,&commit,8);memcpy(page+DUAL_SETTINGS_EXTENDED_OFFSET,v4,sizeof v4);
  assert(dualSettingsPageDecode(page,&decoded,NULL) && decoded.board_id==1 && decoded.can_offset==16);
  assert(decoded.steering[0].kp==5.0f && decoded.steering[1].min_duty==16);
  uint8_t v5[1208]={0};uint32_t v5_header[4]={DUAL_SETTINGS_MAGIC,5,8,1176};
  uint16_t v5_gain[3]={900,20,60};
  memcpy(v5,v5_header,16);memcpy(v5+16,&s,1160);memcpy(v5+1176,v5_gain,sizeof v5_gain);
  v5[1182]=30;v5[1183]=15;crc=dualCrc(v5,1192);memcpy(v5+1192,&crc,4);
  memcpy(v5+1200,&commit,8);memcpy(page+DUAL_SETTINGS_EXTENDED_OFFSET,v5,sizeof v5);
  assert(dualSettingsPageDecode(page,&decoded,NULL) && decoded.board_id==1 && decoded.can_offset==16);
  assert(decoded.steering[0].kp==.9f && decoded.steering[0].ki==0 &&
         decoded.steering[0].deadband==30 && decoded.steering[1].kp==5.0f && decoded.steering[1].min_duty==16);
  /* 旧ブートからは先頭が完全なV3として読め、追加recordを無視して同じ更新offsetを得る。 */
  assert(dualSettingsDecode(page,&decoded,NULL) && decoded.can_offset==16 && decoded.board_id==DUAL_BOARD_UNASSIGNED);
  memset(page+1176,255,8);assert(!dualSettingsPageDecode(page,&decoded,NULL));
  puts("Atlas: atomic pairs, deadlines/recovery, steering gain saturation, initialization, SPI feedback, FAULT and V3–V6 settings passed");
}
