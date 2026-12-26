/* Verify the actual RTT sample ring: whole-frame drops, wrap and channel isolation. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../Core/Src/rtt_transport.c"

uint32_t __get_PRIMASK(void) { return 0; }
void __disable_irq(void) {}
void __set_PRIMASK(uint32_t mask) { (void)mask; }
void __DMB(void) {}

int main(void)
{
  rttTransportInit();
  assert(rtt_control_block.maximum_up_buffers==3);
  assert(rtt_control_block.maximum_down_buffers==2);
  volatile rtt_buffer_descriptor_t *d=&rtt_control_block.up[2];
  assert(d->size==16384 && d->flags==0);
  uint8_t frame[32];
  for(unsigned i=0;i<32;i++) frame[i]=(uint8_t)i;
  for(unsigned i=0;i<511;i++) assert(rttTransportWriteMaintenanceSample(frame));
  assert(d->write_offset==16352);
  assert(!rttTransportWriteMaintenanceSample(frame));
  assert(d->write_offset==16352 && rttTransportGetDroppedPacketCount()==1);
  assert(rtt_control_block.up[0].write_offset==0);
  uint8_t control=42;
  assert(rttTransportWrite(&control,1));
  assert(rtt_control_block.up[0].write_offset==1);
  /* The host drains bytes; next fresh sample wraps without replaying the drop. */
  d->read_offset=64;
  memset(frame,0xa5,sizeof(frame));
  assert(rttTransportWriteMaintenanceSample(frame));
  assert(d->write_offset==0);
  assert(memcmp(d->buffer+16352,frame,32)==0);
  assert(rttTransportWriteMaintenanceSample(frame));
  assert(d->write_offset==32 && memcmp(d->buffer,frame,32)==0);
  assert(!rttTransportWriteMaintenanceSample(frame));
  rtt_control_block.down[0].write_offset=4;
  rtt_control_block.down[1].write_offset=1;
  assert(rttTransportTakeEmergencyStop());
  assert(!rttTransportTakeEmergencyStop());
  assert(rtt_control_block.down[0].read_offset==4);
  assert(d->write_offset==32);
  puts("rtt transport: all tests passed");
  return 0;
}
