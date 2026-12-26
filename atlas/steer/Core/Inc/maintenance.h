/* 停止時専用のRTT設定・手動校正処理。mainループから呼び出す。 */
#ifndef MAINTENANCE_H
#define MAINTENANCE_H
void maintenanceInit(void);
void maintenanceTick(void);
void maintenanceProcess(void);
#endif
