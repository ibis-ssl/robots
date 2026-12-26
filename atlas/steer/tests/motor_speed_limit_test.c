/* rpm換算と加速方向の速度制限・反転時の減速許可を検証する。 */
#include "motor_speed_limit.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
int main(void)
{
  assert(fabsf(motorSpeedRpm(1024, 1)-15000.0f)<0.01f);
  assert(fabsf(motorSpeedRpm(-4096, 4)+15000.0f)<0.01f);
  assert(motorSpeedRpm(0,0)==0);
  const int32_t max=1680;
  for (int sign=-1; sign<=1; sign+=2) {
    assert(motorSpeedLimitedDuty(sign*max, -sign*23999.0f, max)==sign*max);
    assert(motorSpeedLimitedDuty(sign*max, -sign*27000.0f, max)==sign*840);
    assert(motorSpeedLimitedDuty(sign*100, -sign*27000.0f, max)==sign*100);
    assert(motorSpeedLimitedDuty(sign*max, -sign*30000.0f, max)==0);
    assert(motorSpeedLimitedDuty(sign*max, -sign*33000.0f, max)==0);
    assert(motorSpeedLimitedDuty(sign*max, sign*33000.0f, max)==sign*max);
    assert(motorSpeedLimitedDuty(0, sign*33000.0f, max)==0);
  }
  puts("PASS: motor rpm conversion, taper, cutoff, reverse braking, zero command");
}
