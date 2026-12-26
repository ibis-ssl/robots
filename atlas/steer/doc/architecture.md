# 2ステアFWのアーキテクチャ

現行ビルドは`Core/Dual/`の2軸アプリとV4用`Boot/`。旧`Core/Src/main.c`、単軸制御・周辺初期化はビルド対象外。
[旧1ステア版](archive/single_axis/architecture.md)は参考専用。

## 実行と責務

| 箇所 | 責務 |
|---|---|
| TIM6 / 2 kHz | M0/M1の取得・制御・期限・保護・最終出力 |
| TIM1→TIM8 / 320 kHz | PWM周期内16点のADC1走査トリガー。GPIO出力なし |
| DMA1 channel1 / 2 kHz | 160点の0.5ms平均と40ブロックの表示移動平均。完成halfだけ処理 |
| SysTick / 1 ms | HALの時刻基準 |
| FDCAN ISR | 長さ/IDを検査して要求を保持。停止要求を優先 |
| main | CAN/RTT要求、状態応答、非ブロッキングUART、低速処理、更新調停 |
| Boot | 停止GPIO、イメージ/対象ハード/CRC検証、更新とアプリ移行 |

| ファイル | 責務 |
|---|---|
| `Core/Dual/dual_main.c` | 起動、ISR、CAN受信、更新・送信調停 |
| `dual_atlas.c` | 新CANの一括指令、期限、SPI帰還とキャリブレーション通知 |
| `dual_board.c` / `dual_output.c` | 固定周辺初期化、PWM/DACの最終出力と抑止 |
| `dual_control.c` / `dual_debug_control.c` | 基板モード・共有fault、軸別制御、デバッグ操作と両軸一括反映 |
| `dual_settings.c` | 設定V6検証・旧V3〜V5読込み、軸別情報、A/B保存 |
| `dual_service.c` | 限定RTT読出し・CAN保守RPC |
| `dual_can_io.c` / `dual_diagnostics.c` | 現行HALのCAN境界、200msごと1行のUART・LED診断 |

状態は基板共通と軸別を分ける。M0/M1のキャリブレーション・目標・基準を同じstatic状態の使い回しにしない。
詳細な動作条件は[FW仕様](fw_spec.md)、制御状態の実体は`Core/Dual/dual_control.h`と`dual_debug_state.h`。

## 主なハード割当

| 項目 | M0 | M1 |
|---|---|---|
| モーターPWM | TIM1 / PA8,PA9 | TIM15 / PA2,PA3 |
| ABエンコーダー | TIM4 / PB6,PB7 | TIM3 / PB4,PB5 |
| MA732 | SPI2、CS PB1 | SPI2、CS PB12 |

CANはPA11/PA12、UARTはUSART3/PB10/PB11、SPI2はPB13/PB14/PB15。
配線の根拠は[回路仕様](hardware_dual_dc_motor_driver_v4.md)、初期化の実体は`Core/Dual/dual_board.c`。

## 保存領域

| 領域 | 先頭 | 容量 |
|---|---|---:|
| ブート | 0x08000000 | 16 KiB |
| アプリ | 0x08004000 | 96 KiB |
| メタデータ | 0x0801C000 | 4 KiB |
| 設定A/B | 0x0801D000 / 0x0801E000 | 各4 KiB |
| 旧保存領域 | 0x0801F000 | 4 KiB、通常更新で保持 |

設定V6 payloadは1192 byte。V4の1160 byte（V3データ1152 byte、board_idと予約word）にM0/M1各16 byteのステア制御設定を追加する。V3/V4は既定値、V5は固定小数点ゲインからfloatへ移行する。CRCが有効なら範囲内の保存値を維持し、範囲外の項目だけに既定値を補う。
A/B各4 KiBページの先頭は旧ブート互換のV3レコード1184 byte、+0x800はV6レコード1224 byte。世代と先頭1152 byteが一致する追加レコードを採用する。旧V4/V5追加レコードも読める。保存は非active側を消去し、V3本体→V6全体→照合→V3 commitの順。最後のcommit前は新ページを採用しない。
旧V3読込みでは軸情報と更新offsetを維持し、board_idを0xFFFFFFFF（未設定）にする。V1/V2の旧1ステア形式からは更新offsetだけを保ち、2軸設定へ自動転用しない。保存ページの位置と更新イメージ識別子は変えない。

PC側は[Tool](../Tool/README.md)にGUI・通信・診断を分離し、[Script](../Script/README.md)に安定したBuild/Flash入口を置く。
