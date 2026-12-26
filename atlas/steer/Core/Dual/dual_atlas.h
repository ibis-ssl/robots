/* Atlasの2軸CAN契約、期限監視と現行AB制御への接続を定義する。FlashとHALは扱わない。 */
#ifndef DUAL_ATLAS_H
#define DUAL_ATLAS_H
#include "dual_control.h"
enum { ATLAS_CONTROL_MS = 500, ATLAS_COMMAND_MS = 100 };
enum { ATLAS_COAST, ATLAS_ANGLE, ATLAS_DUTY, ATLAS_INITIALIZE };
typedef struct {
  uint8_t request;
  bool command_valid, init_consumed, spi_seen, initial_seen;
  uint32_t command_at;
  float spi_previous, spi_continuous, initial_angle;
} dual_atlas_axis_t;
typedef struct {
  dual_atlas_axis_t axis[2];
  uint32_t control_at;
  bool control_valid, remote_error;
  /* S2/S3は2 kHzで直接監視し、メインループ停止時も解放を検出する。 */
  uint8_t jog_candidate, jog_count;
  bool jog_ready, jog_override;
} dual_atlas_t;
void dualAtlasInit(dual_atlas_t *a);
bool dualAtlasReceive(dual_atlas_t *a, dual_control_t *c, const dual_settings_t *s,
                      const dual_input_t in[2], uint16_t id, const uint8_t *data,
                      unsigned length, uint32_t received, uint32_t now);
void dualAtlasBusOff(dual_atlas_t *a, dual_control_t *c, uint32_t now);
void dualAtlasBeforeTick(dual_atlas_t *a, dual_control_t *c, const dual_settings_t *s,
                         const dual_input_t in[2], uint32_t now, uint8_t switches);
void dualAtlasAfterTick(dual_atlas_t *a, dual_control_t *c, const dual_input_t in[2], uint32_t now);
void dualAtlasFeedback(const dual_atlas_t *a, const dual_control_t *c, const dual_input_t in[2], uint32_t now, uint8_t data[8]);
void dualAtlasTemperature(const dual_input_t in[2], float battery, uint8_t data[6]);
void dualAtlasCalibration(const dual_atlas_t *a, const dual_control_t *c, const dual_settings_t *s, uint8_t data[8]);
uint8_t dualAtlasState(const dual_atlas_t *a, const dual_control_t *c, unsigned axis);
#endif
