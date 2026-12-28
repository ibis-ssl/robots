# 両機種のマウスとAtlas配置検討をmainに統合しOrion SubのESC設定経路を調査

- 作業日　2026-12-28
- セットアップ　Windows開発PC、STM32CubeCLT 1.21.0、Python 3.13、Clang、WSL、KiCad 10。実機接続、書き込み、駆動、回路変更なし。

[作業ログ一覧](../../work_log.md)・[マウスFW](2026-12-28-mouse-fw.md)・[Sub周期](2026-12-28-orion-sub-can.md)・[Atlas配置](2026-12-28-atlas-relief.md)

## main統合

origin/main ff1c40aを基点にstudy/adns3080の3b32c4dとstudy/atlas-camera-fitの22737faを統合。競合したログ一覧は双方を採用。Orion Main v2は1600 CPI、v3は従来換算で、統合版v4はPower v2と組み合わせて1600 CPIとSubの0x240生存確認を併用する。旧版の試験記録は比較用の注記を付けて維持。版・CRCはこの表を使用する。カメラ配置検討は22737faのまま。specs変更なし。

| 基板 | 版 | 更新用ビルド | CRC32C（A/B順） |
| --- | ---: | --- | --- |
| Orion Main | 4 | Debug build_slot_b.ps1 | 0842E6D4 / 4A8038EB |
| Orion Sub | 2 | Debug build_application.ps1 | 06A5048B |
| Orion・Atlas Power | 各2 | Debug build_application.ps1 | 各3D7785A7 |
| Atlas Main | 50 | Release build_atlas.ps1 | 71A2177F / 14CBB836 |

BIN全7件のCRC32Cを再計算して一致。Orion MainとSubのLOADセグメントにRWX警告あり。Atlas MainのScript/test_drivers.py 66件、WSLのOrion Main Script/test_fw_confirm.py、tools/test_mouse_can.py、tools/test_orion_sub_can.pyが通過。実機の周期・追従性・電気特性は未確認。

## Orion SubでのBLHeli32設定モードの成立条件

[OrionHardwareのORION_sub_v3](https://github.com/ibis-ssl/OrionHardware/tree/ba2c4b1/PCB/ORION_sub_v3)と[AtlasHardwareのAtlasSubBoard_V1](https://github.com/ibis-ssl/AtlasHardware/tree/73469ee/PCB/AtlasSubBoard_V1)からkicad-cliでネットリストを出力して比較。参照のみ。[Atlas手順と実測](../../../atlas/sub/doc/esc-uart.md)・[Atlasの4way処理](../../../atlas/sub/Core/Src/esc_service.c)。

- PC側はP1-5 PA9/TX、P1-6 PA10/RX、P1-1 GND。OrionのUSART1を通常のデバッグから設定用38400 bpsへ切り替える案。ST-LinkのVCPが必要。
- ESC側はJ1-1からR19 100 Ωを介してU1 PB0に直結し、一方向バッファなし。J1-2はPB11のテレメトリで設定には使わない。[STM32F303CBデータシート pp.36,39](https://www.st.com/resource/en/datasheet/stm32f303cb.pdf#page=39)でPB0はTTa、UART代替機能なし。TIM3_CH3入出力とGPIOで19200 bps半二重の送受信を実現する案。1 bit約52.1 µs。返信時には出力を解放する。
- AtlasはR29 10 kΩプルダウンあり。Orionには同等の抵抗も外付けプルアップもない。ESC側のバイアスと立上りを測定し、3.3 Vの範囲でアイドルHighを確認する。5 V直結不可。Atlasで試した4.7 kΩは候補。必要性は未確定。
- [Orionブート](../../../orion/sub/Bootloader/Src/board_io.c)はPB0・PB1をLow固定する。Atlas同様に電源投入からHighが必要なら、設定専用起動を早期判定しPB0のみ切替。通常・更新・異常時の出力停止は維持する。SW5（SW_3、PA3）は通常LCD更新に使用しており、起動時の候補。設定中はPWM・CAN駆動・デバッグ出力を止める。ブート変更は通常のCANアプリ更新の対象外。
- Orion2024B部品表の「サブ基板」17行はtalon32 slim40a。実機の型式・識別子は未照合。Atlasの書込条件0x3706、0x7C00、256 Bを流用できるとは限らない。識別と反復読出し、CRC、通常起動への復帰を先に検証する。今回は調査のみ。
