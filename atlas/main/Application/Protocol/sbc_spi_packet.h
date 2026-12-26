#ifndef SBC_SPI_PACKET_H
#define SBC_SPI_PACKET_H

#include <stdbool.h>
#include <stdint.h>

enum { SBC_SPI_COMMAND_BODY_SIZE = 64, SBC_SPI_COMMAND_SIZE = 72, SBC_SPI_FEEDBACK_SIZE = 128, SBC_SPI_STATUS_SIZE = 8, SBC_SPI_DIAG_SIZE = 48, SBC_SPI_RANGE_SIZE = 24, SBC_SPI_MOTION_SIZE = 40 };

typedef struct {
    uint8_t data[SBC_SPI_COMMAND_SIZE];
    uint8_t used;
    uint32_t checksum_errors;
} sbc_spi_rx_t;

typedef struct {
    uint16_t error_id;
    float imu_yaw_deg, error_value, battery_v, capacitor_v, mouse_quality;
    float mouse[4];
    float motor_rps[4], relative_deg, vx, vy;
    uint8_t current[4];
    int16_t steer_mrad[4];
    uint8_t fet_c, coil_c[2], steer_c[4];
    bool ball_present;
} sbc_spi_feedback_t;

/* trueのときdataの先頭64バイトに検証済みボディがある。 */
bool sbc_spi_rx_byte(sbc_spi_rx_t *rx, uint8_t byte);
void sbc_spi_encode_feedback(uint8_t out[SBC_SPI_FEEDBACK_SIZE], const sbc_spi_feedback_t *feedback,
                              uint8_t check_counter, uint8_t tx_sequence);

void sbc_spi_encode_status(uint8_t out[SBC_SPI_STATUS_SIZE], uint8_t cycle, uint8_t state, uint8_t echo);

void sbc_spi_finish_motion(uint8_t *out, uint8_t cycle, uint8_t echo);
void sbc_spi_finish_range(uint8_t *out, uint8_t cycle, uint8_t echo);
void sbc_spi_finish_diag(uint8_t out[SBC_SPI_DIAG_SIZE], uint8_t cycle, uint8_t echo);

#endif
