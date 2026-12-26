> **履歴記録**：本文中の「現在」・数値・未対応事項は記録当時のもの。現行の条件は [FW仕様](../../fw_spec.md)、次回の課題は [実装・検証計画](../../implementation_plan.md) を参照。

# 無回転時のセンサーFault：UART診断追加と実機確認

本書は診断追加版 `79cea4c` の記録。以後の待ち判定修正・検証は [SPI待ち判定修正](dual_v4_spi_wait_fix_20261114.md) を参照する。

2026-11-14。DualDCMotorDriver_V4、STM32G474、CANRush COM12、ST-Link `002D00373033510635393935`。
UARTはUSART3のPB10/PB11、ST-Link VCP COM167、2,000,000 baud、8N1。

## 結果

**モーター無回転・両軸無出力でもセンサーFaultを自然再現した。原因はSPI受信待ちの10 µs期限とADC割込みの競合を強く示す。**
今回のFW変更は診断追加のみ。SPIの待ち判定・復旧処理・保護条件は変更していないため、Faultの再発防止修正は未実施。

- CAN接続後、角度監視なしで40秒待機：Faultなし。ただしSPI転送エラーは発生する。
- 無回転の角度監視：1回目は35.867秒、2回目は41.771秒で自然Fault。どちらもM1のセンサー更新経過20 ms。
- 1回目はM1が39回、最終FWでは38回の連続転送失敗。2回とも制御ISRの周期超過カウンター0。
- 終了後にMCUリセットを行い、error=0、PWM両軸8400/8400、DAC両軸0を確認。
- 実モーターを駆動する指令は送信していない。M1の機構調整待ち条件も維持した。

厳密な試験条件：Python APIは `automatic_test=True` を指定。CAN接続だけの待機に加え、
試験用RAM書込みで両軸の角度基準を現在位置、目標を0とし、角度監視の経路を有効化した。
試験用基準は機械端を探索したキャリブレーション結果ではない。駆動試行を許可せず、電流上限実出力0を維持し、
PA2/PA3/PA8/PA9をGPIO Lowへ固定した。PWM/DACレジスターも継続確認した。
これは静止した角度監視条件の確認であり、実回転・負荷・角度精度の確認ではない。
試験用RAM状態は終了時のMCUリセットで破棄した。

## 判定根拠

最終確認の初回Fault記録（抜粋）：

```text
FAULT_V1 ms=108507 hal_ms=108507 error=1 axis=1 pre_mode=2 source=2 lease_age=20 isr_max=6403 overruns=0
FAULT_AXIS_V1 axis=1 ms=108507 valid=1 mag_at=108487 age=20 spi_errors=346 burst=38 fail_stage=2 fail_sr=00001082 fail_cr1=00000367 fail_cycles=2346 gui_mode=3 trial=1 duty_pm=0 target_mrad=0 limit_mA=0 start_sr=00000002 adc_cycles=2180 first_ms=108488 first_sr=00000403 first_cycles=2410 first_adc_cycles=2180 first_start_sr=00000002
```

`Core/Dual/dual_board.c` の `spiWait()` はトランザクション開始から1680 cycles（168 MHzで10 µs）を期限とする。
一方、この連続失敗の最初の試行では、待ち時間2410 cycles（約14.35 µs）のうち、
ADC DMA割込みの実行時間が2180 cycles（約12.98 µs）を占めた。
ADC割込みは優先度0、TIM6内のSPI取得は優先度1なので、SPI取得中に割り込める。

失敗した待ち段階は2（RXNE受信待ち）。最初の失敗時のSPI SR=`0x403`はRXNE=1、TXE=1、BSY=0。
RXNEを待つループ内で割り込まれた後、期限超過を判定する直前にRXNEを再確認する処理がない。
**ADC割込み中にSPI受信が完了していても、割込み復帰後にタイムアウトとする経路**と実測値が一致する。
続く失敗時はSR=`0x1082`（BSY=1、RXNE=0、TX FIFOにデータあり）も記録された。
タイムアウト時のSPE OFF/ONだけの復旧とFIFO・進行中フレームの関係も、次の修正で確認が必要。

このため、今回の停止をモーター回転に伴うノイズや機械的負荷に限定する根拠はない。
「約30秒」は固定の30秒タイマーによる停止とは一致せず、今回の自然再現も約36秒と約42秒だった。
割込みとSPI待ち判定の競合は未修正なので、再発率・再発までの時間は保証しない。
前回21:39:55のM0 Faultには同じ初回退避情報がないため、同一根本原因の確定までは行わない。

## 追加したログ

通常UART行（200 ms周期）に次を追加した。既存項目は維持する。

- `diag_v=1`、整合したスナップショットの `sample_ms`、TIM2時刻 `us`、DWT `cyc`。
- ボードモード、Fault軸、制御経路、生存通知経過、各軸のGUI動作モード。
- M0/M1のセンサー更新経過、SPI累計エラー、連続失敗数・最大値、ISR最大時間・周期超過数。

初回Faultは `dualControlFault()` がGUI状態と出力を消去する前に固定長RAMへ一度だけ退避する。
割込み側は構造体コピー・レジスター読出しのみ。UART送信・文字列整形・待機は行わない。
メイン処理が次の3行を非同期UARTリングへ出力する。

| 行 | 内容 |
|---|---|
| `FAULT_V1` | 判定時刻/実HAL時刻、TIM2/DWT、コード/軸、消去前の制御状態、lease、ISR、SPI/TIM6レジスター |
| `FAULT_AXIS_V1 axis=0` | 消去前のM0センサー・SPI・動作・電流上限 |
| `FAULT_AXIS_V1 axis=1` | 消去前のM1センサー・SPI・動作・電流上限 |

`fail_stage` は1=TXE待ち、2=RXNE待ち、3=BSY解除待ち。
`first_*` は現在または最後の連続失敗の先頭、`fail_*` は最後の失敗。
`*_cycles` は168 MHz CPU cycles。`adc_cycles` はSPI試行中に完了したADC DMA ISRの実測時間の合計で、
割込みの入口/出口などは含まない。`age`、`*_ms`、`lease_age` はms。
Fault記録はリセットまで上書きしない。UARTを後から接続した場合、既に送った初回Fault行は再送しないため、
再現前から受信保存を開始する。

## 受信保存

受信専用ツールを追加した。

```powershell
uv run python Script/capture_dual_uart.py --port COM167 --seconds 120 --output Tool/log/uart/reproduce.log
```

生UARTを指定ファイルへ、PC受信時刻付きの行を同名 `.jsonl` へ保存する。
`--seconds 0` はCtrl+Cまで受信。ポート省略時はST-Link VCPが1つだけなら自動選択する。
既存ファイルは上書きしない。MCUへの送信・リセット・駆動は行わない。
本機で2秒、10行の保存を確認した。

## ビルド・検証・成果物

- Releaseビルド成功：Flash 48,848 B、RAM 70,432 B。追加前からFlash +1,872 B、RAM +416 B。
- `Script/test_dual.ps1`：C側9構成とPython 252件成功。
- 最終FWを実機へ書込み、UARTの初回Fault3行、通常診断の継続出力、MCUリセット後の初回記録解除を確認。
- 設定保持SHA256：`56a65e4156fcbbbcdf2d66635d5585cd7987390ed0f4b3874a9e7f7099becbc6`。
- 最終書込みバックアップ：`Script/log/flash_backup/20261114_221818_157108/`。
- 1回目：`build/uart-diag-hardware/uart.log`、`results.json`。
- 最終確認：`build/uart-diag-hardware-final/uart.log`、`results.json`、同ディレクトリー内のCAN永続ログ。

今回は無回転での切り分け。実回転時の安全性・長時間負荷、SPI待ち判定修正後の再発防止確認は未実施。
