> **履歴記録**：本文中の「現在」・数値・未対応事項は記録当時のもの。現行の条件は [FW仕様](../../fw_spec.md)、次回の課題は [実装・検証計画](../../implementation_plan.md) を参照。

> **適用範囲** 補助診断ツールと試験経緯の記録。現在の標準GUI・約10 Hz・両軸同時操作は[操作手順](../../guides/debug_gui_cli.md)、条件は[現行FW仕様](../../fw_spec.md)を参照。

# V4 デバッグツールからのDuty駆動

> 段階1の試験制限を追加。現行は各軸0.5 A以下・最大3秒、終了後30秒冷却、起動後も30秒待機。開始の明示許可が必要。以下の2 A・60秒は変更前の記録。[現行仕様・段階別確認](dual_v4_staged_validation.md)を参照。

> UART表示の現行仕様: 200 msごとにM0/M1をまとめて1行。ゼロ埋めなし。`battery_mV`、各軸の`ab`（ABカウント）、`spi_raw`（SPI raw）、`spi_mrad`（補正磁気角）、`current_mA`（測定電流）、`limit_mA`（現在の電流上限設定）を出力する。無効な電流・磁気角・電圧は`NA`。電流は停止中・低Duty・出力変更直後も連続取得し、ADC未取得・異常・更新停止の場合だけ`current_mA=NA`となる。値はIPROPIの公称換算であり、低Duty等の巻線電流精度は未検証。`can_rx`は前回出力からの受信数、`can_lost`はFIFO喪失通知の累計。起動・SW・LEDイベントの個別UART行は出力しない。後段の固定桁・複数行に関する記述は変更前の記録。

UART変更版Release（37,584 byte、CRC32 `5D5D00C1`）を書込・リセット・アプリ/メタデータ読戻し・設定保持確認済み。RAMの送信リングから連続19行を取り出し、200 ms間隔・各回1行・ゼロ埋めなし・全表示項目・エラー/drop=0を確認した。外部UART受信と非ゼロDutyでの電流測定は未実施。証跡は同じバックアップ先の`update_uart_oneline/`、`verification_uart_oneline.json`、`uart_oneline.txt`。

2026-11-12。モーター・ステアリング・AB/磁気エンコーダー接続後の初期駆動用。

## 操作

駆動対応Releaseをビルドする。CMakeの既定は引き続き出力抑止ONのため、明示的にOFFを指定する。

```powershell
cmake --preset Release -DDUAL_NO_MOTOR_TEST=OFF
cmake --build --preset Release
powershell -NoProfile -ExecutionPolicy Bypass -File Script/flash.ps1 -Configuration Release -Serial 002D00373033510635393935 -ConnectionMode NORMAL
```

GUIの「接続」でOpenOCDを自動起動する。OpenOCD実行ファイルとST-Link serialはGUIから指定できる。接続時にリセット・haltは行わない。RTTは5 msポーリング。

```powershell
python Tool/diagnostics/dual_v4_gui.py
```

1. 「接続」を押す。OpenOCDを起動して診断接続する。接続しただけでは駆動しない。
2. 物理軸M0/M1を選択する。車体上の左右との対応は実配線による。
3. Duty、電流上限[A]、駆動時間[s]を入力する。Dutyは比率で、`0.1`が10%、負値が逆方向。設定分解能はDuty 0.001、電流0.001 A。
4. 「指定Dutyで開始」を押す。選択した軸だけを指定時間駆動し、自動停止する。
5. 途中で止める場合は「両軸停止」またはEsc。手動停止後は再接続してから再試験する。

Dutyの範囲は-0.8～+0.8、電流上限は0.001～2 A、時間は0.1～60秒。画面の初期値はDuty=0、電流=0（開始拒否）、時間=1秒。電流上限はモーター・機構に合わせて指定する。

## GUIを開いたままFW更新

GUIは開いたまま、別ターミナルで通常の書き込みを実行できる。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File Script/build_and_flash.ps1 -Configuration Release -Serial 002D00373033510635393935
```

書き込み側が優先権を取得すると、GUIは両軸停止、キャリブレーション取得中断、候補/待機指令破棄、OpenOCD終了、ST-Link解放の順で退避する。書き込みの排他はビルド完了後から最終リセットまで保持する。完了後はOpenOCDを自動起動して診断接続を復帰する。Duty駆動・キャリブレーション・保守モードは再開しない。失敗時も排他を解放し、GUIは接続可能になるまで再試行する。`-NoReset`等でFWが実行されていない場合はRTT応答も復帰しない。

`flash.ps1`、`build_and_flash.ps1`、`flash_firmware.py`の通常書き込み経路が対応する。`build_and_flash.ps1`も`-Serial`、`-ProgrammerPath`、`-ConnectionMode`、`-Provision`を下位へ渡す。複数GUIのローカルST-Link利用はワークスペース単位で直列化する。

GUI終了時には所有するOpenOCDと子プロセスを終了する。GUIの強制終了時もWindows Job Objectで子プロセスを終了する。排他はOSのファイルロックなのでプロセス終了後に残らない。従来の外部起動から残った`Tool/openocd/openocd_dual_v4.cfg`使用中のOpenOCDも、指定serialとプロセス生成時刻・実行ファイルを照合して終了させる。GUI更新後の初回だけは、古いGUIを終了して新しいGUIを起動する。

M0/M1のSPI対応はM0 CS=PB1、M1 CS=PB12へ変更した。ABエンコーダー、PWM、電流系の軸対応は変更していない。

実機確認（2026-11-12）: GUI接続中に`build_and_flash.ps1 -Configuration Release -Serial ...`を実行し、退避→書込み成功→別PIDのOpenOCDで診断再接続を確認した。GUI終了後に所有OpenOCDが終了し、排他も取得可能になること、疑似的な書込み失敗後にも診断再接続することを確認した。従来の外部起動OpenOCDからの引継ぎも確認済み。Dutyは送信していない。

実機アプリは37,588 byte、CRC32 `81808DD1`。SPI rawは変更前M0/M1=50446/20185、変更後20178/50462となり入替えを確認した。実角度との方向・角度精度は別途確認する。書込み・設定保持記録と試験JSONは`Script/log/flash_backup/20261112_015549_951655/`に保存。

CLIでも同じ経路を使える。以下は構文例（M0、Duty 10%、0.2 A上限、1秒）。実機に適した電流上限を指定する。

```powershell
python Tool/diagnostics/dual_v4.py --axis 0 duty 0.1 --current 0.2 --seconds 1
python Tool/diagnostics/dual_v4.py --axis 1 duty --current 0.2 --seconds 1 -- -0.1
python Tool/diagnostics/dual_v4.py stop
```

## 動作と停止条件

- 開始時にCANを監視専用へ変更し、既存指令を破棄して保守モードに入る。CANの無関係なデバイスから駆動指令を受けない。
- 選択軸のDutyと電流上限だけをRAMで使用する。commissioned、enabled_mask、電流上限のFlash保存は不要。既存の方向設定は使う。
- PCは約30 ms間隔で指令を更新する。FW側で最後のDuty指令から100 ms経過すると両軸停止し、保守許可を閉じる。ハートビートだけでは駆動を維持できない。途絶後の更新指令だけで自動復帰しない。
- 磁気センサーの無効・20 ms以上の更新途絶、制御周期異常、既存faultでは停止する。角度制御・原点復帰・自動キャリブレーションは開始しない。
- 駆動中は軸切替、キャリブレーション開始、設定アップロード・保存を拒否する。GUIで別操作すると試験を停止する。
- 停止専用RTTチャンネルは通常要求とは別接続。終了・切断時にも停止を試み、通信不能時にはFWの100 ms期限で停止する。
- `DUAL_NO_MOTOR_TEST=ON`のFWではこの指令を拒否し、最終PWM/DAC境界でも出力を禁止する。

UARTは2 Mbps/8N1、200 ms周期で1行、ゼロ埋めなし。CANは周期ごとの受信数のみ。出力例:

```text
ms=1200 battery_mV=24914 M0_ab=-1 M0_spi_raw=60986 M0_spi_mrad=5846 M0_current_mA=NA M0_limit_mA=0 M1_ab=1 M1_spi_raw=43561 M1_spi_mrad=4176 M1_current_mA=NA M1_limit_mA=0 can_rx=0 can_lost=0 uart_drop=0 error=0
```

非ゼロDutyの回転方向、停止距離、負荷時電流は実物を見ながら確認する。

## 実機確認記録（2026-11-12）

- Release、`DUAL_NO_MOTOR_TEST=OFF`、38,288 byte、CRC32 `C9DB4AC3`をST-Linkで書込・照合・リセット済み。Flash全128 KiBの読戻しでブート、アプリ、起動メタデータ、設定領域の保持を確認した。
- RTTのinfoは`no_motor_test=0`、`debug_duty=1`。既存設定は未保存・未commissionedのまま。
- M0/M1のDuty=0・電流上限0.001 Aの受付、約30 ms更新、送信停止後の保守終了、遅延指令の拒否、専用STOPを確認した。非ゼロDutyは送信していない。
- 実際のGUIを非表示で起動し、ワーカー経由の接続、Duty=0の0.3秒試験、時間終了による停止を確認した。
- センサーage 0～1 ms、SPIエラー0、制御エラー0、overrun 0、ISR最大4,011 cycles（約23.9 μs）。磁気値は取得できているが、実機の角度・方向・キャリブレーション精度はこの試験では判定していない。
- RAMのUART送信リングを読み、STATUS 300文字・AXIS 274文字（CRLF除く）、200 ms間隔、停止中PWM/DAC=0、UART drop=0を確認した。外部UART端子での受信測定は未実施。
- 今回の試験中はCAN受信0件。監視モード・全ID受信設定は有効だが、受信数の増加を実機で再確認できていない。
- Debug（出力抑止ON）/Release（OFF）のビルド、出力境界ON/OFF両方のC試験、制御・更新C試験、Python 147件が成功。

証跡は`build/last_v4_flash_backup.txt`が示すディレクトリの`update_debug_duty_final/`、`flash_debug_duty_final.log`、`verification_debug_duty_final.json`、`uart_debug_duty_final.txt`。確認後は両軸停止・CAN監視専用で動作継続。

RTT追加契約は`D4 seq 19 axis current_mA signed_duty_milli`。事前にop=2（保守開始）、op=5（軸選択）が必要で、op=0の`debug_duty=1`が対応能力を示す。op=19自体で保守leaseも更新する。
