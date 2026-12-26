> **履歴記録**：本文中の「現在」・数値・未対応事項は記録当時のもの。現行の条件は [FW仕様](../../fw_spec.md)、次回の課題は [実装・検証計画](../../implementation_plan.md) を参照。

# 20 kHz PWM版の書込み確認 2026-11-14

DRV8231Aの電流制限と外部PWMの時間関係を比較するため、ユーザー指示でM0/M1のPWMを80 kHzから20 kHzへ変更し、実機に書き込んだ。
背景は[IC仕様の再確認](drv8231a_current_regulation_review_20261114.md)。今回は駆動試験を行っておらず、実電流が設定値に追従するかは未確認。

## 変更

- `Core/Dual/dual_pwm_config.h`に168 MHz／20 kHz／8400カウントの共通定義を追加。
- TIM1/TIM15はPSC=0、ARR=8399。Duty換算も8400カウントへ変更し、停止時はCCR1/CCR2=8400、ブレーキは0を使用する。
- ADCトリガーの絶対時間は周期開始から1.5 µs（CCR4=252）のまま。PWM同期取得は20 kHzとなり、16サンプル平均の窓は0.8 msになる。
- TIM1→TIM15のリセット同期、TIM6の2 kHz制御、DACの電流上限換算・0.5 Aの設定上限を維持。

## ホスト検証

- C試験8構成とPython 218件に成功。
- 実PWM出力コードに対して、20 kHzの8400カウント全域を走査し、両軸・正逆の10/15/20/80% Dutyとオフ期間の両Highを検証。
- 起動ブレーキ、停止、fault、期限切れ、no-motor出力抑止の既存試験も成功。
- Debug/Releaseビルド成功。Releaseは`DUAL_NO_MOTOR_TEST=OFF`。

## 書込み

- 対象ST-Link: `002D00373033510635393935`。
- Releaseアプリ46,040 byte、RAM 67,856 byte、CRC32 `1C36CB89`。
- `Script/flash.ps1 -Configuration Release -Serial 002D00373033510635393935`で通常更新。
- ブート一致、アプリ書込み検証、設定領域の前後一致、メタデータ読戻し、リセットに成功。
- 設定SHA256は前後とも`56a65e4156fcbbbcdf2d66635d5585cd7987390ed0f4b3874a9e7f7099becbc6`。
- バックアップ: `Script/log/flash_backup/20261114_140148_323391/`。

## 書込み後の無出力確認

SWDで実機のタイマー・DACレジスタを読戻し、RTTで12回の状態取得を行った。駆動指令は送っていない。

| 項目 | 読戻し結果 |
|---|---|
| TIM1/TIM15 | 両方PSC=0、ARR=8399、カウンター有効。168 MHzクロック設定から20 kHz |
| TIM1/TIM15 CCR1/CCR2 | 全て8400、両軸停止出力 |
| TIM1 CCR4 | 252、ADCトリガー1.5 µs |
| TIM1 CR2 / TIM15 SMCR | `0x00700020` / `0x4`、従来のADCトリガー・軸同期を維持 |
| TIM6 PSC/ARR | 167/499、制御2 kHz |
| DAC DOR1/DOR2 | 両方0 |
| RTT状態 | 全12回でfault=0、両軸Duty=0、両軸電流はNAなし |
| ISR | 最大4273 cycles（約25.4 µs）、overrun=0 |

20 kHzの確認はタイマーレジスタとクロック設定によるもので、オシロスコープによるPWM周波数実測ではない。
終了時は両軸停止、診断接続を解放。M1の機構調整待ちによる追加駆動保留は継続する。

ログ: `Tool/log/pwm20khz_20261114/flash.log`、`verify_idle.py`、`idle_verification.json`。
