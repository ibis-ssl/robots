> **履歴記録**：本文中の「現在」・数値・未対応事項は記録当時のもの。現行の条件は [FW仕様](../../fw_spec.md)、次回の課題は [実装・検証計画](../../implementation_plan.md) を参照。

> **適用範囲** no-motorビルドに限定した確認手順。モーターを使用する2ステアGUIの運転条件は[現行FW仕様](../../fw_spec.md)を参照。

# DualDCMotorDriver_V4 モーターなし実機確認手順

> UART表示は変更済み。現在は200 msに1行、ゼロ埋めなしで、電源電圧とM0/M1のAB・SPI・電流・電流上限を表示する。[現行の表示仕様](dual_v4_duty_debug.md)を参照。以下の固定桁・STATUS/AXIS別行の記述は過去の確認記録として残す。

2026-11-11作成。対象はHSE 8 MHz、MA732接続済み、モーター/A-Bエンコーダー未接続、他のCAN機器が接続された基板。本書は確認手順である。ST-Link書込・照合・リセットとRAM上の起動確認を実施済み。[実機書込記録](verification_20261111_no_motor.md)を参照。UART端子の外部受信・LED目視・モーター動作は別途確認する。

今回のFW/ツールの契約は[2軸実装仕様](dual_v4_implementation.md)。初回は全軸無効・電流設定0・未commissioned、CANは毎起動で監視専用になる。以下の試験では原点探索、LUT往復、duty/角度指令、CAN activeを使用しない。

## 今回の確認用FW：LED実出力とUART診断

現在のCMake既定値は **`DUAL_NO_MOTOR_TEST=ON`**。モーター用4本PWMと両DACは、保存済み設定・通常/キャリブレーションモードに関係なく最終出力箇所で0に固定する。全CAN標準/拡張/リモートフレームを監視専用で受信し、duty/角度/電流/原点探索/MCUリセット/更新要求は実行せずUARTへ表示する。CAN送信・ACK・エラーフレーム送信は行わず、RTTのCAN active指定も拒否する。

### UARTの接続

- **PB10 / P1.5 = USART3 TX** → 3.3 V USB-UARTのRX。
- P1.1 GND → USB-UARTのGND。受信ログだけならPB11/P1.6のMCU RXは未接続でよい。
- **2,000,000 bps、8 data / no parity / 1 stop、フロー制御なし**。
- ST-LinkのSWD接続だけではUART線も接続されるとは限らない。UARTモニターを開いた後、ST-Linkでリセットすると起動ログも取得できる。

```powershell
cmake --preset Release -DDUAL_NO_MOTOR_TEST=ON
cmake --build --preset Release
# 初回書込は下記「2」の-Provision付き手順。以後の通常更新は-Provisionなし。
powershell -NoProfile -ExecutionPolicy Bypass -File Script/monitor_uart.ps1 -Port COM番号 -BaudRate 2000000
```

### LEDの実出力と入力の確認

起動時に赤→緑→青→単色LED→消灯を各約0.5秒。その後は無操作時に緑点滅、SW0/1/2押下で赤/緑/青を実点灯し、CAN受信後約100 msは単色LEDも点灯する。スイッチ変化は`SW`行、起動LEDシーケンスとI2C失敗は`LED`行でUARTへ表示する。その後のLED状態は定期`STATUS`の`led_mask`で確認する。低輝度点灯で試験する。

RTTの手動`led`コマンドに成功すると、リセットまで自動LED表示を停止し、手動値を維持する。下記の色別確認と自動表示は競合しない。

### UARTで確認する内容

起動時の`NO_MOTOR_TEST=1`と、200 ms周期の`STATUS`/M0・M1の`AXIS`を確認する。電源mV、磁気raw/mrad、SPI更新age・エラー、AB count、電流/温度raw、要求duty、電流設定、物理PWM/DAC=0を表示する。

CANはフレームごとに表示せず、200 msごとの`STATUS`に受信カウントだけを出す。

```text
STATUS ... interval_ms=0000000200 ... can_rx_interval=0000000813 can_rx_total=0000011361 can_hw_lost=0000000000 ...
```

数値はゼロ埋め固定幅。uint32の時刻・カウンターは10桁、符号付き値は符号＋10桁、磁気rawは5桁、ADC rawは4桁、16進float bit列は8桁とする。STATUSは300文字、AXISは274文字（いずれもCRLFを除く）で列位置を維持する。

- `can_rx_interval`: 前回の定期出力から今回までにFWが取り出した受信数。
- `can_rx_total`: 起動後の累計受信数（uint32周回）。
- `can_hw_lost`: CANハードFIFOあふれ通知数。
- `uart_log_drop`: UARTバッファー不足による省略行数。

ID、payload、復号したモーター指令の個別ログは出さない。CANは全IDを監視専用で受信し、通常指令・リセット・更新を実行しない。受信速度は1 Mbps前提で、新たなACKノードにはならない。

非有限の電圧/磁気角は整数表示上0となるため、`battery_bits`/`magnetic_bits`（IEEE754）やRTTのNaN・鮮度も併せて確認する。MA732の転送成功だけで実センサー接続を証明したとは扱わず、以下の軸対応・手回し確認も行う。

後日のモーター試験には、明示的に`cmake --preset Release -DDUAL_NO_MOTOR_TEST=OFF`で再構成・ビルドしたFWが必要。保存設定だけでは今回の出力禁止は解除できない。ST-Link書込・RAM上の確認結果は上記の実機記録へ残している。

## 1. 接続とビルド

モーター/A-Bを外したまま、J8=M0とJ9=M1のMA732、基板電源、SWDを接続する。ST-Linkにターゲット基準電圧を供給する配線は実機に合わせる。P1はGND/SWCLK/SWDIO/UARTのみで、NRSTと3.3 V/VTrefは出ていない。ST-Linkからリセットできても、それだけでNRST物理配線があるとは扱わない。

CAN配線は既存のままでよいが、基板の120 Ω常設終端がバスの終端数へ加わる点を確認する。本手順中のアプリはbus monitoringのためデータ送信・ACK・エラーフレーム送信を行わず、受信した通常指令も実行しない。モードをactiveへ変更しない。

プロジェクトルートのPowerShellで実行する。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File Script/build.ps1 -Configuration Release
powershell -NoProfile -ExecutionPolicy Bypass -File Script/test_dual.ps1
python Script/fw_image.py build/Release/G474_SWCLDvier.bin --elf build/Release/G474_SWCLDvier.elf
powershell -NoProfile -ExecutionPolicy Bypass -File Script/flash.ps1 -List
```

判定: ビルド・テスト・イメージ検査に成功する。ST-Link一覧のserialを対象基板のものと照合する。FWの識別子が違う場合は書込ツールが拒否する。初回導入前に、起動中の旧FWをV4の安全な停止処理と同一視しない。

## 2. 初回導入とST-Linkリセット

今回の実機は128 KiB・初期DBANK=1で、0x08010000以降にバンク間の空白があった。両バンクが全FFであることとバックアップを確認してDBANK=0へ変更し、連続128 KiBの本FW配置へ合わせた。またPB8はI2Cプルアップされるため、nSWBOOT0=0 / nBOOT0=1でFlash起動へ設定した。今回の実機は変更済み。別の基板では、既存データとオプションバイトを確認せず同じ変更を機械的に適用しない。


OpenOCD、他のデバッガー、RTT GUIを終了してST-Linkを解放する。以下の`対象SERIAL`を実機の値へ置換する。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File Script/flash.ps1 -Configuration Release -Serial 対象SERIAL -ConnectionMode NORMAL -Provision
```

`-Provision`は初回だけ。V4専用ブート＋アプリを導入する。書込前に既存ブート16 KiBと設定/旧キャリブレーション12 KiBを`Script/log/flash_backup/<日時>/`へ保存し、設定を前後比較、最後に起動メタデータを確定する。全チップ消去はしない。失敗した場合はバックアップを残し、起動許可を手作業で偽装しない。

通常の同じV4ブートでのアプリ更新は`-Provision`を外して実行する。旧1軸ELF、旧キャリブレーションFlashツール、F5の直接ELFロードは初回導入手順の代わりにしない。

書込スクリプトは最後にST-Linkからリセットする。明示的にリセットし直す場合は、他のST-Link使用プロセスを閉じ、次を使用できる。

```powershell
& 'C:/ST/STM32CubeCLT_1.21.0/STM32CubeProgrammer/bin/STM32_Programmer_CLI.exe' -c port=SWD mode=NORMAL sn=対象SERIAL -rst
```

NORMALで接続できない場合のみ、配線・電源・serialを再確認し、`-ConnectionMode HOTPLUG`など接続方法を選ぶ。NRST未配線のままunder-reset接続が必ず成立すると扱わない。

判定: 書込・照合・設定保持・メタデータ照合がすべて成功する。ブート16 KiB、アプリ96 KiBの範囲内である。必要ならテスター/オシロでPA2/PA3/PA8/PA9が停止中Low、PB1/PB12が待機中High、PA4/PA5が0 Vであることを確認する。ST-Linkのレジスター表示だけで実ピン電圧を確認した扱いにはしない。

## 3. RTTへ接続

ST-Link対応OpenOCDを別のPowerShellで前景起動する。実行ファイルの場所はインストール先へ置換する。複数ST-Linkがある場合はserialを必ず指定する。

```powershell
& 'C:/使用するOpenOCD/bin/openocd.exe' -c 'adapter serial 対象SERIAL' -f Tool/openocd/openocd_dual_v4.cfg
```

この設定は`init`後にRAM内RTTを探索するだけで、Flash書込・reset/haltは行わない。RTT検出に失敗した場合はアプリが動作中か、V4アプリのメタデータが有効かを先に確認する。OpenOCDのバージョンによりST-Link transportが異なる場合は付属のinterface設定に合わせる。

別のPowerShellから情報を読む。

```powershell
python Tool/diagnostics/dual_v4.py info
python Tool/diagnostics/dual_v4.py monitor --seconds 10 --output build/v4_monitor.jsonl
```

判定:

- `hw=0x34444344`（JSONでは10進）、`v=3`、`axes=2`、`settings_size=1152`、`hclk=168000000`、`control_hz=2000`。
- 初期設定では基板mode=0、軸mode=0、duty=0、count=0、reference=0、CAN active=false、error=0。
- `stored=false`と`migration=true`は旧1軸設定を検出した場合の想定値。旧キャリブレーションを有効扱いしない。旧offset=16なら`offset=16`を保持する。
- RTTツールのfloat診断値はPC側で復号済み。低duty/コースト中のcurrentや温度NaNは仕様であり、接続不良の証拠ではない。

## 4. 自動読出し検証と周期性能

```powershell
python Tool/diagnostics/verify_dual_v4.py --seconds 10
```

`Script/log/dual_v4/<日時>/`にinfo、samples.jsonl、result.jsonを保存する。書込・リセット・CAN送信・駆動コマンドは出さない。

判定: `passed=true`。実測周期約2 kHz（±2%）、ISR最大125 µs以内、超過回数0、count/duty=0、磁気値取得age 2 ms未満、SPIエラー増加なし、有効な電源ADC。125 µs超過があればモーター試験へ進まず、使用ビルド、最大時間、RTT負荷、CAN負荷を記録する。DebuggerでCPUを停止した状態では周期試験をしない。

`SPIエラーなし/ageが新しい`はSPIトランザクションが終了したことを表す。MA732の角度フレームには接続証明用CRCがないので、MISOが固定High/Lowでも転送自体は終了する。次の手回し確認を別途必須とする。

## 5. MA732の軸対応

```powershell
python Tool/diagnostics/dual_v4_gui.py
```

「接続」を押して2軸のraw/magneticを観測する。M0側の磁石/軸だけをゆっくり動かし、M0 rawが変化しM1は連動しないことを確認する。次にM1で同じ確認を行う。MA732自体の端子に直接触れず、取り付けた磁石/機構で操作する。

判定: 動かした側のrawだけが連続的に変わり、1回転で0～65535の折返しを示す。停止側は静止ノイズ範囲。countは両方0、dutyは両方0のまま。磁石が回せない場合は接続/角度変化の確認を未実施として記録する。一定値0や65535だけで合格にしない。現段階のmagnetic値は未キャリブレーションである。

オシロ/ロジアナを使用できる場合は、NCS PB12/PB1が同時Lowにならないこと、SCK PB13=5.25 MHz / mode3、各軸2 kHz取得、CS High間隔1 µs以上を確認する。プローブを追加できない場合は波形確認を保留とする。

## 6. スイッチ、LED、電源・温度raw

SW_0/SW_1/SW_2を個別に押す。GUIの`switches`が1/2/4に対応し、離すと0へ戻る。SW_3はMCU未接続なので期待しない。スイッチから駆動は開始しない。

GUIを閉じて、LEDを低輝度で1色ずつ試す。

```powershell
python Tool/diagnostics/dual_v4.py led 1
python Tool/diagnostics/dual_v4.py led 2
python Tool/diagnostics/dual_v4.py led 4
python Tool/diagnostics/dual_v4.py led 8
python Tool/diagnostics/dual_v4.py led 0
```

判定: 赤/緑/青/単色LEDの順に対応し、最後に消灯。snapshotの`led=3`は初期化成功、0はアドレス応答なし、128はI2C処理失敗。3.3 V給電でLEDのVf余裕が不足する場合、色ごとの明るさが同じになるとは限らない。

電源ADCはテスターの入力電圧と比較する。暫定目安は±5%以内、外れた場合はVREF+/分圧/ADC入力を調べる。温度未接続ならtemp_rawは上端側になる。NTC型番未確定のため温度換算/過熱停止は試験しない。モーターなしのcurrent_rawをゼロ近傍として記録するが、これを負荷時の電流精度やDAC制限値の確認には使わない。

## 7. 設定の独立性とFlash保持

モーター試験まで軸無効・commissioned=0・電流0を維持する。まず両軸をUID付きでバックアップする。

```powershell
python Tool/diagnostics/dual_v4.py --axis 0 backup build/v4_M0_before.json
python Tool/diagnostics/dual_v4.py --axis 1 backup build/v4_M1_before.json
python Tool/diagnostics/dual_v4.py --axis 0 configure --enabled-mask 0 --commissioned 0 --current 0
python Tool/diagnostics/dual_v4.py --axis 1 configure --current 0
```

各軸のバックアップの`axis[対象軸].zero_trim_rad`だけを小さな試験値、例えばM0=0.01/M1=-0.02 radへ変更した別ファイルを作る。UID/axis_id/版は変更しない。

```powershell
python Tool/diagnostics/dual_v4.py --axis 0 restore build/v4_M0_trial.json
python Tool/diagnostics/dual_v4.py --axis 1 backup build/v4_M1_after_M0.json
python Tool/diagnostics/dual_v4.py --axis 1 restore build/v4_M1_trial.json
```

判定: M0保存がM1の軸設定を変更しない。M1保存もM0を保持する。同じバックアップを別axis_idで復元しようとすると拒否する。GUI/クライアントは他軸や別UIDへの復元を拒否し、FW側でも他軸設定の差分を拒否する。

OpenOCDを終了してST-Linkでリセットし、再接続して両軸を再バックアップする。試験値が保持され、CANが監視専用、軸無効、duty/count=0であることを確認する。終了時に元ファイルから両軸を復元・保存して戻す。

offset保持も確認する場合は、現在値を記録し、`configure --offset 16`または`--offset 0`で保存→ST-Linkリセット→info読出し→元値へ戻す。**この間もCAN activeは使用しない**。offsetは保存直後には起動時値が変わらず、リセットで反映される。

その後、同じアプリを`flash.ps1`の通常更新（`-Provision`なし）で再書込し、設定前後の一致と起動を確認できる。電源断を伴う保存/更新試験は、この基本確認とバックアップを完了してから別試験として行う。

## 8. 保守停止・lease

GUIから「保守開始・選択軸を確定」を実行し、mode=2を確認する。両軸duty/count=0のまま「両軸停止」を押し、保守終了と停止を確認する。モーターなしなのでこれは駆動中の停止性能試験ではない。

leaseだけを試す場合、GUIを閉じ、以下で保守を開始した後にheartbeatを送らず切断する。

```powershell
python -c "import sys; sys.path.insert(0,'Script'); from dual_v4 import Client; c=Client(); c.enter(); c.close()"
python Tool/diagnostics/dual_v4.py monitor --seconds 2
```

判定: 500 ms後にはmode=0（commissioned=0の場合）へ戻る。両軸duty=0。再接続だけで保守・駆動を再開しない。通信バッファーに旧軸なしコマンドを送る試験は不要で、ホスト検証で形式拒否を確認する。

## 9. 今回保留する試験

| 試験 | 保留理由/後日の条件 |
|---|---|
| 正逆PWM・ENC極性、CPR/減速比、rpm制限 | モーター/AB未接続。最初は片軸・低出力・小さい電流上限で方向を確認 |
| 範囲キャリブレーション、LUT往復、原点探索、角度PID | 機構・機械端・角度基準が必要。両軸を独立にキャリブレーションしてから同時運転 |
| 電流計測窓・DAC制限・負荷・発熱 | 実負荷、電流計/オシロが必要。低duty/制限動作中のIPROPIを評価 |
| NTC/過熱・持続過負荷 | NTC型番と許容温度/時間が未確定、保護自体が未実装 |
| CAN能動送受信・FW更新・2軸帯域 | 現バスに関係ない機器がある。隔離バス/ID確認/終端・速度確認後に実施 |
| 停止中と起動中の物理4本IN、ADCトリガー位相 | オシロ等が使える場合に測定。レジスター値だけでは証明しない |

後日、`DUAL_NO_MOTOR_TEST=OFF`で再ビルドしたFWを隔離したCANバスへ接続した場合に、`python Tool/diagnostics/dual_v4.py can active`で当該起動の能動動作を許可できる。変更時は両軸停止・指令/基準破棄。通常CAN確認ツールにはV4の状態形式とaxis×0x20を使い、旧`can_check.py`やシミュレーターの1軸ブリッジをそのまま流用しない。CAN更新は新`can_fw_update.py`がV4ハード識別/TARGETを照合して行う。

記録には基板識別、ST-Link serial、FWのgit状態/バイナリCRC、電源電圧、接続センサー、ログ先、各項目の合否/未実施理由を残す。実機確認後に本書の「手順」を実測結果として書き換えず、日時別ログを追加する。
