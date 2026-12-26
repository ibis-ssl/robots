/* 指令調停、自律初期化、保護、周期CAN通知の公開API。 */
#ifndef CAN_CONTROL_H
#define CAN_CONTROL_H
#include <stdbool.h>
#include <stdint.h>
#define CAN_CONTROL_BASE_ID 0x400U
#define CAN_CURRENT_LIMIT_COMMAND_ID 0x406U
#define CAN_HOMING_COMMAND_ID 0x408U
#define CAN_ANGLE_COMMAND_ID 0x409U
void canControlInit(void);
void canControlTick(void);
void canControlProcess(void);
void canControlPrintDiagnostics(void);
bool canControlPwmAllowed(void);
bool canControlSetMaintenance(bool enabled);
bool canControlIsStopped(void);
bool canControlCalibrationDrive(int32_t duty);
bool canControlCalibrationSetCurrentLimit(float amps);
bool canControlReferenceValid(void);
float canControlGetAngleRad(void);
uint16_t canControlOffset(void);
#endif
