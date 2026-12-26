# STM32G474CBT / LQFP48 ピン割り当て

2026-10-25更新。SW入力をPC13〜PC15へ移し、ESC_PWMをPB3へ割り当て。M0 = U12 / J1 / J4、M1 = U13 / J13 / J10。

| 機能 | M0 ピン（端子番号） | M1 ピン（端子番号） |
|---|---|---|
| IN1 / PWM | PA9 (31), TIM1_CH2 | PA2 (10), TIM15_CH1 |
| IN2 / PWM | PA8 (30), TIM1_CH1 | PA3 (11), TIM15_CH2 |
| 電流制限 | PA5 (13), DAC1_OUT2 | PA4 (12), DAC1_OUT1 |
| 電流検出 | PA1 (9), ADC1_IN2 または ADC2_IN2 | PA0 (8), ADC1_IN1 |
| 温度 | PA6 (14), ADC2_IN3 | PA7 (15), ADC2_IN4 |
| 磁気エンコーダ NCS | PB12 (26), GPIO | PB1 (17), GPIO |
| ENC_A | PB6 (43), TIM4_CH1 | PB5 (42), TIM3_CH2 |
| ENC_B | PB7 (44), TIM4_CH2 | PB4 (41), TIM3_CH1 |

| 共通機能 | ピン（端子番号） |
|---|---|
| SPI2 SCK / MISO / MOSI | PB13 (27) / PB14 (28) / PB15 (29) |
| I2C1 SCL / SDA | PB8 (45) / PB9 (46) |
| FDCAN1 RX / TX | PA11 (33) / PA12 (34) |
| USART3 TX / RX | PB10 (22) / PB11 (25) |
| 電源電圧 | PB0 (16), ADC1_IN15 |
| SW_0 / SW_1 / SW_2 | PC13 (2) / PC14 (3) / PC15 (4) |
| SW_3 | PA10 (32), GPIO入力 |
| ESC_PWM | PB3 (40), TIM2_CH2, AF1 |
| SWDIO / SWCLK | PA13 (37) / PA14 (38) |
| NRST | PG10-NRST (7) |
| HSE OSC_IN / OSC_OUT | PF0 (5) / PF1 (6) |
| VREF+ | 20, +3V3（VDDA と共通） |

- M0 PWM と M1 PWM は別タイマで、周波数を個別設定できる。同一モーター内の2出力は同じタイマ周期を使う。
- TIM4 / TIM3 はそれぞれエンコーダモード専用。PWM用タイマと共有しない。
- M0のIN1はTIM1_CH2、IN2はCH1。M1のENC_AはTIM3_CH2、ENC_BはCH1。方向とカウント符号を実機で確認する。
- NCS は GPIO 出力で個別制御し、SPI2 はソフトウェア NSS を使用する。
- SW_0〜SW_2 はアクティブLow入力とし、内部プルアップを有効にする。SW5 / SW6 / SW7 がそれぞれ接続済み。追加済みSW8のSW_3はPA10に接続したまま保持。
- PC14 / PC15 はGPIO入力として使用し、LSE（外付け32.768kHz水晶）は無効にする。HSEのPF0 / PF1には影響しない。
- ESC_PWMはPB3をAF1、TIM2_CH2をPWM出力に設定する。TIM2はモーターPWM（TIM1 / TIM15）およびエンコーダ（TIM3 / TIM4）とは独立。周期とパルス幅は使用するESCの仕様に合わせる。既存ESC_PWMネット（R24 / D1側）に接続。
- LEDはLP5814（I2C1、7bitアドレス0x2C）経由でD8のRGBとD5の単色LEDを制御する。電源表示D4 / D7にMCUの制御線はない。
- PB3をESC_PWMに使うため、デバッグはSWDを使用し、JTAG / SWOは使用しない。
- I2C1 用 J14 は 1=GND、2=+3V3、3=SCL、4=SDA。R22 / R23 は各 4.7kΩ の外部プルアップ。接続機器・配線容量・通信速度に応じて抵抗値を調整する。
- PB8 は BOOT0 兼用。I2C信号の状態で起動先が変わらないよう、ファーム書き込み時にブート用オプションバイトの設定を確認する。
- CAN は既存 MAX3051 / J2 / J3 に接続。MAX3051 を使用するため CAN FD のデータフェーズ高速化には対応するトランシーバの再選定が必要。
- VREF+ を +3V3 に接続し、同電源に C19=0.1µF / C20=1µF を追加。PCBでは VREF+ / VDDA 近傍に配置する。
- 未使用 GPIO: PB2、PA15（回路図上は未接続マーク）。

本書は回路図の接続仕様。今回の更新では回路図と本書を変更。PCB・製造データ・FW設定は未更新。PCB/実機との一致は別途確認する。

参照: [STM32G474 データシート DS12288、LQFP48 ピン配置・ピン定義・代替機能表](https://www.st.com/resource/en/datasheet/stm32g474cb.pdf)
