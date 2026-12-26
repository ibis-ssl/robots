/* J15で保守要求を処理し、スロットの検査を進める。 */
#pragma once
#include <stdbool.h>
#include <stdint.h>
bool app_atlas_spi(uint32_t now);
void app_atlas_poll(void);
