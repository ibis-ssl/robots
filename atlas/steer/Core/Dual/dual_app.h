/* Shared application ownership and RTT service entry points. */
#ifndef DUAL_APP_H
#define DUAL_APP_H
#include "dual_board.h"
extern dual_control_t dual_control;
extern dual_input_t dual_inputs[2];
extern bool dual_can_active;
uint8_t dualAppDebugRpc(uint8_t source,uint8_t token,unsigned op,unsigned axis,uint32_t value,uint32_t *reply);
extern volatile uint32_t dual_rx_count, dual_rx_fault;
void dualServiceProcess(void);
void dualServiceTick(uint32_t now);
bool dualServiceSteeringSaveDue(uint32_t now);
void dualServiceSaveSteering(void);
void dualAppSetCan(bool active);
void dualAppRequestUpdate(void);
void dualAppRequestReset(void);
bool dualAppUpdatePending(void);
void dualAppDiscardCommands(void);
#endif
