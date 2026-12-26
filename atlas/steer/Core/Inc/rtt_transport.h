/**
 * @file rtt_transport.h
 * @brief Provides non-blocking RTT command and binary calibration transport.
 */
#ifndef RTT_TRANSPORT_H
#define RTT_TRANSPORT_H

#include <stdbool.h>
#include <stdint.h>

#define RTT_CALIBRATION_PACKET_MAGIC (0x43414C52UL)
#define RTT_CALIBRATION_PACKET_VERSION (1U)

typedef enum {
  RTT_CALIBRATION_PACKET_SAMPLE = 1,
  RTT_CALIBRATION_PACKET_START = 2,
  RTT_CALIBRATION_PACKET_REVERSE = 3,
  RTT_CALIBRATION_PACKET_COMPLETE = 4,
  RTT_CALIBRATION_PACKET_STOPPED = 5
} rtt_calibration_packet_type_t;

typedef struct __attribute__((packed))
{
  uint32_t magic;
  uint8_t version;
  uint8_t type;
  int8_t direction;
  uint8_t reserved;
  uint32_t sequence;
  uint32_t time_ms;
  int32_t encoder_count;
  uint16_t ma732_raw;
  uint16_t ma732_corrected_raw;
  int16_t duty_permille;
  uint16_t current_raw;
  uint32_t spi_errors;
  uint16_t positive_sweeps;
  uint16_t negative_sweeps;
} rtt_calibration_packet_t;

_Static_assert(sizeof(rtt_calibration_packet_t) == 36U, "RTT calibration packet layout changed");

void rttTransportInit(void);
/* Fixed SCS1 samples use independent UP channel 2; a full ring drops the frame. */
bool rttTransportWriteMaintenanceSample(const uint8_t sample[32]);
bool rttTransportTakeEmergencyStop(void);
bool rttTransportWrite(const uint8_t * data, uint32_t length);
bool rttTransportReadByte(uint8_t * value);
bool rttTransportWriteCalibrationPacket(const rtt_calibration_packet_t * packet);
uint32_t rttTransportGetDroppedPacketCount(void);

#endif /* RTT_TRANSPORT_H */
