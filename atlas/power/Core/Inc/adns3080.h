#ifndef __ADNS_3080_H__
#define __ADNS_3080_H__

#include "spi.h"
#include <stdbool.h>


bool init_ADNS3080(void);
extern volatile uint32_t mouse_overflows, mouse_read_errors;
bool update_ADNS3080(void);
int8_t get_DeltaX_ADNS3080(void);
int8_t get_DeltaY_ADNS3080(void);
uint8_t get_Qualty_ADNS3080(void);
float get_XX_ADNS3080(void);
float get_YY_ADNS3080(void);
uint16_t get_ShutterSpeed_ADNS3080(void);

void clear_XY_ADNS3080(void);
int32_t get_X_ADNS3080(void);
int32_t get_Y_ADNS3080(void);

void frame_print_ADNS3080(void);

#endif /* __ADNS_3080_H__ */
