/* 自律原点探索の位相・失敗理由と端検出位置を公開する。 */
#ifndef STARTUP_SEQUENCE_H
#define STARTUP_SEQUENCE_H
#include <stdbool.h>
#include <stdint.h>
typedef enum { HOMING_BUSY, HOMING_DONE, HOMING_FAILED } homing_result_t;
void startupSequenceStart(uint32_t now);
void startupSequenceCancel(void);
homing_result_t startupSequenceTick(uint32_t now);
bool startupSequenceReferenceFound(void);
int32_t startupSequenceReferenceCount(void);
uint16_t startupSequenceDetail(void);
#endif
