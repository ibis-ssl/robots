/**
 * @file motor_control.h
 * @brief 1kHz motor angle PID control interface.
 */
#ifndef MOTOR_CONTROL_H
#define MOTOR_CONTROL_H

#include <stdbool.h>
#include <stdint.h>

void motorControlInit(void);
float motorControlAngleFromCount(int32_t count);
void motorControlSetReference(int32_t count, float angle_rad);
void motorControlStart(void);
void motorControlStop(void);
void motorControlUpdate1kHz(void);
bool motorControlSetTarget(float target_angle_rad);
float motorControlToggleTarget(void);
int32_t motorControlGetEncoderCount(void);
float motorControlGetOutputAngleRad(void);
float motorControlGetTargetAngleRad(void);
float motorControlGetDuty(void);
void motorControlGetGains(float * kp, float * ki, float * kd);

#endif /* MOTOR_CONTROL_H */
