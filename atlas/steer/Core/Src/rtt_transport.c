/**
 * @file rtt_transport.c
 * @brief Implements a SEGGER RTT-compatible RAM control block for OpenOCD/ST-Link.
 */
#include "rtt_transport.h"
#include "main.h"

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define RTT_UP_BUFFER_SIZE (32768U)
#define RTT_DOWN_BUFFER_SIZE (256U)
#define RTT_SAMPLE_BUFFER_SIZE (16384U)
#define RTT_BUFFER_MODE_NO_BLOCK_SKIP (0U)

typedef struct
{
  const char * name;
  uint8_t * buffer;
  uint32_t size;
  volatile uint32_t write_offset;
  volatile uint32_t read_offset;
  uint32_t flags;
} rtt_buffer_descriptor_t;

typedef struct
{
  char identifier[16];
  int32_t maximum_up_buffers;
  int32_t maximum_down_buffers;
  rtt_buffer_descriptor_t up[3];
  rtt_buffer_descriptor_t down[2];
} rtt_control_block_t;

static uint8_t rtt_up_buffer[RTT_UP_BUFFER_SIZE];
static uint8_t rtt_down_buffer[RTT_DOWN_BUFFER_SIZE];
static uint8_t rtt_stop_buffer[16];
static uint8_t rtt_sample_buffer[RTT_SAMPLE_BUFFER_SIZE];
static const char rtt_up_name[] = "Calibration";
static const char rtt_down_name[] = "Commands";
static volatile rtt_control_block_t rtt_control_block;
static uint32_t rtt_dropped_packet_count;

static void rttMemoryBarrier(void)
{
  __DMB();
}

void rttTransportInit(void)
{
  memset((void *)&rtt_control_block, 0, sizeof(rtt_control_block));
  memcpy((void *)rtt_control_block.identifier, "SEGGER RTT", sizeof("SEGGER RTT"));
  rtt_control_block.maximum_up_buffers = 3;
  rtt_control_block.maximum_down_buffers = 2;
  rtt_control_block.up[0].name = rtt_up_name;
  rtt_control_block.up[0].buffer = rtt_up_buffer;
  rtt_control_block.up[0].size = RTT_UP_BUFFER_SIZE;
  rtt_control_block.up[0].flags = RTT_BUFFER_MODE_NO_BLOCK_SKIP;
  rtt_control_block.up[2].name = "Maintenance samples";
  rtt_control_block.up[2].buffer = rtt_sample_buffer;
  rtt_control_block.up[2].size = RTT_SAMPLE_BUFFER_SIZE;
  rtt_control_block.up[2].flags = RTT_BUFFER_MODE_NO_BLOCK_SKIP;
  rtt_control_block.down[0].name = rtt_down_name;
  rtt_control_block.down[0].buffer = rtt_down_buffer;
  rtt_control_block.down[0].size = RTT_DOWN_BUFFER_SIZE;
  rtt_control_block.down[0].flags = RTT_BUFFER_MODE_NO_BLOCK_SKIP;
  rtt_control_block.down[1].name = "Emergency stop";
  rtt_control_block.down[1].buffer = rtt_stop_buffer;
  rtt_control_block.down[1].size = sizeof(rtt_stop_buffer);
  rtt_dropped_packet_count = 0U;
  rttMemoryBarrier();
}

bool rttTransportReadByte(uint8_t * value)
{
  volatile rtt_buffer_descriptor_t * descriptor = &rtt_control_block.down[0];
  uint32_t read_offset;

  if (value == NULL) {
    return false;
  }
  uint32_t irq=__get_PRIMASK(); __disable_irq();
  read_offset = descriptor->read_offset;
  if (read_offset == descriptor->write_offset) {
    __set_PRIMASK(irq);
    return false;
  }
  *value = descriptor->buffer[read_offset];
  read_offset++;
  if (read_offset >= descriptor->size) {
    read_offset = 0U;
  }
  rttMemoryBarrier();
  descriptor->read_offset = read_offset;
  __set_PRIMASK(irq);
  return true;
}

static bool writeBuffer(volatile rtt_buffer_descriptor_t * descriptor,
                        const uint8_t * source, uint32_t length)
{
  uint32_t write_offset;
  uint32_t read_offset;
  uint32_t available;
  uint32_t first_length;

  if (source == NULL || length >= descriptor->size) {
    return false;
  }
  write_offset = descriptor->write_offset;
  read_offset = descriptor->read_offset;
  if (read_offset <= write_offset) {
    available = descriptor->size - (write_offset - read_offset) - 1U;
  } else {
    available = read_offset - write_offset - 1U;
  }
  if (length > available) {
    rtt_dropped_packet_count++;
    return false;
  }

  first_length = descriptor->size - write_offset;
  if (first_length > length) {
    first_length = length;
  }
  memcpy(&descriptor->buffer[write_offset], source, first_length);
  if (first_length < length) {
    memcpy(&descriptor->buffer[0], &source[first_length], length - first_length);
  }
  write_offset += length;
  if (write_offset >= descriptor->size) {
    write_offset -= descriptor->size;
  }
  rttMemoryBarrier();
  descriptor->write_offset = write_offset;
  return true;
}

bool rttTransportWrite(const uint8_t * source, uint32_t length)
{
  return writeBuffer(&rtt_control_block.up[0], source, length);
}

bool rttTransportWriteMaintenanceSample(const uint8_t sample[32])
{
  return writeBuffer(&rtt_control_block.up[2], sample, 32U);
}

uint32_t rttTransportGetDroppedPacketCount(void)
{
  return rtt_dropped_packet_count;
}

bool rttTransportWriteCalibrationPacket(const rtt_calibration_packet_t * packet)
{
  return rttTransportWrite((const uint8_t *)packet, sizeof(*packet));
}

/* Dedicated channel is polled by the 1 kHz interrupt before any command. */
bool rttTransportTakeEmergencyStop(void)
{
  volatile rtt_buffer_descriptor_t *d=&rtt_control_block.down[1];
  if(d->read_offset==d->write_offset) return false;
  d->read_offset=d->write_offset;
  rtt_control_block.down[0].read_offset=rtt_control_block.down[0].write_offset;
  rttMemoryBarrier();
  return true;
}
