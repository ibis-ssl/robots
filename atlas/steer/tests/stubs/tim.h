/* ホストテスト用API差し替え。 */
#include "sim_hal.h"

static inline void motorSpeedLimitTick(uint32_t now) { (void)now; }
