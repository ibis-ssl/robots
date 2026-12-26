/* Verify full-period rank sums, display window eviction, reset and accumulator limits. */
#include "dual_current_average.h"
#include <assert.h>
#include <stdio.h>
int main(void)
{
  uint16_t samples[DUAL_CURRENT_HALF_WORDS];
  uint32_t sum[3];
  for (unsigned n=0;n<DUAL_CURRENT_SAMPLES;n++) {
    samples[3*n]=(uint16_t)(n%16*100);
    samples[3*n+1]=(uint16_t)(4095-n%16*100);
    samples[3*n+2]=2000;
  }
  dualCurrentSum(samples,sum);
  assert(sum[0]==120000 && sum[1]==535200 && sum[2]==320000);
  /* A nonflat 16-phase waveform must be averaged, not its first phase alone. */
  assert(sum[0]/DUAL_CURRENT_SAMPLES==750 && samples[0]==0);
  dual_current_average_t average;
  dualCurrentAverageReset(&average);
  for(unsigned n=1;n<=40;n++) {
    uint32_t frame[3]={n*160U,4095U*160U,0};
    dualCurrentAveragePush(&average,frame);
    assert(average.count==n);
  }
  assert(average.total[0]==820U*160U);
  assert(average.total[1]==4095U*160U*40U);
  uint32_t frame[3]={41U*160U,0,0};
  dualCurrentAveragePush(&average,frame);
  assert(average.count==40 && average.total[0]==860U*160U);
  assert(average.total[1]==4095U*160U*39U);
  dualCurrentAverageReset(&average);
  dualCurrentAveragePush(&average,sum);
  assert(average.count==1 && average.total[0]==sum[0] && average.total[1]==sum[1]);
  puts("current average: 160-sample rank sums, 40-frame window, reset and full-scale passed");
}
