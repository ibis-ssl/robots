# AtlasSubBoard_V1

[FW共通](../../doc/board_rules.md#全基板)・[対象基板の条件](../../doc/board_rules.md#atlas-sub)・[開発の進め方](../../doc/development.md)・[記録と整理](../../doc/work_log_rules.md)・[作業ログ](../../doc/work_log.md)・[保管一覧](../../doc/work_log/archive/README.md)

STM32G431（Flash 32 KB 設定）、HSE 8 MHz、SYSCLK 160 MHz。AtlasSubBoard_V1 の基板に合わせたドリブラー制御と光学センサーのファームウェア。Orion_F303_sub の機能と G474_Orion_main のフレーム形式を参照した。通常運用にはCANブートローダーを使用する。

## [ESC設定用UART・Arduino 4way互換モード](doc/esc-uart.md)

USER_1（SW6）を押したままの電源投入はESC設定用。通常の起動時は両ボタンを離す。[診断CLI](doc/esc-uart.md#cliでの診断) は設定時に `python Script/esc.py check`、通常時に `python Script/esc.py monitor` を使う。

## [CAN更新と復旧手順](doc/can-update.md)

通常版は `python Script/build_can.py` で作成する。導入済みの基板にCubeIDEのDebug・Releaseや単体版をSWDで書き込むとブートローダーが消える。

## 単体版の開発環境

STM32CubeIDE で File → Import → General → Existing Projects into Workspace からrobots 内の `atlas/sub/` を選ぶ。リポジトリの原本を直接使うため、ワークスペースへのコピーは無効にする。Debug と Release を用意した。CubeMX の .ioc は使わず、初期化は Core/Src/board.c で管理する。STM32CubeG4 V1.6.3 の CMSIS と HAL を同梱。

Arm GNU Toolchain を PATH に登録して PowerShell からも実行できる。

~~~powershell
./Script/build.ps1 -Configuration Release
./Script/test.ps1 -Compiler zig
~~~

出力は build/Release/AtlasSubBoard_V1.elf、.hex、.bin。テストはホスト用の GCC または Zig を使う。ziglang を入れた Python の場合は -Compiler に python.exe のパスを指定する。

## 実機資料

[回路図](../hardware/sub/schematic.pdf) ／ [表面](../hardware/sub/F.svg) ／ [裏面](../hardware/sub/B.svg) ／ [実機確認](doc/bringup.md)

回路図・部品表は設計時の記録。U2 は設計上 G431KBU6。SWD では 0x468、32 KB と認識したので、IDE とスクリプトは G431K6Ux 相当の 32 KB に制限した。正確な型番は現物刻印で確認する。

PowerShell で `./Script/build.ps1 -Configuration Bench` を実行すると診断版を作成する。PA9 はプルダウン入力、IR は消灯、FDCAN は内部ループバック。起動時に指令 0、+0.5、−0.5 とタイムアウトを内部で確認する。CAN更新に使う通常版は Script/build_can.py で作成する。

## 初回確認

1. 対象が Atlas の STM32G431 であることを確認する。初回の書き込みにはAtlas専用の factory.bin を使う。
2. P1 の 1 GND、3 SWCLK、4 SWDIO に接続する。2 は未接続。ターゲットに別途電源を供給し、プローブの VTref が必要な場合は基板の 3.3 V から取る。P1 に NRST と電源は出ていない。
3. ESC の信号線を外した状態で SWD から factory.bin を 0x08000000 に書き込み、照合する。P1 の 5 TX と 1 GND で起動ログを確認する。3.3 V UART、2 Mbps、8N1。6 は RX。ログは100 ms周期。
4. J1 の 1 PWM と基板 GND の間で周期20 ms、中立1500 µsを確認する。指令0、±0.5、通信断の順に試し、1500、1800／1200、1500 µs に戻ることを確認する。J1 の2番は ESC テレメトリ入力。ESC と GND は電源側で共通にする。
5. ボールなし／ありでログの ball、blocked、opt と、[ADC診断](doc/firmware.md#ボールセンサーのadc診断)の点灯生値を確認する。ir は診断用の差分。光軸と照明に合わせて Core/Inc/atlas.h の閾値を調整する。コネクタ抜けや断線は遮光と区別できない。バッテリー表示はテスターの値と比較する。
6. 実際の ESC が双方向で、停止点と両端のパルス幅を受け付けることを確認してから接続する。初回はドリブラーの負荷を外し、機体を固定して低い指令値で回転方向を確認する。

[通信と入出力の仕様](doc/firmware.md) を参照。
