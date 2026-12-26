# Atlas Mainの方位維持と基板更新

- 作業日　2026-12-18
- セットアップ　Atlas Main、Radxa、IMU、ST-Link
- 保管理由　AtlasのSBC接続をJ15 SPI2に統一したため

[保管一覧](README.md)

## 作業記録

- 2026-12-18 [Mode 5 A1](../../../atlas/main/doc/atlas_bringup.md#mode-5-a1)。ホスト29件に合格し、Debug、Release、A/Bをビルドした。SW7の0～2で方位補正、通信途絶、復帰を確認した。模擬舵角±524 mradで機動性255の場合のみ発進し、機動性0、全輪同方向のずれ、先行操舵では駆動指令ゼロを確認した。Radxa ZERO 0番機からMainを更新し、最終版はB、世代7、92448 byte、CRC32C 609956FD。確定時の周辺起動失敗はJ13 restartで復旧し、state=4、error=1と電源版応答を確認した。停止付きUARTのA1、A0、A1で受理番号は71、71、73。UDPの機動性0、102、255で74～76を受理した。通常停止77の後の1秒は125フレーム、電流指令表示は全輪0 A、回転数の絶対値は最大8 rpm、電圧23.02～23.25 V。実機の操舵キャリブレーション・駆動・負荷時周期の計測は行っていない。

- 2026-12-18 [IMUによる方位維持](../../../atlas/main/doc/atlas_bringup.md#手動操作の方位維持)。ドライバー試験22件、ネットワークGUI試験8件に合格。模擬FIFOでキャリブレーション前の禁止、車輪速度差とVision補正からの独立、J13とRTTの旋回補正方向、IMU欠測時の停止と再許可、±πの折返しとPDの制限を確認した。単一Debug／Release、A/Bをビルドし、Radxa ZERO 0番機からB（世代5、89748バイト、CRC32C AFEE4F13）に更新した。仮起動成功後、確定時にCAN2の周辺起動が失敗した。RadxaからMainを再起動すると起動確認に成功し、両ブリッジが復帰した。RTTでは boot=1、esc=F、cal=0、全輪0 mA。約10秒間に20 ms間隔で読み取った500点で待機、方位有効、始終差+0.024°。25点でステア温度が2軸分欠測した。SWDで制御用ジャイロの積分値と角速度の更新も確認した。実機での操舵初期化キャリブレーション・駆動・ゲイン調整は行っていない。

- 2026-12-18 [RadxaからのMain・ステア・電源更新と起動確認](../../../atlas/main/doc/records/2026-12/atlas_update.md)

- 2026-12-18 [ST-Linkの復旧手順](../../../atlas/main/doc/stlink_recovery.md)を確認した。MainのSTLINK-V3MINIE（`004500293033510735393935`、V3J17M11）でUSB通信エラー後にUSBを抜き差しし、RTTの応答が復帰した。STM32CubeProgrammer 2.22.0のHot PlugでMainのUID `0045004D 4B305018 20383859` を読み取った。指定1000 kHzでは表示1000 kHz、指定400 kHzでは表示200 kHzで同じUIDだった。USB再起動は `-WhatIf` で複合デバイス1台への限定を確認した。管理者権限での再起動は今回未実施。[過去の再起動試験](../../../atlas/main/doc/records/2026-12/cm4_uart_swap_20261210.md#st-link復帰後の確認)では復帰後も通信が不安定だった。

- 2026-12-18 [操舵ページ](../../../atlas/main/doc/design/local_modes_oled.md)の温度表示を追加した。Debug／Releaseのビルドと `python Script/test_drivers.py` に合格した。未キャリブレーション、負温、0℃、無効値、未受信、期限切れをホストで確認した。方位補正を含むRelease（ELF SHA-256 `A4CD120039ADAECE2DB6602F20E7B081A9A049CCFCFCB84039165E9769E2D510`）をMainに書き込み、照合した。初回の起動確認は失敗し、再起動後は `boot=1 esc=F cal=0` だった。SW7=0でRTTから中央、右5回を入力し、OLEDの描画バッファで `06/18 STEER MRAD` の下2行にG0から順に29.9、30.2、31.0、30.0℃が表示され、RTTの温度と一致した。OLED転送エラーは0件。パネルの目視確認はしていない。電源電圧は未受信で、キャリブレーション・駆動は実施していない。
