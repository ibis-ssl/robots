/* RAMのみの受動計測。出力・許可・校正状態を更新するAPIを持たない。 */
#ifndef DUAL_OBSERVER_H
#define DUAL_OBSERVER_H
#include "dual_control.h"
#define OBS_WORD_BASE 0x4f420000U
#define OBS_RECORDS 1000U
#define OBS_HEAD 12U
#define OBS_WORDS 5U
#define OBS_FAULT_BASE (OBS_HEAD+OBS_RECORDS*OBS_WORDS)
#define OBS_FAULT_WORDS 16U
void dualObserverBeforeAcquire(const dual_input_t in[2]);
void dualObserverFault(const dual_control_t *c,const dual_input_t in[2],uint16_t error,uint8_t axis,uint32_t now);
void dualObserverTick(const dual_control_t *c, const dual_input_t in[2],
                      const int16_t applied[2], float battery, uint32_t us);
bool dualObserverRead(unsigned axis, uint32_t index, uint32_t *word);
#endif
