> **2ステア基板の回路根拠資料。** 本文の周辺機能候補と「既存FWとの差分」は回路照合時点の比較記録。現行の制御・運転条件は[FW仕様](fw_spec.md)、実際の初期化は`Core/Dual/dual_board.c`を正とする。
> HSEは8 MHz、磁気センサーはMA732。回路のネット名と実機の論理軸は区別する。現行FWのSPI CS対応は**論理M0=PB1、M1=PB12**（手動確認による入替済み）で、下表の回路ネット名M0_NCS/M1_NCSと同一視しない。

# DualDCMotorDriver_V4 回路仕様・FW接続仕様

[回路図PDF](../../hardware/steer/schematic.pdf)

## 1. 根拠と適用範囲

2026-12-17に保存済み回路図を複製し、KiCad 10 CLIでPDFとXMLネットリストを出力した。SW1とSW5～SW8について、回路図の接続先とPCBの両端のパッドのネット名を照合した。実機の導通と押下応答は未確認。その他の回路説明は2026-10-24時点の比較記録であり、基板全体を再検証したものではない。

- 収録した回路図のSHA-256は `89fab92243127f25b7e36a242f8d30fa522b444c44b14aa6cbbf60646fceb8ed`。
- スイッチ入力は [dual_board.c](../Core/Dual/dual_board.c) と [dual_switches.h](../Core/Dual/dual_switches.h) で設定・判定する。[手動駆動](fw_spec.md#s2s3の手動駆動)はシルク2と3を使う。

## 2. 基板構成と現時点の相違点

| 機能 | 現在の回路 |
|---|---|
| MCU | U2: STM32G474CBTx、LQFP48、3.3V動作 |
| ブラシ付きDCモーター | M0=U12、M1=U13。各DRV8231ADDAR / C5218849 |
| 電流制限 | 各軸独立、DAC1の2出力から各VREFへ入力 |
| 電流測定 | 各IPROPIを1kΩで電圧化しADCへ入力 |
| モーター温度 | 各軸外付け抵抗式センサー用2ピン入力、3.3Vへの10kΩプルアップ |
| インクリメンタルENC | 各軸A/Bの2入力、Z入力なし |
| 磁気ENC | 外部センサー2台用。SPI2共有、NCSは軸別GPIO |
| CAN | FDCAN1 + MAX3051、120Ω終端を基板上に常設 |
| I2C | I2C1共有。LP5814と外部J14、各線4.7kΩプルアップ |
| 表示 | LP5814でRGB 3色＋単色LED 1個。電源表示LEDは別 |
| スイッチ | SW1はリセット専用。SW5～SW8はMCUのGPIO入力 |
| デバッグ/シリアル | SWDとUSART3をP1へ引き出し |

現在のL2/L6は **IHLP4040DZER101M11 / C845067、各100µH**。前回作業時の47µH/C3220907ではない。M0はOUT2側、M1はOUT1側に各1個を直列接続している。

RGB D8の共通アノードとU14のVCCは、いずれも **+3V3**。+5V生成用U16は現在の回路には存在しない。古い「RGB anode +5V」注記を給電仕様として扱わない。

## 3. MCUピン割り当て

端子番号はU2のLQFP48物理端子。周辺機能欄は今回路に対応する設定候補で、既存 `.ioc` の設定とは異なる。

### 3.1 軸別信号

| 機能 | M0: ネット / MCU端子 | M1: ネット / MCU端子 | 周辺機能候補・方向 |
|---|---|---|---|
| IN1 | M0_IN1 / PA9 (31) | M1_IN1 / PA2 (10) | TIM1_CH2 / TIM15_CH1、出力 |
| IN2 | M0_IN2 / PA8 (30) | M1_IN2 / PA3 (11) | TIM1_CH1 / TIM15_CH2、出力 |
| 電流制限 | M0_Current_Limit / PA5 (13) | M1_Current_Limit / PA4 (12) | DAC1_OUT2 / DAC1_OUT1、アナログ出力 |
| 電流検出 | M0_Current / PA1 (9) | M1_Current / PA0 (8) | ADC1_IN2 / ADC1_IN1、アナログ入力。M0のPA1はADC2_IN2も選択可 |
| 温度 | M0_TEMP / PA6 (14) | M1_TEMP / PA7 (15) | ADC2_IN3 / ADC2_IN4、アナログ入力 |
| 磁気ENC選択 | M0_NCS / PB12 (26) | M1_NCS / PB1 (17) | GPIO出力、通常High・選択時Low |
| ENC A | M0_ENC_A / PB6 (43) | M1_ENC_A / PB5 (42) | TIM4_CH1 / TIM3_CH2、入力 |
| ENC B | M0_ENC_B / PB7 (44) | M1_ENC_B / PB4 (41) | TIM4_CH2 / TIM3_CH1、入力 |

同一モーターのIN1/IN2は同一タイマ周期で動かす。TIM1とTIM15の同期は必要に応じて設計する。ENC用TIM4/TIM3とPWM用TIM1/TIM15は分離する。

2026-10-24のIO変更で、M0のIN1/IN2、M0/M1の電流ADC・電流制限DAC、M1のENC A/Bが入れ替わった。M0ではIN1=CH2・IN2=CH1、M1のENCではA=CH2・B=CH1となる。配列添字や軸番号と周辺機能チャンネル番号を同一視せず、PWMの方向とエンコーダーカウントの符号を再確認する。

### 3.2 共通信号

| ネット/用途 | MCU端子 | 機能候補・接続先 |
|---|---|---|
| SPI2_CLK | PB13 (27) | SPI2_SCK、J8/J9共通 |
| SPI2_MISO | PB14 (28) | SPI2_MISO、J8/J9共通 |
| SPI2_MOSI | PB15 (29) | SPI2_MOSI、J8/J9共通 |
| I2C1_SCL | PB8 (45) | I2C1_SCL、U14/J14共通、BOOT0兼用端子 |
| I2C1_SDA | PB9 (46) | I2C1_SDA、U14/J14共通 |
| CAN_RX | PA11 (33) | FDCAN1_RX ← MAX3051 RXD |
| CAN_TX | PA12 (34) | FDCAN1_TX → MAX3051 TXD |
| USART_TX | PB10 (22) | USART3_TX → P1.5 |
| USART_RX | PB11 (25) | USART3_RX ← P1.6 |
| BATT_V | PB0 (16) | ADC1_IN15 |
| SW_0 | PC13 (2) | シルク **0**（回路図SW5）、押すとGND |
| SW_1 | PC14 (3) | シルク **1**（回路図SW6）、押すとGND |
| SW_2 | PC15 (4) | シルク **2**（回路図SW7）、押すとGND |
| SW_3 | PA10 (32) | シルク **3**（回路図SW8）、押すとGND |
| ESC_PWM | PB3 (40) | スイッチ入力には使わない |
| SWDIO | PA13 (37) | P1.4 |
| SWCLK | PA14 (38) | P1.3 |
| NRST | PG10-NRST (7) | SW1でGND、R16=1kΩで3.3Vへプルアップ |
| OSC_IN / OSC_OUT | PF0 (5) / PF1 (6) | Y1の3端子共振子、中央端子はGND |

- SW_0～SW_3には外付けプルアップがないため、GPIO内部プルアップを有効にする。押下判定はLow、チャタリング除去を行う。
- [起動時のID選択](fw_spec.md#起動時の基板id選択)にはシルク0と1を使う。シルク1は回路図SW6に対応し、リセット用の回路図SW1とは別のスイッチである。
- SW5～SW8は端子1がGND、端子2が信号線。SW1は端子1がNRST、端子2がGNDで、押下するとMCUがリセットされる。
- S2・S3で手動駆動中はD8が紫に点灯する。[LED表示一覧](design/led_patterns.md)を参照する。
- PB8のI2Cプルアップを考慮し、BOOT0の参照方法を決めるオプションバイトを確認する。設定値は回路図だけでは決定できない。
- PB2 (18)、PA15 (39) は未接続。
- VDD=24/36/48、VBAT=1、VDDA=21、VREF+=20はいずれも+3V3。VSS=23/35/47、VSSA=19はGND。VREF+へ内部VREFBUFを出力させない設定とする。
- Y1には周波数/型番が記入されていない。旧FWのHSE=8MHzは現物確認前の仮定であり、今回路の確定仕様ではない。

## 4. 電源と電圧測定

電源端子J5/J11/J12/J15/J16はいずれも **1=GND、2=+BATT**。モータードライバVMは+BATT直結。F1は+BATTから `BATT_fuse` へ入り、その先のU3 LMR50410Y3FQDBVRQ1で+3V3を生成する。F1はモーターVMの直列保護ではない。

F1の保持電流、電源入力の公称電圧/基板許容範囲、コンデンサ耐圧などは回路図の部品値だけでは確定できない。DRV8231A単体のVM動作範囲4.5～33Vを、そのまま基板全体の電源定格としない。

電圧測定は `+BATT → R1=10kΩ → BATT_V → R2=1kΩ → GND`。C1=0.1µFはBATT_VからGNDへ接続。

```text
Vadc = adc_raw / 4095 × VREF+
Vbatt = Vadc × (R1 + R2) / R2 = Vadc × 11
```

12bit・VREF+=3.3V仮定では約8.86mV/LSB、ADCフルスケール相当は36.3V。これは計算範囲であって入力許容定格ではない。VREF+は実電源に追従するため、精度が必要ならVREFINT等で補正する。R1||R2とC1の時定数は約90.9µsで、PWM瞬時波形の測定用ではない。

## 5. モータードライバと制御

### 5.1 接続と論理

| DRV8231A端子 | M0 / U12 | M1 / U13 |
|---|---|---|
| 1 IPROPI | M0_Current、R7=1kΩ対GND | M1_Current、R8=1kΩ対GND |
| 2 IN2 | PA8 | PA3 |
| 3 IN1 | PA9 | PA2 |
| 4 VREF | PA5 | PA4 |
| 5 VM | +BATT | +BATT |
| 6 OUT1 | J1.1へ直結 | L6=100µHを経由してJ13.1へ |
| 7 GND / 9 EP | GND | GND |
| 8 OUT2 | L2=100µHを経由してJ1.2へ | J13.2へ直結 |

| IN1 | IN2 | 動作 |
|---|---|---|
| 0 | 0 | 両出力High-Z、コースト。継続するとスリープへ移行 |
| 1 | 0 | OUT1=High、OUT2=Low |
| 0 | 1 | OUT1=Low、OUT2=High |
| 1 | 1 | 両出力Low、ブレーキ |

上表の正逆と機械的な正方向の対応は、モーター配線・ENC極性を含めて実機で決める。符号付きdutyを直接2出力へ同値で書く方式にはしない。PWMのアクティブ極性と、オフ期間をブレーキ/コーストのどちらにするかを明示する。

直近の運用条件はPWM **80kHz**、平均電流約1A、ピーク2A。回路図にPWM周波数は固定されていない。タイマクロック168MHz・エッジアライン・PSC=0ならARR=2099で80kHzになるが、実クロックやカウント方式を変更する場合は再計算する。

### 5.2 電流換算とDAC制限

回路のIPROPI係数は公称1500µA/A、R7/R8はいずれも1kΩ。

```text
Vipropi = |Imotor| × 0.0015 × 1000 = |Imotor| × 1.5 [V/A]
Imotor_abs[A] = (adc_raw / 4095 × VREF+) / 1.5
Itrip[A] ≈ VREF_driver / 1.5
DAC電圧[V] ≈ dac_code / 4095 × VREF+
```

- 1A→1.5V、2A→3.0V。3.3V仮定で電流ADCの公称スケールは約0.537mA/LSB。
- 制限2Aの目安はVREF_driver=3.0V、DACコード約3723。3.3V設定は公称約2.2Aになる。
- これらは公称式。電流ミラー、抵抗、ADC/DAC、基準電源の誤差を含むため、2Aを厳密な上限にする設定値は別途余裕を決める。
- IPROPIは符号付き電流値を出力しない。正逆の符号、回生状態、計測有効性は駆動状態と併せて扱う。コースト中の電流はIPROPIでは観測できない。
- PWM端直後やドライバのブランキング区間を避けて測定する。旧FWのTIM8_CH4→ADC2トリガー経路をTIM1/TIM15へ名前だけ置換しない。2軸の位相、ADCスキャン順、変換時間、DMA、平均化周期を再設計する。
- ドライバの内部電流制限はFWの周期制御とは別。専用nFAULT/nSLEEP端子のMCU接続はなく、温度入力もIC内部温度の読み出しではない。
- 停止/起動時はIN1=IN2=Lowを明示する。DAC=0だけでPWM停止・出力High-Zを保証した扱いにはしない。

## 6. 外部エンコーダー・温度入力

### 6.1 モーターコネクター

| ピン | J1=M0 | J13=M1 |
|---|---|---|
| 1 | U12 OUT1直結 | U13 OUT1からL6経由 |
| 2 | U12 OUT2からL2経由 | U13 OUT2直結 |
| 3 | GND | GND |
| 4 | +3V3 | +3V3 |
| 5 | M0_ENC_A / PB6 | M1_ENC_A / PB5 |
| 6 | M0_ENC_B / PB7 | M1_ENC_B / PB4 |

J1/J13のフットプリントはMolex PicoBlade 53398-0671。実際の嵌合向きはコネクター図面を参照する。ENC線には回路上の外付けプルアップ/レベル変換/RCフィルターはない。外部エンコーダーの出力方式を確認して入力プル設定とタイマ入力フィルターを決める。PPR、4逓倍後のCPR、ギア比、極性は基板の回路定数ではない。

### 6.2 磁気エンコーダーコネクター

| ピン | J8=M0 | J9=M1 |
|---|---|---|
| 1 | GND | GND |
| 2 | +3V3 | +3V3 |
| 3 | M0_NCS / PB12 | M1_NCS / PB1 |
| 4 | SPI2_CLK / PB13 | 同左 |
| 5 | SPI2_MISO / PB14 | 同左 |
| 6 | SPI2_MOSI / PB15 | 同左 |
| 7 | NC | NC |

ステア基板のJ8とJ9にはそれぞれ **MA7x2_enc_V1** を接続します。コネクターはJST SH 7ピンです。電源は3.3 Vで、SCK・MISO・MOSIを共有し、通信する側のNCSだけをLowにします。

上表のM0・M1は回路図のネット名です。[ステアFW](../Core/Dual/dual_board.c)の論理軸はM0がJ9（PB1）、M1がJ8（PB12）です。SPI2はMode 3、16ビット、クロック分周比は32です。

### 6.3 温度コネクターと換算

J4=M0、J10=M1。どちらも **1=GND、2=TEMP**。TEMPはR15/R21=10kΩで+3V3へプルアップされる。外部NTCをTEMP-GND間につなぐ構成。

```text
Rntc = 10000 × Vtemp / (V3V3 - Vtemp)
同じ3.3VをADC基準に使う場合: Rntc = 10000 × adc_raw / (4095 - adc_raw)
```

センサーは村田製作所 NXFT15XH103FA（25 ℃で10 kΩ、B25/50は3380 K）を使用する。25 ℃では約1.65 V、ADC値は約2048となる。温度が上がるとADC値は下がる。[村田製作所 R44EのNXFT15XH103抵抗温度表](https://www.ttieurope.com/content/dam/tti-europe/manufacturers/murata/resources/NTC_Thermistors_Datasheet.pdf#page=34)の公称抵抗を、−40～125 ℃の5 ℃ごとに分圧後のADC値に変換し、[FW](../Core/Dual/dual_thermistor.h)で隣接点の間を直線補間する。

ADC2の256回平均を10 ms周期で読み取る。ADC値が207～3898の外（短絡・断線相当を含む）、DMA更新なし、ADC異常の場合は無効とし、UARTではNA、CANでは0x8000が出力される。範囲外の理由は区別できない。0.1 ℃は表示・通信の分解能であり、実測精度と過熱停止の閾値は未確認。

## 7. CAN、UART、SWD

### CAN

U10=MAX3051、VDD=3.3V。SHDN (5) とRS (8) はGND固定で、FWからトランシーバのシャットダウンやスロープ設定は制御しない。

J2/J3は同じCANバスへ並列接続され、どちらも **1=GND、2=NC、3=CAN_H、4=CAN_L**。R4=120ΩはCAN_H-CAN_L間に常設され、FWでは解除できない。接続時はバス全体の終端数を確認する。

MCUはFDCANを持つが、この基板はMAX3051を使う。既存FWと同様Classic CANを基準とし、CAN FD/BRS対応済みとは扱わない。既存設定の1Mbit/sは移植時もクロックから再検証する。基板からノードIDやビットレートは決まらない。2軸を扱うCANメッセージ形式は別途FW仕様として決定する。

### P1: SWD / UART

| ピン | 信号 |
|---|---|
| 1 | GND |
| 2 | NC |
| 3 | SWCLK / PA14 |
| 4 | SWDIO / PA13 |
| 5 | USART_TX / PB10、MCUから出力 |
| 6 | USART_RX / PB11、MCUへ入力 |

3.3VロジックのUARTで、RS-232トランシーバはない。P1にはNRSTも3.3V電源/VTrefも出ていない。書き込み器の配線は標準SWDヘッダーと同じだと仮定しない。ボーレート・プロトコルはFW側で設定する。

## 8. LP5814、RGB・単色LED

U14=LP5814DRLR / C48029852、I2C1の **7bitアドレス0x2C**。HAL APIが左詰めアドレスを要求する場合は `0x2C << 1` を渡す。R22/R23の4.7kΩは外部J14とも共有する。まず100kHzを移植時の初期設定候補とし、高速化はバス容量等を確認して決める。

| チャンネル | U14端子 | ネット | LED端子 |
|---|---|---|---|
| OUT0 | 8 | LED_R | D8.1、赤カソード |
| OUT1 | 7 | LED_G | D8.4、緑カソード |
| OUT2 | 6 | LED_B | D8.3、青カソード |
| OUT3 | 5 | LED_W | D5.1、単色LEDカソード（白LED用途） |

D8=XL-1615RGBC-RF / C965840、共通アノードD8.2は+3V3。D5.2も+3V3。D5は回路図上の値が汎用 `LED` で、白LEDの具体的な実装型番は未記入。定電流シンク駆動なので、旧FWのGPIO直接点灯APIは使えない。

LP5814は最大電流レンジ、各出力の電流設定、PWM、出力有効化、更新コマンドを設定して使う。低電流から点灯確認し、具体的な設定値はLEDの許容電流と実装品を確認して決める。3.3V給電ではLEDのVf次第で緑・青・白の定電流動作に必要な余裕電圧が不足し得るため、設定電流と実電流/明るさを同一視しない。

電源表示D4は3.3VからR19=4.7kΩ経由でGND、D7は+BATTからR20=47kΩ経由でGNDへ流れる回路で、FWによる制御線はない。

J14: **1=GND、2=+3V3、3=I2C1_SCL、4=I2C1_SDA**。外部機器追加時はLP5814の0x2Cとのアドレス重複と、追加プルアップの合成抵抗を確認する。

## 9. 既存FWとの差分と移植対象

参照したFWは `G474_SWCLDvier.ioc`、`Core/Src`、`Core/Inc`、`Boot/boot_main.c`。既存FWは1軸ステアリング用であり、この基板の2軸対応を表していない。

| 機能 | 現在のFW | 今回路への対応 |
|---|---|---|
| PWM | TIM8_CH2/CH3、PB8/PB9 | M0 IN1=PA9/CH2・IN2=PA8/CH1（TIM1）、M1 IN1=PA2/CH1・IN2=PA3/CH2（TIM15）。PB8/PB9はI2C |
| 電流DAC | PA4、DAC1 ch1のみ | M0=PA5/ch2、M1=PA4/ch1へ。軸ごとに独立管理 |
| 電流ADC | PA1/ADC2_IN2、1軸 | M0=PA1、M1=PA0の2軸。トリガー/平均化/DMA順と軸対応を再設計 |
| バッテリーADC | PA0/ADC1_IN1 | PB0/ADC1_IN15へ。分圧倍率11は同じ |
| 温度ADC | PA3/ADC1_IN4、NTC上側モデル | PA6/PA7、NTC下側モデルへ変更 |
| インクリメンタルENC | TIM4 PB6/PB7 | M0は維持、M1はA=PB5/TIM3_CH2・B=PB4/TIM3_CH1で追加 |
| 磁気ENC | SPI1 PA5/PA6/PA7、CS=PB0、MA732 1台 | SPI2 PB13/PB14/PB15、CS=PB12/PB1、2台へ |
| LED | PC13/PC14のGPIO | I2C1 + LP5814へ |
| ユーザースイッチ | PC15 | PC13/PC14/PC15/PA10へ |
| UART | USART1 PA9/PA10 | USART3 PB10/PB11へ。PA9はPWM、PA10はSW8 |
| CAN | FDCAN1 PA11/PA12、Classic、1Mbit/s | ピンは維持。2軸の指令・状態表現は未実装 |
| ブート時停止 | PB8/PB9をLow固定 | PA8/PA9/PA2/PA3の4入力をLowにする設計へ |

主な変更箇所は `.ioc`、`tim.c/.h`、`adc.c/.h`、`dac.c/.h`、`spi.c/.h`、`gpio.c/.h`、`usart.c`、`can_measurement_config.h`、`motor_control.c`、軸別状態/キャリブレーション/設定管理、ブートローダー。現在の `Boot/boot_main.c` の停止処理は今回路ではI2C線をLowにするだけなので、アプリ側だけの移植では完了しない。

起動順序の設計では、4本のINをLowに保持し、2本のNCSをHighにし、電流制限DACを安全な初期値で起動してから、ADCと各軸PWMを準備する。停止・更新・異常時も2軸のINを明示的に停止状態へ戻す。スリープ復帰時間も駆動再開処理へ反映する。

CAN ID、機械方向、ギア比、電流上限の運用値、温度閾値、PWMオフ期間の方式、センサー更新周期は回路図だけでは確定しない。既存1軸の値をM0/M1へそのまま複製する前に用途を決める。

## 10. 未確定事項・回路図内の不整合

| 項目 | 現在わかっていること / 確認事項 |
|---|---|
| インダクタ履歴 | 現在はL2/L6=100µH、C845067。過去のC3220907=47µHを今回の仕様へ転記しない |
| インダクタ位置 | M0とM1で直列挿入側が異なる。コネクターとドライバの対応は上表を正とする |
| RGB給電 | 結線は3.3V、注記は+5Vのまま。実機の点灯電流/余裕電圧を確認 |
| HSE | Y1の周波数/実装型番が未記入。8MHzを未検証で確定しない |
| 温度センサー | NXFT15XH103FA。許容温度は未確定。配線方式はプルアップ＋GND側センサー |
| 磁気センサー | [外部接続仕様](#62-磁気エンコーダーコネクター)を参照 |
| 電源/ヒューズ | 基板全体の定格電圧、F1定格は未確定 |
| 白LED | D5は汎用LED値、実装型番は未記入 |
| L1注記 | L1の値は3.3µHだが、付近の注記にSPM4020T-100M-LR（10µH）が残る。電源部の実装値を確認 |
| 実装一致 | 本書は保存済み回路図の仕様。PCB、BOM、実機との一致は未検証 |

## 11. メーカー資料

- [STM32G474 データシート DS12288](https://www.st.com/resource/en/datasheet/stm32g474cb.pdf): LQFP48端子配置、ADC/DAC/タイマ等の機能。
- [STM32G4 リファレンスマニュアル RM0440](https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf): タイマ・ADCのトリガー、レジスター設定。
- [TI DRV8231A](https://www.ti.com/lit/ds/symlink/drv8231a.pdf): 制御真理値表、IPROPI、VREF、計測可能期間、スリープ。
- [TI LP5814](https://www.ti.com/lit/gpn/lp5814): DRLRのI2Cアドレス0x2C、定電流/PWM/初期化。

更新時は回路図からネットリストを再出力して、本書の表と照合する。未確定事項を推測で実装済み仕様に昇格させない。
