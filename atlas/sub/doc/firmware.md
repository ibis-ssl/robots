# Atlas V1 制御仕様

## ESC設定モード

USER_1（SW6）を押しながら電源を入れると、PA9はESC設定用の1-Wire信号になる。[ST-Link UARTと4wayの接続手順](esc-uart.md)を参照。以下のCAN・PWM・ボタン動作は通常モードに適用する。

## Main との通信

FDCAN1（PA11 RX、PA12 TX）を Classic CAN として使用。1 Mbps、標準ID、データ8 byte、BRSなし。160 MHz を2分周し、Prescaler 5、TSEG1 13、TSEG2 2。float は IEEE754 binary32 リトルエンディアン、送信の未使用領域は0とする。

|方向|ID|内容|周期|
|---|---|---|---|
|受信|0x104|先頭4 byte が -1 ～ +1 の速度指令|200 ms 未満で更新|
|送信|0x204|先頭4 byte にOrion 同様、速度フィールドを int16_t として float 化。未受信または150 ms経過で0|1.5 ms|
|送信|0x214|先頭4 byte がバッテリー電圧 V|1.5 ms|
|送信|0x240|byte 0 が検出有無、byte 1 が位置|1.5 ms|

Orion の ID とデータ形式を維持。500 µs ごとに速度、電圧、ボール検出を順番に送る。0x105 のサーボと LCD は Atlas に未搭載。Main のボード監視では 0x214 を使用する。

## タイミングと操作

- PA9 TIM1_CH2、50 Hz、指令値を d として 1500 + 600 × d µs。起動後1秒の指令は破棄する。非数、範囲外、受信タイムアウト、バスオフで中立へ戻す。次の PWM 周期に反映する。通常版ではSW5（SW_0、PB5）を20 ms押すとOrionと同じ1800 µs（+50%）で回転し、離すと中立。押下中のCAN指令は破棄し、解放20 ms後から新しい指令を受け付ける。起動直後やバスオフ時に押されていた場合は一旦離す必要がある。Motor試験版ではSW5は従来どおり停止用。
- TIM6 の500 µs周期で消灯、IR0点灯、IR1点灯を切り替え、切替直前に ADC1 で測る。PA4 と PA6 は High 点灯。R3・R4（各100 Ω）経由でJ7の2番・3番を駆動し、1番は共通GND。旧MOSFET基板とは点灯極性が逆。実機で各ピンのピーク電流を確認する。PA1 の消灯値から各点灯値を引く。差分1900未満で遮光、2100以上で解除。IR1 が遮光なら位置0、IR0 だけなら5。PB6 は検出時 High。UCPD のプルダウンを起動時に解除する。
- PB0 ADC1_IN15 は R1 10 kΩ、R2 1 kΩ、VDDA 3.3 Vを想定。電圧は ADC値 × 36.3 / 4096、平滑化係数0.1。
- USART1 RX は PA10、115200 8N1。KISS 10 byte、CRC-8 多項式0x07、初期値0。byte 7、8 のビッグエンディアン速度フィールドを使用。機械回転数への換算は行わない。実際の ESC の設定とプロトコルは未検証。AM32 の場合は [30ms Telemetry](https://github.com/am32-firmware/am32-wiki/blob/main/docs/guides/ESC-Settings-Explained.md) の設定を確認する。
- PA15/PB7 は I2C1。LP5814DRLR の7 bitアドレスは 0x2C。OUT0/1/2 は R/G/B、OUT3 は不使用。D8はCANやモーター指令に関係なく光路を表示。緑は遮光なし、黄はIR0のみ遮光、紫はIR1のみ遮光、赤は両方遮光。緑以外の3状態でCAN 0x240の先頭バイトが1になる。未接続や光軸ずれでも遮光判定になる。ログのblockedはIR0をbit0、IR1をbit1とする。SW6（SW_1、PB3）押下中は白色表示テスト。D8のRGB PWM値は赤・緑・白が16、青が24（従来比1/4）。D4・D7は電源直結。SWO は使わない。
- USART2 ログの tlm は有効期限内の受信値、ok は正常フレーム累計、err は通信・CRC異常累計、txdrop は送信キュー投入失敗累計。CAN行のrxは有効指令の累計、tec/recは送受信エラーカウンタ、boはバスオフ状態。独立ウォッチドッグは公称250 ms。

## ボールセンサーのADC診断

Atlas Subのフォルダで `python Script/build_can.py --ir-trace` を実行する。診断版の出力先は `build/ir-trace/<ビルドID>/AtlasSubBoard.asb`。通常版の自動選択から分けているため、[CAN更新](can-update.md)では対象をSubに限定し、診断版のパスを明示する。通常のビルドでは追加出力しない。

USART2（2 Mbps、8N1）の通常ログに `IR,連番,消灯,IR0点灯,IR1点灯,blocked` が加わる。3つのADC値は差分計算前の12ビット値で、500 µsずつずらして測った1.5 ms分を1組とする。blockedの下位2ビットは各光路の判定。TIM6では測定済みの値をキューに格納し、メインループで送信する。キュー満杯時は新しい組を破棄する。解析では完全な行だけを使い、連番が飛んだ箇所で連続区間を分ける。

### 消灯後の回復波形

`python Script/build_can.py --ir-recovery` で `build/ir-recovery/<ビルドID>/AtlasSubBoard.asb` を作る。診断版はSub単体を指定して更新する。通常のLED切替と判定条件は維持し、消灯直後の処理中に1回、TIM7で約50 µsごとに9回、ADC1で受光入力と電圧を追加変換する。TIM7はTIM6と同じ割り込み優先度で動作し、追加変換の電圧値は捨てる。

UARTの形式は `RC,連番,通常消灯値,IR0,IR1,blocked,通常消灯時刻,t0,v0,...,t9,v9`。通常消灯時刻と各tは消灯処理直後からADC変換開始直前までのDWT経過時間（µs、160 MHz換算、整数切り捨て）、vは対応する受光ADC値。通常消灯値は追加10点の後に取得する。時刻はADCのサンプル保持や変換完了の時刻とは異なる。追加10点がそろわない周期は出力しない。

## 参照

[STM32G431 データシート](https://www.st.com/resource/en/datasheet/stm32g431k8.pdf) ／ [LP5814 データシート](https://www.ti.com/lit/ds/symlink/lp5814.pdf)

