/* HAL非依存の固定長CAN指令検証。 */
#ifndef CAN_PROTOCOL_H
#define CAN_PROTOCOL_H
#include <stdbool.h>
#include <stdint.h>
#include "steering_config.h"
#define CAN_ANGLE_LIMIT_RAD STEERING_ANGLE_LIMIT_RAD
bool canDecodeDuty(const uint8_t * data, uint8_t length, float * value);
bool canDecodeCurrentLimit(const uint8_t * data, uint8_t length, float * value);
bool canDecodeReset(const uint8_t * data, uint8_t length);
bool canDecodeHoming(const uint8_t * data, uint8_t length);
bool canDecodeAngle(const uint8_t * data, uint8_t length, float * value);
#endif
