/* RTT保守テスト用磁気センサー宣言。 */
#include <stdbool.h>
#include <stdint.h>
typedef struct
{
  uint16_t raw, corrected_raw;
  uint32_t successful_update_count, transfer_error_count;
} ma732_t;
extern ma732_t ma732;
bool ma732Update(void);
