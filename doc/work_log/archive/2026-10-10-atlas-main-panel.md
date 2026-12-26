# Atlas Mainの表示・LED・スイッチ試験

- 作業日　2026-10-10
- セットアップ　4WS_MainFW、STM32G474、表示・LED・スイッチ試験
- 保管理由　基板統合前の構成・手順の記録

[保管一覧](README.md)

## 作業記録

### LCD描画・通信時間の実測（2026-10-10）

- 対象はSTM32G474RET6、HCLK=170 MHz（実機のSystemCoreClockを読取り）、I2C1 TIMINGR=0x60400D28、PB7/PA15内部プルアップ、SH1106 0x3C、128x64・1,024 byte全画面・137トランザクション。Debug FW（-O0）、通常の500 Hz制御・IMU取得・CAN受信・200 ms LED循環・100 ms診断画面更新を継続した。
- 描画をbegin→commit、HAL送信をHAL_I2C_Master_Transmitの呼出し前後、OLED処理を各oled_processの実行区間、全画面転送をcommit→完了でDWT計測。最初の成功64画面を保存してから読み取った。別起動でも64画面を測定した。

| 区間 | 1回目平均 | 2回目平均 | 2回目最小～最大 |
| --- | --- | --- | --- |
| 描画（画面消去・文字列整形・入力取得含む） | 0.305 ms | 0.305 ms | 0.278～0.340 ms |
| HAL I2C同期送信137回の合計 | 31.034 ms | 31.041 ms | 30.964～31.107 ms |
| oled_process実行時間の合計（HAL送信含む） | 31.350 ms | 31.358 ms | 31.286～31.431 ms |
| commitから全画面転送完了まで | 37.273 ms | 37.293 ms | 35.942～37.621 ms |
| 描画開始から全画面転送完了まで | 37.578 ms | 37.599 ms | 36.229～37.946 ms |
| 描画とOLED処理の合計からHAL送信を除いた差分 | 0.620 ms | 0.623 ms | 0.574～0.683 ms |

- 2回目は描画とOLED処理の合計が平均31.664 ms（10 Hz更新で1秒あたり約317 ms）、転送間の別処理・計測記帳等の間隔が平均5.935 ms。単一HAL送信の最大は0.260 msだった。各区間は割込みを含む経過時間であり、厳密なCPU専有時間ではない。同期HALの待機が処理時間の大半を占める。
- 2回目の計測と同時期のUARTで約10秒間に100画面完成、OLED/IMUエラー0、制御周期超過0、CAN1/2の受信継続とRX破棄・bus-off 0を確認した。記録は`build/hardware/oled-timing-debug-1.json`と`oled-timing-debug-2.json`。各ファイルに全64画面の生サイクル値と集計を保存。
- Debug／Releaseビルドと`python ./Script/test_drivers.py`成功。ST-Link SN `002D00373033510635393935`、SWD 1 MHzで計測対応Debug FWを書込み・照合・リセット済み。実機へはDebugを残した。生成コードと`.ioc`は変更していない。
- 純粋なSCL波形の時間、LCD内部走査・見た目の反映時間、Releaseの実機時間は未測定。計測処理のオーバーヘッドを完全には除去していない。100 msの画面生成待ち時間は表の区間外。

計測対応FWの書込み・リセット後、64画面が保存される約7秒以上待って次を実行する。再計測するときは先にMCUをリセットする。

```powershell
python ./Script/read_oled_timing.py --serial 002D00373033510635393935 --output build/hardware/oled-timing.json
```


### 動作中LEDの繰り返し点灯（2026-10-10）

- 起動時からLED_0→LED_1→LED_2→LED_3→赤→緑→青を1個ずつ各200 ms点灯し、青の次はLED_0へ戻して繰り返す。全High点灯の指定を維持。mainで時刻を判定し、遅延時は連続切替を追い掛けず次のLEDの点灯時間を確保する。
- Appのみ変更し、GPIO・生成コード・`.ioc`は変更していない。READMEと基礎ドライバ文書も更新した。
- Debugビルドと`python ./Script/test_drivers.py`が成功。ST-Link SN `002D00373033510635393935`、SWD 1 MHzでDebug FWを書込み・照合・リセット成功。
- CubeProgrammerの逐次読取りは約1.4秒/回で200 msの切替を捉えられなかった。ST-Link GDB serverでCPU実行を再開し、約4秒間GPIO出力を連続読取りして21状態の変化を確認。0/1/2/3/R/G/Bの順序、青→0の繰り返し、各観測で1個のみHighを確認した。別ポートの逐次読取りが切替をまたぐ場合は再読取りとの不一致を除外した。
- 観測は`build/hardware/led-repeat-fast.json`。非同期読取りなので厳密な200 msの波形測定ではない。点灯の目視と長時間の動作確認は未実施。
- デバッガー切断後もUART4で動作継続を確認。約10秒間でOLED完成画面が101増え、OLED/IMUエラー0、制御周期超過0、CAN1受信の継続を確認した。デバッガー接続時のCPU停止による制御入口遅延は計数に残っている。


### OLED I2C速度の段階試験（2026-10-10）

- 対象はSTM32G474RET6、ST-Link SN `002D00373033510635393935`、SWD 1 MHz。OLEDはPB7 SDA / PA15 SCL、内部プルアップ、0x3C。Debug FWを各段階で書込み・照合・リセットし、UART4（COM167、2,000,000 baud）で計数を読み取った。
- PCLK1=170 MHz、アナログフィルター有効、DNF=0。CubeMX 6.15の`I2cTimingTraitement`で立上り100 ns・立下り10 nsを仮定してタイミング値を算出した。内部プルアップの実測波形に基づく値ではない。

| 設定速度 | TIMINGR | 起動後の有効診断区間 | 完成画面の増分 | 更新回数/秒 | OLEDエラー | IMUエラー | 制御周期超過 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 50 kHz | 0x6080DFFF | 14.602秒 | 49 | 3.36 | 0 | 0 | 0 |
| 100 kHz | 0x30E0A7F6 | 14.600秒 | 73 | 5.00 | 0 | 0 | 0 |
| 200 kHz | 0x20B0709C | 14.700秒 | 147 | 10.00 | 0 | 0 | 0 |
| 400 kHz | 0x60400D28 | 59.700秒 | 597 | 10.00 | 0 | 0 | 0 |

- 各段階の記録時間は15/15/15/60秒。表はIMU取得が有効になってからの最初と最後の診断値の差分で、制御呼出し数÷500から時間を算出した。400 kHz設定のIMU取得は約490回/秒、制御最大実行時間は455 cycles。全段階でCAN1受信が継続し、RX破棄・bus-offは0。今回CAN2受信は0なので負荷時の両バス動作は未確認。
- 実機I2C1 TIMINGR=0x60400D28をHOTPLUG読取りで確認した。現在の設定として400 kHzを採用し、`.ioc`・生成`Core/Src/i2c.c`・Boardの値を同期した。GPIO_NOPULLから内部プルアップへの変更は従来どおりBoardの実行時設定。CubeMX本体の再生成は未実施で、再生成後は設定を照合する。
- `python ./Script/test_drivers.py`とDebug／Releaseビルドが成功。最終Debug FWを再書込み・照合・リセットし、さらに10秒間で100画面の完成、OLED/IMUエラー0、制御周期超過0を確認した（`build/hardware/i2c-400-final-uart.txt`）。
- 記録は`build/hardware/i2c-<速度>-uart.txt`、`i2c-<速度>-result.json`。全画面の転送完了計数を確認したが、実表示の目視、スイッチ操作に対する応答時間、SCL実周波数・立上り/立下り時間、長時間・温度変動の動作は未確認。通信成功を波形の規格適合とは扱わない。


### スイッチ内部プルアップと1/0表示（2026-10-10）

- `hardware.md`の回路仕様に従い、外付けプルアップのないSW8～10（PC13/14/15）に内部プルアップを設定。外付け10 kΩのあるDIP、抵抗ラダーのU_BTN、NRST、IMU_FSYNCは設定を変更しない。
- `.ioc`のGPIO_PuPdをGPIO_PULLUPへ変更し、生成`gpio.c`のSW群とIMU_FSYNCを分離。PC14をSW_1として`.ioc`・生成`main.h`・Board入力IDへ追加。設定と生成コードを照合した。CubeMX本体による再生成は未実施で、再生成後は同じピン割当とpull設定を確認する。
- OLED下3行をDIP 0123、SW 012、BTN LTRBCの1/0表示へ変更。GPIO生レベルはHigh=1/Low=0。ADC方向判定は押下0・非押下1、無効時は?。同時押下、デバウンス、モード割当は追加していない。NRSTは表示対象外。
- Debug／Releaseビルド、既存HALモック試験成功。Appの入力モックは開放Highとして扱うため、実接点の押下・変更を検証するものではない。Debug Flash 61,740 byte、Release Flash 35,788 byte、RAMは両構成12,784 byte。
- ST-Link SN `002D00373033510635393935`、SWD 1 MHzでDebug FWを書込み・照合・リセット成功。GPIOC PUPDR=0x54000000でPC13～15がpull-up、GPIO入力で各SW=Highを確認。
- 実機の画面バッファを取得・字形を復号し、`DIP 0123 0111`、`SW  012  111`、`BTN LTRBC 11111`を確認。`build/hardware/switch-display.bin`、`switch-display.txt`に保存。`switch-monitor.json`でOLEDアドレス0x3C、完成39フレーム・エラー0、IMUエラー0、制御周期超過0を確認。
- スイッチの実押下・ロータリー全位置・画面の目視は未確認。SWD診断はCPU停止を伴うため、診断中のCAN受信喪失・破棄は通常運転の評価と区別する。
