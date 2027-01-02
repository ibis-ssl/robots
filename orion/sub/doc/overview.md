# Orion_F303_sub 概要

## 役割

STM32F303CBT6（LQFP48）を使用し、次のサブ基板機能をまとめて扱う。

- ドリブラーESCへのPWM指令
- サーボへのPWM指令
- ESCテレメトリの受信
- 2系統の遮断型ボールセンサ判定
- バッテリ電圧測定
- 状態のCAN送信とUARTデバッグ出力
- I2C接続ディスプレイへの状態表示

システムクロックは72 MHz。主要処理はTIM17の2 kHz割り込みから実行し、
メインループは待機する構成である。

## CAN通信

Classical CAN、標準11 bit ID、データ長8 byteを使用する。CAN初期化値は
Prescaler=2、BS1=9 TQ、BS2=8 TQ。現在のフィルタは全IDを受信し、アプリ側で
必要なIDを選別する。

| 方向 | CAN ID | 内容 | データ形式 |
| --- | ---: | --- | --- |
| 受信 | `0x104` | ドリブラー速度指令 | byte 0..3: float32 little endian |
| 受信 | `0x105` | サーボ角度指令 | byte 0..3: float32 little endian |
| 受信 | `0x300` | 予約（現在は処理なし） | 8 byte |
| 送信 | `0x204` | ESCテレメトリ速度 | byte 0..3: float32 little endian |
| 送信 | `0x214` | バッテリ電圧 | byte 0..3: float32 little endian |
| 送信 | `0x240` | ボール検出状態 | byte 0: 検出有無、byte 1: 位置 |

[Subの判定](../Core/Src/main.c)と[送信処理](../Core/Src/can.c)では、0x240の先頭2バイトは未検出で `00 00`、検出時に `01 00` または `01 05`。両方検出なら位置0が優先される。[共通仕様の表](../../../specs/common/orion_can.md#テレメトリー)にある2個の値は、機体では1つのボール検出とその補助情報に使う。第2バイトの位置コードは第1バイトが検出ありのときに読む。[Mainの受信と転送](../../main/doc/overview.md#マウスとsubの受信)も参照する。

ドリブラー／サーボ指令は、約100 msごとの監視カウンタが50を超えると0へ戻る。
カウンタはPWM更新の後に進む。約5秒で指令変数がゼロになり、次のPWM更新に反映される。基板上のスイッチ操作は別経路である。

## UART

- USART1（PA9/PA10）: 2,000,000 bps。`printf`によるデバッグ出力と受信確認に使用。
- USART3（PB10/PB11）: 115,200 bps。ESCテレメトリ受信に使用。

USART1ログは次のコマンドで確認できる。

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\monitor_uart.ps1 -Port COM3
```

## 周期処理

受光素子1個を共有し、発光LED 2個を順に点灯して2本の光路を調べる。ボールの有無は1つにまとめ、どの光路が遮られたかを接触具合の目安にする。TIM17の2 kHzコールバックでボールセンサ処理を3段階に分けて実行する。

各段階でGPIOを切り替えてから、変換済みのADC値を取得する。[ball_sensor()](../Core/Src/main.c) の処理順は次のとおり。

1. PHOTO_0をLow、PHOTO_1をHighにして、基準値 `adc_raw[0]` を取得する。
2. PHOTO_0をHigh、PHOTO_1をLowにして `adc_raw[1]` を取得し、電池電圧を更新する。
3. 両方をLowにして `adc_raw[2]` を取得する。基準値との差としきい値から検出・位置を更新する。[CAN通信](#can通信)を参照する。

Sub v2はTIM17の各割り込みで送信を処理する。0x240は15 ms周期と状態・位置変化時、0x204はESC電文10バイトの受信完了時に速度を通知し、最終受信から100 ms経過時に一度だけゼロを通知する。0x214は100 msごとに1回だけ送る。実際の送信は割り込み周期とバス調停に依存する。

bxCANの自動再送は無効。0x240、0x204はそれぞれメールボックス0、1を使い、TXOKを確認する。初回を含め4割り込みの範囲で未完了なら再試行し、処理中の同一フレームを二重投入しない。新しい値を優先する。メールボックス2は版照会を優先し、電圧は再送しない。旧Mainは電圧のみで通信断を監視するため0x240でも通信監視を更新するMainを先に導入する（[Mainの受信実装](../../main/Core/Src/can_ibis.c)）。

200割り込み（約100 ms）ごとにUARTログ、LED、PWM指令、通信タイムアウトを更新する。

## ビルドと書き込み

[ビルドと初回導入](bootloader.md#ビルド)を参照する。通常の更新は[CM4経由](../../../doc/firmware_update.md#orionの照会と差分更新)。[Debug](../Debug/makefile)と[Release](../Release/makefile)はともに相対パスでリンカースクリプトを参照する。CubeMX再生成後もアプリの開始アドレスとリンク先を確認する。

SWD保守は対象基板とプローブを確認し、出力を停止して行う。常駐ブート導入済みの場合だけ `Script/build_and_flash.ps1` を使う。アプリとメタデータを連続更新する。[flash.ps1](../Script/flash.ps1) を単独で使う場合は `-BootloaderInstalled` と対象の `-ProbeSerial` を指定する。ELFだけを直接書き込まない。ブートも含む `flash_all.ps1` は実機へ書き込むため、ビルド確認には使わない。

## CubeMX再生成時の注意

アプリケーション処理の多くは `Core/Src/main.c` の `USER CODE` 範囲内にある。
CubeMXからコードを再生成した場合は、ビルドだけでなくCAN送受信、2 kHz周期、PWM、
UART DMA出力が維持されていることを確認する。

## 開発用FW識別

- アプリ先頭`0x08004000`から`+0x400`に`FWVR` magicと[日付・版のビルドID](../../../doc/firmware_update.md#fwバージョンの更新)を配置する。
- CAN ID `0x611`でnode 4を指定すると、`0x664`でbuild IDとmetadataのimage CRC32Cを返す。値はリンク後に更新されるため、build IDは固定Flashアドレスからvolatile読出しする。
- アプリ／bootloaderビルド時は`Script/Logs/Build/`へGit hashとdirty状態をJSON保存する。

## ブート時の更新判定

- metadataとアプリ全体CRC32Cが有効なら、bootloaderはCANを初期化せず直ちにアプリへ遷移する。通常起動をCANトラフィックの有無に依存させない。
- アプリはOTA開始要求を受けると安全出力へ遷移し、metadataを無効化してからresetする。無効な場合だけbootloaderがCAN更新を無期限に待つ。
- 転送中断、CRC不一致、書込み途中のresetではmetadataを確定しないため、不完全なアプリを実行せず、CM4から再更新できる。
- [Orion Subのブート書き込みと更新照合](../../../doc/work_log/active/2026-08-27-orion-sub-ota.md)
