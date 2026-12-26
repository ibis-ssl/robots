/**
 * @file ma732_correction.h
 * @brief Provides fixed-point LUT correction for the geared-output MA732 angle.
 */
#ifndef MA732_CORRECTION_H
#define MA732_CORRECTION_H

#include <stdint.h>
#include <stdbool.h>

void ma732CorrectionInit(void);
uint16_t ma732CorrectRaw(uint16_t raw);
bool ma732CorrectionFlashValid(void);
uint32_t ma732CorrectionFlashCrc(void);

#endif /* MA732_CORRECTION_H */
