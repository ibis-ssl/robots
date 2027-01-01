/* Atlasが再利用する端探索/AB位置制御と診断読出し。外部の操作許可はservice入口で制限する。 */
#ifndef DUAL_DEBUG_CONTROL_H
#define DUAL_DEBUG_CONTROL_H
#include "dual_control.h"
#if DUAL_SEEK_WIDTH_DEG
float dualSeekTick(dual_debug_axis_t *g,const dual_input_t *input,uint32_t now,uint32_t us);
#endif
uint8_t dualDebugCommand(dual_control_t *c,const dual_settings_t *s,const dual_input_t in[2],uint8_t source,uint8_t token,unsigned op,unsigned axis,uint32_t value,uint32_t now,uint32_t *reply);
void dualDebugTick(dual_control_t *c,const dual_settings_t *s,const dual_input_t in[2],uint32_t now);
void dualDebugLimit(dual_control_t *c,unsigned i,uint32_t now);
void dualDebugAbort(dual_control_t *c);
static inline bool dualDebugAllowed(const dual_control_t *c,unsigned i,uint32_t now) {
  return c->gui.source && now-c->gui.lease_at<100U && !c->error &&
    (c->gui.axis[i].mode==DBG_DUTY || c->gui.axis[i].mode==DBG_INITIALISE || c->gui.axis[i].mode==DBG_ANGLE);
}
static inline bool dualDebugBrake(const dual_control_t *c,unsigned i,uint32_t now) {
  return dualDebugAllowed(c,i,now) && c->axis[i].trial.state==TRIAL_RUNNING &&
    (c->gui.axis[i].mode==DBG_ANGLE || (c->gui.axis[i].mode==DBG_INITIALISE && c->gui.axis[i].motion.state==3));
}
#endif
