/* Bounded main-loop UART diagnostics and visible no-motor bring-up outputs. */
#ifndef DUAL_DIAGNOSTICS_H
#define DUAL_DIAGNOSTICS_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "dual_build_config.h"
#include "dual_atlas.h"
/* First-fault capture only: fixed copies/register reads, no UART/formatting in ISR. */
void dualDiagnosticFault(const dual_control_t *c,uint16_t error,uint8_t axis,uint32_t now);
void dualDiagnosticInit(const char *id_result);
void dualDiagnosticCanLost(void);
void dualDiagnosticProcess(uint32_t now, const dual_atlas_t *atlas);
#endif
