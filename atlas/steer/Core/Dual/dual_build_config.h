/* Build-time V4 bring-up policy. The no-motor image cannot drive motors or transmit CAN. */
#ifndef DUAL_BUILD_CONFIG_H
#define DUAL_BUILD_CONFIG_H
#ifndef DUAL_NO_MOTOR_TEST
#define DUAL_NO_MOTOR_TEST 0
#endif
#if DUAL_NO_MOTOR_TEST != 0 && DUAL_NO_MOTOR_TEST != 1
#error DUAL_NO_MOTOR_TEST must be 0 or 1
#endif
#endif
