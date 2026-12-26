> **参考資料・旧1ステア駆動仕様（現行仕様ではない）**
> 本文中の「現行」「確定」「通常」は作成当時の1ステア構成を指す。配線、設定形式、通信、出力条件、書込手順を現行2ステアへ適用しない。
> 現行の正は[2ステア仕様と文書一覧](../../overview.md)。本文は経緯・比較のために保存する。

# 現行V4の開発入口（2026-11-11）

V4 GUIは現在OpenOCDを自動起動・終了する。GUIを開いたまま`build_and_flash.ps1`/`flash.ps1`を実行でき、書込みがST-Linkを優先使用した後にGUIが診断接続を復帰する。[現行の操作手順](../../records/2026-11/dual_v4_duty_debug.md)を参照。初期の外部OpenOCD起動手順に代わる。

[モーターなし実機確認手順](../../records/2026-11/dual_v4_no_motor_test.md)と[現行仕様](../../records/2026-11/dual_v4_implementation.md)を参照する。既定はDUAL_NO_MOTOR_TEST=ONで、UART（PB10、2 Mbps/8N1）・LED実出力を有効にし、PWM/DACとCAN送信を禁止する。

```powershell
cmake --preset Release -DDUAL_NO_MOTOR_TEST=ON
cmake --build --preset Release
powershell -NoProfile -ExecutionPolicy Bypass -File Script/test_dual.ps1
python Script/fw_image.py build/Release/G474_SWCLDvier.bin --elf build/Release/G474_SWCLDvier.elf
```

初回はflash.ps1の-Provision -ConnectionMode NORMALでV4ブートとアプリを導入し、以後は-Provisionなしで更新する。RTTはopenocd_dual_v4.cfg、GUIはdual_v4_gui.py、UARTモニターはmonitor_uart.ps1。後日のモーター運転は明示的なOFF再ビルドが必要。旧GUI・旧キャリブレーション書込・旧1軸ブリッジはV4へそのまま適用しない。

## 以下は旧1軸の開発記録

# 開発・更新手順

プロジェクトルートのPowerShellで実行する。FWはC11、CMake／Ninja／Arm GCCを使用する。Pythonツールのソースと保存データはUTF-8。

## ビルド

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ./Script/build.ps1 -Configuration Debug
powershell -NoProfile -ExecutionPolicy Bypass -File ./Script/build.ps1 -Configuration Release
```

クリーンビルドは-Rebuildを追加する。通常ビルドでアプリと独立ブートの両方を生成する。

| 成果物 | 用途 |
|---|---|
| build/Release/G474_SWCLDvier.elf／.bin | 0x08004000から配置するアプリ |
| build/Release/Boot/G474_Boot.elf／.bin | 0x08000000から配置する16 KiB以内のブート |
| build/Release/G474_SWCLDvier.map | アプリの配置とサイズ |

Debugは-O0、Releaseは-Os。ブートはどちらも-Osでビルドする。CubeMX再生成時はアプリのVTOR=0x08004000、リンカ領域、可変DLC・CANフィルターが維持されることを確認する。

## ホスト検証

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ./Script/test_can_control.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File ./Script/test_device_settings.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File ./Script/test_fw_update.ps1
python -m unittest discover -s tests -p "test_*.py"
python Script/fw_image.py build/Release/G474_SWCLDvier.bin --elf build/Release/G474_SWCLDvier.elf
```

Cテストの既定コンパイラはC:/Program Files/LLVM/bin/clang.exe。-Compilerで変更可能。実際の制御・探索・PID、設定形式とRTT parser、更新エンジンを周辺スタブで実行する。最後のimage検証はメタデータファイルをbuild以下へ生成し、実機にはアクセスしない。

## ST-Link更新

初回移行は既存のFlash先頭アプリを独立ブートへ置き換える必要がある。次の-Provisionはブート導入を含む。通常更新では付けない。

```powershell
# 初回導入。接続先serialを実機の値へ置き換える。
powershell -NoProfile -ExecutionPolicy Bypass -File ./Script/flash.ps1 -Configuration Release -Serial STLINK_SERIAL -Provision
# 以後の通常更新
powershell -NoProfile -ExecutionPolicy Bypass -File ./Script/flash.ps1 -Configuration Release -Serial STLINK_SERIAL
```

CLIの場所は-ProgrammerPathで指定する。-ListでST-Link一覧、-NoResetで最後の再起動を省略できる。検証省略-NoVerifyは拒否する。書き込み前の接続はリセット・停止を伴う。

ツールはbinのベクタ・容量とELFのロード範囲を検査し、設定／旧キャリブレーション12 KiBと既存ブートをバックアップする。起動許可を無効化→アプリ書き込み・照合→設定の更新前後比較→メタデータ確定→リセットの順序で処理する。バックアップはScript/log/flash_backup/<日時>/へ残す。通常更新は接続先ブートが成果物と一致することを要求する。

アプリELFを旧手順で直接書き込むと起動メタデータが更新されない。旧キャリブレーションの書き込みツールも新個体設定には使用しない。旧キャリブレーション0x0801F800は保持するが、自動移行せず新保守GUIでキャリブレーションする。

## CAN更新

```powershell
python -m pip install -r Script/requirements-fw-update.txt
python Script/can_fw_update.py build/Release/G474_SWCLDvier.bin --interface slcan --channel COM175@1000000 --offset 0x10
```

ブート導入済みのボードが対象。通常GUIなど同じアダプターを使用するツールを閉じる。更新は指定個体のみ、256 byteブロックの応答確認方式。[更新仕様](design/fw_update.md)にID・CRC・再送・復旧を記載する。転送失敗時は原因を修正してBEGINから再実行する。設定領域へ書き込まない。

## 通常CAN確認GUI

```powershell
python -m pip install -r Tool/diagnostics/requirements-can-check.txt
python Tool/diagnostics/can_check.py --port COM175 --node 0
```

node0=offset0、node1=offset16。dutyはドラッグ中だけ送信、角度は開始後に継続送信する。周期は約2 ms。初期化は1回だけ送信し、FWの自律動作を観測する。状態受信監視は300 ms。角度基準有効bitが立てば戻し完了前でも角度指令を出せる。GUIの電流初期設定は0.9 Aで、FWの起動時初期値2.2 Aとは別。

## C610/M2006速度確認

最初は`--arm`を付けず、ID 1のフィードバックを受信するだけの確認を行う。このモードではC610電流指令を送信しない。

```powershell
python Tool/diagnostics/c610_speed_check.py --port COM175 --esc-id 1 --duration 3
```

機構を安全に浮かせ、回転方向と非常停止手段を確認した後だけ`--arm`を付ける。同じ指令グループのID 1～4または5～8は1フレームにまとまるため、ツールは対象以外へ0 Aを送る。同じグループの他モーターを運転していない状態で使用する。次は外部3.3:1減速後の出力軸を+2 rps、電流±0.20 A以内、3秒間で確認する例。目標は既定10 rps/sで0からランプする。

```powershell
python Tool/diagnostics/c610_speed_check.py --port COM175 --esc-id 1 --gear-ratio 3.3 --target-output-rps 2 --current-limit 0.20 --duration 3 --arm
```

ツールはアーム前に200 ms以上の連続受信とモーター軸±40 rpm以内の静止を要求する。制御周期10 ms、受信停止50 ms、モーター12,000 rpm超過、または目標速度を既定5%超過した場合にゼロ電流へ移行する。通常終了・例外・Ctrl+Cでも0x200または0x1FFの対象グループへゼロ指令を10回送る。既定減速比は本機の外部3.3:1、速度上限は出力軸±50 rpsかつモーター軸±12,000 rpm、電流上限はC610仕様に合わせて10 A。

0→50 rpsステップ用の実測調整値を既定値とする。Kp=0.00105 A/rpm、Ki=0.00005 A/(rpm·s)、積分項上限±0.05 A、静止摩擦FF=0.13 A、速度FF=0.0000273 A/rpm、目標ランプ0。FFは50 rps（9,900 motor rpm）で約0.400 Aとなる。負荷・電源・機構を変更した場合の安定性は保証しない。ログは`Script/log/c610_speed/<日時>/`へ保存する。wire形式と安全条件は[C610/M2006 CAN制御](../../reference/c610_can_control.md)を参照する。

2026-09-13に外部3.3:1減速で5～50 rpsのランプ追従と、0→50 rpsステップのPI・FF調整を行った。50 rpsは確認した上限であり、機械・電気的な絶対最高速度を示さない。詳細は[C610/M2006 CAN制御の実測結果](../../reference/c610_can_control.md#2026-09-13速度pi実測)を参照する。

## RTT保守GUI

```powershell
python Tool/diagnostics/maintenance_gui.py
```

ST-Link対応OpenOCD実行ファイルとserialをGUIで指定できる。停止中の個体設定・手動往復キャリブレーション・ゼロ設定・保存・UID付きバックアップに使う。操作条件とwire形式は[保守仕様](maintenance.md)を参照する。FW側の通常周期UART出力は、高速計測を妨げるため停止した。

## 実機確認と記録

今回のホスト検証とビルドでは、実機書き込み・モーター動作・バス通信は行っていない。初回は機構方向、手動キャリブレーションの可否、原点再現性、閾値、2台同時CAN、Flash保存・更新中の電源断を確認する。PWM波形・電流キャリブレーション・負荷と温度の許容条件も実機で検証する。

測定条件・使用FW・ログは実測ログへ残す。文書更新時はUTF-8、ローカルリンク、git diff --checkを確認する。


## 今回の検証記録（2026-09-11）

- Debug／Releaseのアプリ・ブートをビルド成功。
- Flash使用量: アプリDebug 55,188 byte／Release 32,220 byte（領域98,304 byte）、ブート9,376 byte（領域16,384 byte）。
- RAM使用量: アプリ38,648 byte、ブート2,576 byte。
- Cホスト検証4系統: 制御・探索・PID、個体設定、RTT parser、更新エンジンが成功。
- Python unittest 21件成功。CAN形式、キャリブレーション計算、ST-Link更新の範囲と順序、更新応答を検証。
- Debug／ReleaseのELFロード範囲を検査し、設定領域を含まないことを確認。metadata成果物を生成。
- GUIは接続せず画面構築を確認。実機のST-Link・RTT・CAN通信は未検証。

## スクリプトのログ保存先

スクリプトが生成するログ・計測記録・Flashバックアップの既定保存先はScript/log/。RTT収集は日時別フォルダ、UARTはuart_<日時>.log、保守GUIはmaintenance_openocd.log、FW更新バックアップはflash_backup/<日時>/、旧キャリブレーション読出しはcalibration/へ保存する。明示した-LogPath／-OutputPath／--backup／-CalibrationPathは優先する。Script/log/全体はGit追跡対象外。既存のプロジェクト直下log/も引き続き無視する。

## CANデバッグGUIのリセットとエラー表示

`Tool/diagnostics/can_check.py`の「MCUリセット（エラー解除）」は自個体の単発opcode=0x02を1回送る。GUIの運転継続送信と未送信操作を破棄し、再起動後は明示操作まで運転を再開しない。FWの電流リミットは起動値2.2 Aに戻るため、必要な値を再設定する。エラーはIDに加え日本語の意味を表示し、未定義IDも番号を残す。リセット対応には更新したFWが必要で、ブート中にも使用する場合はブート更新も必要。
