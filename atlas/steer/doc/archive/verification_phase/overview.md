> **旧1ステアの参考記録・現行手順として使用しない。** 現在の正は[2ステア仕様](../../overview.md)。

# G474_SWCLDvier ドキュメント

> 動作確認フェーズの保存記録。旧仕様を含むため、今後の設計基準は[FW目標仕様](../single_axis/fw_spec.md)を参照する。整理日: 2026-09-11。

## FW仕様整理の入口（2026-09-11）

追加確定: モーター軸側エンコーダーをPID制御に使用し、ステアリング側磁気エンコーダーで機械端ゼロ合わせの誤差を補正して、再初期化しても同じ角度系を再現する。人間がエンコーダーとステアリング角度の対応を微調整するパラメーターを備える。原点探索・戻しの出力制限は現行の±20%を維持する。duty優先期間は最後のduty受信から100 msとし、後着の角度指令で上書きしない。

CANは2系統。2軸/系統・Classic CAN 1 Mbps・高速4値を8 byte×2フレームへまとめる案では、要求された定常負荷は1系統あたり57.94～70.47%。状態100 Hz・1フレーム/軸を追加する計算例でも上限73.17%。[帯域計算の前提と内訳](../../design/can_bandwidth.md)を参照する。他基板・再送・更新通信は別途加算する。

本プロジェクトの対象は、4輪ステアリング式車輪移動ロボットのステアリング1軸を担当するSTM32 FWである。メインマイコンからCAN指令を受け、モーター1個を制御する。モーター軸側エンコーダーとステアリング側磁気エンコーダーを備える。PC GUIは開発用の確認手段とする。

今後の実装整理は[FW目標仕様](../single_axis/fw_spec.md)を基準に進める。同書は確定要求・設計案・未決事項を区別する。以下の全体像と既存の[実装記録](implementation_spec.md)・[CAN仕様](can_control.md)は動作確認フェーズの実装を説明しており、目標仕様が実装済みであることを示さない。

重要な要求は、約±380°の機械的可動域、出力・探査範囲を制限した初期角度合わせ、FW内角度PID、デバッグ用dutyと競合時の優先、最後の有効制御指令から100 msでの停止。指令は約500 Hzを想定する。摩擦は接地荷重・走行状態で変化し、機械端も過大出力への安全保証とはならない。

フィードバック要求は電流・モーター軸カウント・磁気角・初期位置基準角度が各1 kHz、電圧100 Hz、モーター温度10 Hz。温度センサーは現在未接続で、過熱保護は将来実装する。既存の温度換算コードや古いログを、接続済みの証拠として扱わない。

エラーの発生元・種別・関連値、およびCAN経由FW更新は[Orion参照記録](../../design/orion_error_update_reference.md)に整理した。OrionのCAN番号・2モーター用ID算式・Flash配置は採用未定。今回の変更は日本語ドキュメントのみ。

## 現行プロジェクトの全体像（2026-09-10確認）

STM32G474CBT6（Cortex-M4F、168 MHz）とDRV8231Aで、減速機付きモーターのduty直接駆動、機構原点探索、出力軸角度制御を行う。FWはC11・STM32Cube HALを使用するRTOSなしの構成。PCのPython/Tkinter GUIからUSB-CANのSLCAN経由で指令し、角度・速度・電圧・電流・温度・状態を受信する。

本節は現在のソースの呼び出し経路を確認した概要である。以下の日付付き調査記録には旧仕様が含まれるため、現在の通信仕様は[CAN制御仕様](can_control.md)と合わせて読む。

### 構成と実行経路

| ファイル・ディレクトリ | 現在の役割 |
|---|---|
| `Core/Src/main.c` | 周辺機器、CAN、ADC DMA、PWM、エンコーダー、RTT、MA732補正を初期化し、出力ゼロのREADYへ移行 |
| `Core/Src/stm32g4xx_it.c` | SysTickで1 msごとに`canControlTick()`を実行。FDCAN/DMA割り込みの入口 |
| `Core/Src/can_control.c` | 指令受付、運転モード・通信停止の管理、1 kHz制御の呼び出し、計測集約、CAN送信、UART診断 |
| `Core/Src/can_protocol.c` | duty・電流制限・原点探索・角度指令の8 byte形式と数値の検証 |
| `Core/Src/startup_sequence.c` | CANで開始する非ブロッキングの機構端探索・380°中心復帰 |
| `Core/Src/motor_control.c` | TIM4位置を使う1 kHz角度PD制御（Kp=10、Ki=0、Kd=0.05） |
| `Core/Src/tim.c` / `dac.c` | 80 kHz PWM、電流測定トリガ位相、エンコーダー積算、DRV8231AのVREF設定 |
| `Core/Src/adc.c` / `spi.c` | ADC1/ADC2のDMA計測とMA732のSPI通信 |
| `Core/Src/motor_calibration.c` / `ma732_correction.c` / `rtt_transport.c` | 既存のキャリブレーション・LUT・RTT資産。キャリブレーション実行関数は現在のmainから呼ばれない |
| `Script/` / `tests/` | PC GUI、ビルド・書き込み・計測スクリプト、C/Pythonホストテスト |
| `Drivers/` / `cmake/` / `G474_SWCLDvier.ioc` | HAL/CMSIS、ビルド設定、CubeMX設定 |
| `doc/` / `log/` | 日本語仕様・手順・変更履歴、過去の実機計測記録 |

処理は次の3経路に分かれる。

1. FDCAN受信割り込みで形式を検証し、受信時刻付き指令を32件のRX FIFOへ格納する。1回の割り込みで読むHW FIFOは最大3件。
2. SysTickの1 kHz処理で通信監視、指令適用、原点探索または角度PD、TIM4位置・速度更新、ADC DMA更新確認と10サンプル平均を行う。
3. mainループの`canControlProcess()`でMA732を5 ms周期に読み、物理量換算とCAN送信を行う。`canControlPrintDiagnostics()`は50 ms周期でUART診断を出す。温度換算の`logf()`とUART整形・送信は1 kHz割り込みの外に置く。

### ハードウェアと制御条件

| 対象 | 現行設定 |
|---|---|
| モーター出力 | PB8/PB9、TIM8 CH2/CH3、80 kHz。ARR=2099は`motorPwmStart()`で設定 |
| 主位置フィードバック | PB6/PB7、TIM4 A/B相。16 bit差分を32 bitへ積算し、実測387,286 count/出力軸回転で換算 |
| 絶対角診断 | MA732、SPI1 PA5/PA6/PA7、CS=PB0、16 bit・Mode 3。現在のCAN値は未補正raw由来 |
| 電圧・温度 | PA0/PA3、ADC1連続スキャン・circular DMA |
| 電流 | PA1/IPROPI、ADC2、TIM8 CH4/TRGO2同期。80 kHz取得をHWで64回平均して1.25 kHz出力 |
| 電流制限 | PA4/DAC1_OUT1からDRV8231A VREFへ出力。FW保持値の初期値3300 mV、GUI接続時に1350 mV（0.90 A）を設定 |
| CAN / UART | PA11/PA12のClassic CAN 1 Mbps、node 0・base ID=0x400。USART1 PA9/PA10は2 Mbps |

起動時はPWM=0・VREF=0で待機し、原点探索を自動開始しない。有効なduty指令は初期化前でも適用し、PWMを±80%へ制限する。原点探索完了後は±380°の角度目標を受け付け、PD出力を物理PWM最大±40%、始動出力約16%へ変換する。角度制御はTIM4の位置を使用し、MA732による閉ループ制御ではない。

100 msの指令途絶、RX FIFO異常、Bus-off、動作中の制御tick間隔10 ms超過でPWM/VREFを停止する。電流制限指令だけでは運転を開始せず、動作指令の通信監視も延長しない。角度目標の±380°制限はduty直接運転の可動範囲制限にはならない。電圧・温度計測はフィードバック用で、値に基づく過電圧・過温度停止処理は現在の`can_control.c`にない。

CAN送信周期は角度・速度2 ms、電圧・電流10 ms、温度・MA732 20 ms、状態10 ms（状態変化時にも送信）、ADC/raw 100 ms、電流制限20 ms、制御モード10 ms。main側の処理で送るため、これらは送信スケジュールの目標周期である。

### ビルド・確認範囲

CMake + Ninja + Arm GCCを使い、Debugは`-O0 -g3`、Releaseは`-Os -g0`、Cortex-M4Fの単精度FPUを使用する。リンカ上はRAM 128 KiB、アプリFlash 126 KiB、MA732キャリブレーション用Flash 2 KiB（`0x0801F800`から）を割り当てる。CubeMX生成設定に加えて`USER CODE`領域や独自ファイルで実行時設定を行っているため、`.ioc`だけでは現在の動作を説明できない。

今回の確認ではDebug/Releaseのビルドコマンドが成功し、両方とも`ninja: no work to do.`だった。CのCAN制御ホストテストとPythonの12テストも成功した。FWソース変更、実機書き込み、実機動作試験、1 kHz処理の最悪実行時間計測は行っていない。ホストテストは周辺機器をスタブ化するため、PWM波形・ADC同期位相・機構の原点精度を保証するものではない。

GUIの既定duty制限は従来の±0.20から2倍の±0.40へ変更した。FW側の最終制限±0.80と、`--limit`による0超～0.80の指定範囲は維持する。

## FW側角度初期化・角度制御（2026-09-10）

Python GUIのduty、電流リミット、角度初期化、角度指令を同じページへ統合した。接続時に電流リミット0.90 A（VREF=1.35 V）を自動設定し、FWフィードバックで確認できるまで100 ms周期で再送する。角度初期化はGUIの「角度初期化開始」からCAN `base+8`を送った場合だけFW側で開始する。起動直後や角度未初期化状態でも、従来のduty指令は直接使用できる。

FWの角度初期化は100 ms静止後にduty +0.20で正方向の機構端を探索する。100 ms当たり500 encoder count以下を3回連続で検出すると機構端と判定し、100 ms停止後、duty -0.20で380°相当の408,802 count戻して中立点とする。探索距離3回転または中心復帰10秒を超えるとFAULT停止する。GUIは同じ初期化sequenceを10 ms周期でheartbeat送信し、100 ms途絶するとFWがCOMM_LOST停止する。

初期化後はCAN `base+9`で±380°の目標角度を指令でき、FW側1 kHz PD（Kp=10、Kd=0.05）で制御する。角度制御の物理duty上限は±40%、始動出力は16%。duty指令は初期化・角度制御より常に優先し、受信時点でdutyモードへ切り替わる。停止・Esc、通信断、GUI heartbeat断は初期化・角度制御も停止する。FWの制御モード、初期化完了、sequence、目標角度はCAN `base+10`で返す。

## DAC電流リミットのCAN・GUI制御（2026-09-10）

DRV8231AのVREFをPC GUIから変更できるようにした。RIPROPI=1 kΩ、IPROPI係数=1500 µA/Aより、指令電流上限[A]を`VREF[mV] = 電流上限[A] × 1500`で換算する。GUIスライダー範囲は0～2.20 A、刻み0.01 Aで、現在のGUI既定値は0.90 A（VREF=1.35 V）。ドラッグ中は最大20回/秒で最新値を送る。

電流リミット指令はCAN `base+6`、FWからの実設定値フィードバックは`base+7`を使用する。指令受信時に保持値を更新し、モーター有効中ならDACへ即時反映、無効中なら次回有効化時に反映する。電流リミット指令だけではモーターを有効化せず、duty通信監視時刻も更新しない。UART診断には`limit_mV`を追加した。USB-CANアダプタが正常送信でもまれに`z`応答を欠落する実機挙動を確認したため、周期送信を個別ACK待ちで停止しない。BEL、シリアル書き込み失敗、FW状態フィードバック断を異常判定に使用する。

## duty直接指令とGUI自動接続（2026-09-10）

CAN指令のゼロduty運転許可、enable状態、sequence新旧判定を廃止した。起動時はPWM/VREFともゼロのREADYを維持するが、形式と数値が有効なduty指令を受信すると、READY・RUN・COMM_LOST等の状態やbyte 6の値にかかわらず直ちにRUNへ移行し、VREFを有効化して±80%範囲のdutyを適用する。byte 6は値の検証も行わない。重複・逆行sequenceも適用し、受信sequenceは診断用にフィードバックする。最後の有効指令から100 msの通信断、RX FIFO異常、Bus-offによるPWM/VREF停止は維持する。COMM_LOST後も次の有効dutyで直接再開する。

PC GUIからゼロduty運転許可ボタンとarming状態を削除した。現在の手動duty操作はスライダーをマウスで押している間だけ選択値を10 ms周期で反復し、リリース時に直ちにduty=0へ戻す。停止/Escでもduty=0を送って周期送信を終了し、FWは100 ms監視満了時にVREFを無効化する。FW状態の種類はGUIのduty許可条件にしないが、状態受信100 ms途絶とGUI heartbeat 250 ms途絶時のPC側停止は維持する。

`--port`でCOMを指定した場合、またはVID:PID=0483:5740かつserial先頭`AA`のWeAct候補を検出した場合、先頭候補を選びGUI表示後100 msで自動接続する。専用スレッドがCOMを開き、`C → M0 → A0 → S8 → O`を送ってCAN受信開始まで自動実行する。接続後は電流リミット0.90 Aを自動設定するが、duty指令と角度初期化は自動開始しない。

以下の旧節に残る「ゼロduty運転許可」「停止→READY→再許可」は変更経緯であり、現在仕様は本節と[CAN制御仕様](can_control.md)を優先する。

## PWM同期モーター電流計測（2026-09-09）

PA1/IPROPIを低速センサー用ADC1からADC2へ分離した。TIM8は従来どおり168 MHz、ARR=2099の80 kHz edge-aligned PWMでCH2/CH3を駆動し、ピンへ出さないCH4をPWM2として使用する。TIM8 TRGO2=OC4REFの立ち上がりをADC2 regular conversionの外部トリガに使用する。ADC2はPA1/ADC2_IN2、ADCクロック42 MHz、12.5 cycleサンプリング、12 bit、DMA1 Channel 2 circularである。

ADC2のhardware oversamplingは64回、右6 bit shift、multi-triggerとし、80 kHzの各PWM周期で1回取得した値を64周期平均して約1.25 kHzでDMAへ出す。さらに1 kHz制御側で10個を平均する。したがってCAN/UARTの電流値は瞬時値ではなく、最新約10 ms分の同期測定値である。ADC1はPA0/ADC1_IN1とPA3/ADC1_IN4の2チャネル連続DMA専用とし、ADC1/2の共通非同期クロック分周はDIV4へ統一した。

固定336 countでの測定はduty 0.16のスイッチング端と一致し、実電流が増えてもADC rawが増えないことを実機で確認した。このためCH4比較位置をduty更新時に変更する。通常制御範囲では`phase = duty_count + (2100 - duty_count) / 2`としてslow-decay区間中央を選ぶ。inactive区間が336 count未満となる100%近傍だけ`phase = duty_count / 2`としてactive区間中央へ退避する。例としてduty 0.16は1218 count（約7.25 µs）、0.20は1260 count（約7.50 µs）で測定する。

電流validに対するRUN状態、duty下限、方向反転、整定待ちの判定は削除した。ADC2/DMAの新規データを10回平均すれば、停止中や低dutyでも電流を有効化する。ADC2更新停止・ADCエラー・DMA停止時の無効化は、故障値を有効値として送らないため維持する。IPROPIは非負出力なので電流値に回転方向の符号は付けない。

50 ms周期UARTには`adc_valid=0x..`（入力別bit 0=電圧、1=電流、2=温度）と、現在の動的比較位置を`cur_sync phase=... osr=64 dynamic=1`として出す。物理量側の`valid=0x..`は従来どおりCAN statusと同じbit 1/2/3を使う。診断行の欠落を防ぐため`p()`の整形バッファは384 byteとする。最終的にはPB8/PB9、IPROPI、モーター電流をオシロスコープで同時観測し、選択した区間内でIPROPIが安定していることを確認する。

以下の「ADC物理量換算」「通常DMAへ復帰」にあるADC1の旧3チャネル構成は変更経緯として残し、現在仕様は本節を優先する。

## ADC物理量換算とUART出力（2026-09-09）

VREF+のハードウェア接続修正とADC正常化の確認後、PA0/PA1/PA3の10サンプル平均値を物理量へ換算する設定を有効にした。基準電圧は3.3 V、PA0はバッテリー側10 kΩ・GND側1 kΩの11倍分圧、PA1はDRV8231A IPROPIの1 kΩプルダウンと1500 µA/A、PA3は3.3 V側10 kΩ NTC（R25=10 kΩ、B=3380 K）・GND側10 kΩ固定抵抗として計算する。

PA3はNTCが電源側にあるため、`Rntc = 10 kΩ × (3.3 V - Vadc) / Vadc`としてからB定数式で温度へ変換する。ADC端子電圧が0.01 V以下または3.29 V以上の場合は温度を無効とする。IPROPI電流は非負の検出電流であり、PWM状態によっては巻線電流を観測できない期間があるため、符号付き相電流や高速保護値とはみなさない。

50 ms周期UART診断に`physical bat_mV=... cur_mA=... temp_cdeg=... valid=0x..`を追加した。単位はそれぞれmV、mA、0.01 ℃で、validはCAN statusと同じbit 1=電圧、bit 2=電流、bit 3=温度を使用する。従来のADC raw値も併記する。CAN base+2/base+3のfloat32物理量も同じ換算式を使用する。B定数式の`logf()`を含む物理量換算は1 kHz割り込み内では行わず、main側で10サンプル平均の更新またはADC有効状態の変化を検出したときだけ実行する。

## ADCを通常DMA動作へ復帰（2026-09-09）

VREF+接続後にADCが正常動作したため、原因切り分け用の起動時ポーリング変換、内部VREFINT測定、Orion比較測定と診断UART出力を削除した。起動時は`MX_ADC1_Init()`でキャリブレーションした後、`adcStartDma()`を1回呼び、PA0/PA1/PA3の3チャネルを連続スキャン・Circular DMAで取得する通常経路のみとした。1 kHz側ではDMA転送完了フラグとADC/DMA動作状態を確認して値を消費する。

今回、前回の切り分けで設定したADCクロック10.5 MHzと640.5 cycleのサンプリング時間は維持した。ADC換算定数と温度換算式は変更していない。

## Orion設定比較とVREF+の確認（2026-09-09）

参照先`C:/Users/hiroyuki/STM32CubeIDE/workspace_1.17.0/G474_Orion_main`を読み取り確認した。ADC1/3/5は同期PCLK/4、640.5 cycle、単一チャネル、連続変換、DMA、4回オーバーサンプリング・2 bit右シフト。mainでDMA開始が確認できるのはADC5（PA9/IN2）で、ADC1はPB0/IN15へ割り当てられている。SYSCLKは170 MHz、HALパッケージはG4 V1.6.1。VREFBUFを有効にする独自初期化はなかった。参照プロジェクト自体は変更していない。

現在の起動診断に同期PCLK/4・4回平均の比較プロファイルを追加した。こちらはSYSCLK168 MHzのためADC42 MHzとなる。単一チャネル・ポーリング・キャリブレーションありで比較し、参照側の連続DMAと完全同一の試験ではない。低速側と比較側を順に読み、通常運転は10.5 MHz・3チャネルDMAへ戻す。実機で両プロファイルともPA0/PA3/VREFINTが平均・最小・最大すべて4095。PA1平均は低速3839、比較3711だった。HALエラーなしで診断完了。Debug/Releaseビルドと書き込み検証成功、最終READY・モーター無効、キャリブレーションFlash領域保持を確認。

最新比較FWのSHA256は`FA7EC2EAE1D400654BD642222B3A4DA9A3F20CD6D60C2828E5DF24F3A4169344`（`log/20260908_adc_diagnosis/orion_compare.elf`）。このELFでは低速結果`0x200000A8`、比較結果`0x200000EC`に各68 byteを保持する。取得ログは同フォルダの`orion_programmer.log`と`orion_measurement.log`（UTF-8）。

ユーザーからVREF+未接続の可能性が提示された。STM32G474の独立VREF+端子を持つパッケージでは、VDDAから給電される内部VREFBUFを使い2.048/2.5/2.9 Vの基準を生成できる。ただしVDDAそのものをソフトウェアでVREF+へ直結する機能ではない。VREFINTはADCで測定する内部チャネルで、ADC基準電圧の供給源として選ぶものではない。

VREFBUF使用時もVREF+端子のデカップリングが必要で、データシート電源図ではVREF+–VSSAへ100 nFと1 µFを示す。外部3.3 V等へ接続したまま内部バッファを駆動しない。3.3 Vフルスケールを維持する場合は外部でVREF+をVDDAへ接続する構成を検討する。内部2.5/2.9 Vへ変更する場合はADC換算基準とDAC換算基準を合わせて変更する必要がある。DAC1_OUT1のモーター電流制限VREFもADCと同じVREF+の影響を受けるため、VREF+不成立はADC飽和とモーター不動の共通原因候補となるが、現時点で未確認。

仕様根拠: [ST AN5690](https://www.st.com/resource/en/application_note/an5690-how-to-use-vrefbuf-peripheral-on-stm32-mcus-and-mpus-stmicroelectronics.pdf)、[STM32G474データシート](https://www.st.com/resource/en/datasheet/stm32g474re.pdf)。内部VREFBUFの有効化はまだ行っていない。

## ADC低速設定・DMAなしの実機切り分け（2026-09-08）

PA0実測約2.2 Vに対しADCが4095となる報告を受け、ADC1を同期42 MHzからSYSCLK/16の非同期10.5 MHzへ変更し、全外部チャネルのサンプル時間を47.5から640.5 cycleへ延長した。CubeMX設定にも反映した。12 bit・右詰め・シングルエンド・キャリブレーションありを維持する。通常の3チャネルDMAでは約187 µs/一巡となり、1 ms側の更新確認に余裕がある。

DMA開始前に`adcRunStartupDiagnostics()`を実行する。スキャン・連続変換・DMAを無効にし、PA0/IN1、PA1/IN2、PA3/IN4、内部VREFINTを1チャネルずつソフトウェア開始・ポーリング・DR直接取得で読む。チャネル切替後1 ms待機し、最初の1回を捨てた16回の平均・最小・最大をUARTおよび`adc_startup_diagnostics`に保存する。その後、低速設定の通常3チャネルDMAへ戻る。ポーリング待ちは起動時のみで、1 kHz制御には追加しない。

Debug/Releaseビルド成功後、ST-LINK `002D00373033510635393935`の実機へ診断付きDebugを転送・照合・リセットした。先頭128 KiBのFlashを事前保存し、書き込みELFから`.ma732_calibration`を除外して末尾キャリブレーション領域を保護した。書き込み後もキャリブレーション領域2 KiBが保存前と完全一致した。RAMの診断結果をHot PlugのSWDで読み出し、次を確認した。

| 測定 | 16回平均 | 最小 | 最大 |
|---|---:|---:|---:|
| PA0 | 4095 | 4095 | 4095 |
| PA1 | 3583 | 0 | 4095 |
| PA3 | 4095 | 4095 | 4095 |
| 内部VREFINT | 4095 | 4095 | 4095 |

全4チャネルのポーリングは成功しHALエラー=0、キャリブレーション係数=56、工場VREFINTキャリブレーション値=1657だった。通常DMA値もPA0=4095/PA1=4064/PA3=4095の取得例となった。ADC12 CCR=0x005C0000、SMPR1=0x000071F8、SMPR2=0x07000000で低速・長時間サンプルとVREFINT有効を確認した。PA0/PA1/PA3はGPIOアナログ、差動設定DIFSEL=0。最終確認でREADY、motor_enabled=0。

低速化・サンプル時間延長・DMAを外した直接取得でもPA0は改善せず、内部VREFINTも飽和する。したがってDMA転送やPA0外部信号だけの問題では説明できない。VREF+=3.3 VならPA0約2.2 Vは約2730、VREFINTは工場キャリブレーション値から約1506になる見込み。基準電圧・アナログ電源・アナログGNDの実測が次の確認事項であり、現段階でハードウェア故障や具体的配線不良とは断定しない。

実機VREFBUF CSR=0x2（ENVR=0、HIZ=1）で、内部バッファからVREF+へ電圧を供給していない。外部基準の接続が必要な構成だが、配線不明のまま内部VREFBUFを有効化すると外部電源と競合し得るため、VREF+実測を先に確認する。ST-LINK表示3.27 VはADC基準電圧の測定ではない。ADCのVREF+と、DAC/PA4で設定するDRV8231AのVREFは別の信号である。

測定ログとFWハッシュはADC診断記録。設定判断の参考はSTの[AN5346](https://www.st.com/resource/en/application_note/an5346-stm32g4-adc-use-tips-and-recommendations-stmicroelectronics.pdf)と[STM32G474データシート](https://www.st.com/resource/en/datasheet/stm32g474cb.pdf)。

## GUI操作時のTIM4微小変動の調査（2026-09-08）

ユーザー提供ログでは20,950～21,150 msで`state=3`を維持、`seq`と`can_rx`が1118→1131へ増加し、`duty_pm`は+140→+81へ変化した。TIM4は-4固定、MA732は65535固定、ADCは3入力とも4095だった。この区間ではGUI指令受信・採用とPWM設定値更新までは成立しており、100 ms通信断による停止は見られない。ただし正負の上下限を適用した証拠ではなく、提示区間の指令は正方向約14%および約8.1%である。

`duty_pm`はPWM設定を記録したソフトウェア変数由来で、端子波形を検証していない。`ma_valid=1`はMCU側SPI転送が完了したことを表し、MA732の接続や応答値の健全性までは保証しない。65535は角度値として可能だが、固定0xFFFFはMISOがHighのままでも得られる。`adc_valid=1`もDMA更新等の検査結果であり、全入力4095というフルスケール値が正常なセンサー測定であるとは判定しない。

次の確認対象はモーター主電源、センサー電源・共通GND・接続、実際のPA4/VREFとPB8/PB9 PWM、モーターの実動作とPB6/PB7 A/B相。現時点で電源不足・配線不良・FWの端子出力不成立のどれかを断定する根拠はない。COM167は今回もアクセス拒否で、独自の追加受信はできていない。

VREFの訂正: 現行`Core/Inc/dac.h`は`DRV8231_VREF_DEFAULT_MV=3300`であり、RUN時の設定は3.3 V相当（DACコード4095）。従来文書や前回説明の既定2.0 Vは古い記述だった。実端子電圧は未測定である。CAN移行前`f928779`と比較するとDAC実装・既定値およびTIM4/TIM8の初期化設定は同じで、主なTIM変更はRUN時のみPWM書き込みを許可する処理と積算読み取り時の割り込み保護である。

## GUI dutyからTIM4計測までの反映経路（2026-09-08再確認）

現在の操作はPWM dutyの直接指定であり、指定角度・指定TIM4カウントで止める位置制御や速度一定制御は行わない。経路は`Script/can_check.py`のスライダ → Worker要求キュー → 10 ms周期のCAN指令 → FDCAN受信割り込み → RX FIFO → `canControlTick()` → `motorPwmSetDutyPermille()` → TIM8 CCR2/CCR3 → DRV8231Aとモーター → A/B相 → TIM4 → 角度・速度フィードバックである。

| 段階 | 操作範囲・周期・観測点 |
|---|---|
| GUI | 既定±0.4（±40%）、刻み0.001（0.1ポイント）。`--limit 0.8`まで指定可能。スライダ変更は最大20回/秒で即時反映 |
| 運転開始 | 事前許可なし。手動スライダーの押下・ドラッグ、角度初期化、角度指令のいずれも最初の非ゼロdutyを直接送信・適用 |
| PC送信 | USB-CAN（確認時COM175）、CDC 1 Mbps、Classic CAN 1 Mbps。node 0はID 0x400、float32 duty + uint16 sequence + 旧enable欄 + version。送信中は同じdutyでも10 msごとにsequenceを更新 |
| FW適用 | 次の1 ms処理で受信状態・旧enable欄・sequence新旧によらず適用。±0.8制限、permilleへ四捨五入 |
| PWM | TIM8は80 kHz、周期2100 count。+0.2はCCR2=420/CCR3=0、-0.2はCCR2=0/CCR3=420、+0.05はCCR2=105。ゼロはcoast。RUNでVREF既定2.0 V |
| TIM4 | PB6/PB7のA/B相を16 bitで計数し、差分を32 bit積算。1 msごとの計測。起動位置が0で、停止・再許可では原点を再設定しない |
| 表示 | 相対角度=-count×2π/387286、速度は5 ms差分。CAN角度・速度は2 ms周期、状態・実dutyは10 ms周期、GUI描画は50 ms周期。整数TIM4 countとcan_rxはCOM167の50 ms周期UARTログにのみ存在し、GUI/CANには直接の欄がない |

例として+20%はPWM比較値420を指示するが、TIM4を420 count進める意味ではない。何count動くか、最低何%から始動するか、反応まで何msかは電源・負荷・摩擦・電流制限・機構に依存し、ソースだけでは確定できない。GUI入力刻み0.001はPWM周期約2 countに相当し、機構位置の分解能を保証しない。

遅延の設定上の内訳は、手動適用後に次のPC送信まで約0～10 ms、FW処理待ち約0～1 ms。即時ドラッグではGUI更新待ち約0～50 msが加わる。USB/SLCAN・CAN仲裁・送信応答待ち・OSスケジューリング・機械応答は別に加算されるため、これらは実測遅延や最悪時間の保証ではない。GUIの表示も50 ms周期である。

切り分けは、UARTの`can_rx`増加 → `state=3`・`seq`更新 → `duty_pm`変化 → `enc tim4`変化 → GUI相対角度変化の順に見る。受信数が増えても指令採用とは限らず、実duty表示もPWM設定値の読み戻しであり電気出力の実測ではない。RUN中の正常周期送信では`can_rx`はおよそ100件/秒増える。READYで接続しただけなら指令は送らず増えない。

PC状態受信100 ms途絶、画面更新250 ms途絶、アダプタ応答50 ms途絶等で送信停止処理となり、FWも最終有効指令から100 msで停止する。COMM_LOSTは次の有効duty指令で直接復帰する。通常CANモードの角度ソフトリミットはない。

再確認ではPythonの4テストとCのホストテストが成功。これらはプロトコルと制御状態を確認するもので、TIM8・TIM4・モーターの実動作はスタブのため検証しない。COM167は列挙されたがオープンがアクセス拒否となり、今回UARTの実受信は確認できなかった。ポート使用中などが考えられるが原因は未確定。今回FW書き込みとモーター指令送信は行っていない。

## UARTログ復旧（2026-09-08）

周期ログの`can_rx`は、起動後に`canReceive()`が成功したClassic CANデータフレーム（DLC=8）の累積数（uint32、最大値の次は0）である。duty・versionなどの指令内容不正、重複sequence、ソフトウェアFIFO満杯による破棄も数え、停止・再許可ではリセットしない。ハードウェアフィルタで除外された他ノード宛てフレーム、DLC不一致など`canReceive()`が拒否したフレーム、HW FIFOで失われたフレームは数えない。適用済み指令番号`seq`と併せて、受信停止と指令拒否を切り分ける。

CAN移行時に削除された起動メッセージと50 ms周期のUARTログを復旧した。USART1はCOM167・2,000,000 bps・8N1・フロー制御なしで受信する。起動時に`G474_SWCLDvier boot`、READY移行後に`can_mode,ready,duty=0,uart_baud=2000000,log_ms=50`を出力する。

mainループから`canControlProcess()`に続けて`canControlPrintDiagnostics()`を呼ぶ。周期ログは時刻、CAN状態、status、適用sequence、TIM4 count、起動位置基準角度[mrad]、角速度[mrad/s]、実PWM duty[permille]、MA732 rawと有効性、ADC生値3種と更新有効性を出力する。`status`は1 kHz側の状態スナップショットで、CAN送信時に追加する電圧・電流・温度・MA732の有効bitは含まない。`adc_valid`はADC更新の有効性であり、物理量換算定数の設定済みを意味しない。MA732は既存のCAN計測キャッシュを利用し、UART用の追加SPI転送は行わない。

CAN未接続・Bus-off・送信待ちでもUART周期ログを継続する。`p()`の整形・同期送信は割り込み許可状態のmain側で行い、1 kHz処理には追加しない。2 Mbpsでは256 byteの送信に約1.28 msかかり、実際のmain処理時間は整形・割り込み負荷にも依存する。既存`uartWrite()`の異常時タイムアウトは20 msである。

CAN duty制御、起動時出力ゼロ、通信監視は維持する。旧PD制御・ホーミング・UARTによるモーター操作やキャリブレーションは復旧対象に含めない。以下のUART無出力調査は復旧前の記録として残す。

## COM167のUART無出力の切り分け（2026-09-08）

- COM167はSTMicroelectronics STLink Virtual COM Portとして認識され、2,000,000 bps・8N1・フロー制御なしでオープンに成功した。DTR/RTSは無効、送信なしで10秒間バイト単位に受信し、結果は0 byteだった。改行待ちによる表示欠落ではない。
- USART1の初期化は現在も`main.c`から呼ばれ、PA9=TX、PA10=RX、AF7、2 Mbpsの設定が残る。一方、現在のmainループは`canControlProcess()`のみを呼び、通常起動・周期処理にUART送信もUARTコマンド受信もない。
- コミット`5c91729`（CAN経由操作に変更）で、`G474_SWCLDvier boot`、通常モード案内、50 ms周期のエンコーダー／ADCログとUART操作経路が削除された。`p()`呼び出しが残るキャリブレーションモジュールにも、現行mainから到達しない。
- ローカルのDebug/Release ELFを`arm-none-eabi-nm`で確認し、`MX_USART1_UART_Init`は存在するが、`p`、`uartWrite`、`HAL_UART_Transmit`、`uartReadByte`、`motorCalibrationProcess`は含まれていなかった。未参照関数はリンク時に除去されている。
- 以上から、現行ソース／ローカルELFではUART無出力はCAN移行に伴うログ出力経路の削除で説明できる。実機FlashとローカルELFの一致や、PA9からPCまでの物理伝送の健全性は未確認であり、ポートを開けたことだけで配線正常とは断定しない。今回、FW変更・書き込み・リセット・モーター操作は行っていない。

## 全体構成の確認（2026-09-08）

現在の作業ツリーは、STM32G474CBT6（Cortex-M4F、168 MHz）でDRV8231Aを駆動するCAN duty制御ファームウェアである。C11とSTM32Cube HALを使用し、RTOSを介さず、割り込みとmainループで処理を分担する。上位装置から物理PWM比率を受け取り、モーター側エンコーダーから求めた相対角度・角速度と各センサーの情報を返す。

| 主なファイル | 現在の責務 |
|---|---|
| `Core/Src/main.c` | クロック・周辺機器・CAN・ADC DMA・PWM・エンコーダーを初期化し、READYへ移行。mainループで`canControlProcess()`を実行 |
| `Core/Src/stm32g4xx_it.c` | SysTickから1 msごとに`canControlTick()`を実行。FDCANとDMAの割り込みをHALへ渡す |
| `Core/Src/can_control.c` | 状態遷移、指令FIFO、duty制限、通信監視、計測集約、フィードバック送信 |
| `Core/Src/can_protocol.c` | 8 byte指令の形式・数値検証とsequenceの新旧判定 |
| `Core/Src/tim.c` / `dac.c` | TIM8の80 kHz PWM、TIM4のA/B相カウント積算、DACによるVREF設定 |
| `Core/Src/adc.c` / `spi.c` | 電圧・電流・温度のADC DMA取得、MA732のSPI読み出し |
| `Script/can_check.py` / `tests/` | PC側SLCAN操作GUI、CAN制御とPC側プロトコルのホストテスト |

実行経路は「CAN受信割り込み → RX FIFO → 1 kHz処理 → PWM出力」である。1 kHz処理で通信停止条件、相対角度・角速度、ADC更新も確認する。main側ではMA732を5 ms周期で取得し、物理量への換算とCAN送信を行う。ADCの高頻度HT/TC割り込みを止め、1 kHz側で更新フラグを確認する構成になっている。

起動はREADY（PWM=0、VREF=0）で待機し、最初の有効なduty指令でRUNへ移って±80%へ制限した値を直接適用する。旧enable欄とsequence新旧は適用条件にしない。通信異常後も次の有効指令で直接復帰する。主角度はTIM4の起動位置基準で、MA732の単回転絶対角とは別の値である。

`motor_control.c`と`startup_sequence.c`はCANから使うためCMakeビルド対象。`motor_calibration.c`はソース登録されているが、mainからキャリブレーション処理への入口はない。RTTとMA732補正は初期化されるものの、現在のCAN用MA732計測はraw値を使用する。現在の指令と状態遷移は`can_control.md`を参照する。

ビルドはCMake + Ninja + Arm GCCで、Debugは`-O0`、Releaseは`-Os`。リンカはアプリ用Flashを126 KiBとし、末尾2 KiBをMA732キャリブレーションデータに予約する。速度上限や1 kHz処理の最悪実行時間はビルド成功だけでは確認できないため、実機での計測が必要になる。

今回の確認ではDebug/Releaseのビルドコマンドが成功（既存成果物は更新不要）、CのCAN制御ホストテストとPythonの4テストが成功した。ファームウェアのソース変更・実機への書き込み・実機動作試験は行っていない。ADC換算定数は未設定であり、電圧・電流・温度の物理値は現状NaNとなる。通常CANモードに角度ソフトリミットや物理量ベースの過電圧・過温度保護は実装されていない。

PCからの簡易動作チェックは[Python CANチェックツール](can_check.md)を参照する。`python Script/can_check.py --port COM175`でGUIを起動すると指定COMへ自動接続し、SLCAN受信開始、duty、電流リミット、角度初期化、角度指令を同じ画面から操作できる。PC側duty初期上限は±40%。接続時は電流リミット0.90 Aだけを自動設定し、モーター動作は開始しない。

本プロジェクトの文書は、目的別に次の3種類へ分ける。

- [実装仕様](implementation_spec.md): 現在のハードウェア構成、制御仕様、公開APIを記載する。
- [デバッグ手順・メモ](debug_guide.md): ビルド、書き込み、接続確認、ログ取得、調査時の注意点を記載する。
- [作業ログ](work_log.md): 実施した変更や調査結果を時系列で記録する。

関連する既存資産の移植調査は、作業ログに分類する。

- [Orion_F303_BLDC流用調査](orion_f303_bldc_reuse.md)

現在の通常運転は[CAN制御仕様](can_control.md)を参照する。Classic CAN 1 Mbps、標準ID、float32 little-endianでduty、角度初期化、角度目標を指令し、角度・角速度・電圧・電流・温度・制御状態を返す。RX 32件/TX 16件のソフトウェアFIFOを実装し、100 ms通信断・RXあふれ・Bus-offで停止する。SW1による旧目標切替は使用しない。[当初の仕様案](can_control_proposal.md)は検討記録として残す。

CAN dutyは±1.0を受け付け、物理PWM±80%に制限する。duty直接指令には最低出力オフセットやデッドバンドを付けない。FW角度PDの正規化出力は物理PWM±40%に対応する。電圧分圧比・電流検出抵抗・NTC定数は`Core/Inc/can_measurement_config.h`に設定する。無効な換算値はNaNとvalid=0を返し、ADC生値は別フレームで送信する。

新しい情報を追加するときは、将来も維持すべき現在仕様を「実装仕様」、再現可能な操作や障害解析情報を「デバッグ手順・メモ」、変更の経緯を「作業ログ」に記載する。

## 現在の重要な起動仕様

DRV8231AのVREF接続はPA4/DAC1_OUT1。DAC初期化時は0 Vで無効化し、`motorEnable()`で保持中の電流制限VREFを出力する。VREFは0～3300 mVの範囲で変更でき、GUI接続時は0.90 A相当の1350 mVを設定する。

LQFP48のPG10-NRSTはオプションバイト`NRST_MODE=0x3`の双方向リセットとして使用する。PG10はGPIOやSW2には割り当てず、スイッチ入力はPC15のSW1のみとする。

MCU起動時はPWM=0・VREF=0のREADYで待機し、自動では機構端探索を行わない。GUIの角度初期化指令で探索を開始し、機構端から380°戻った位置を中立点0°とする。初期化前でもCAN duty指令は直接適用する。初期化後は±380°のCAN角度指令を受け付け、角度指令がなくduty指令があればduty動作へ切り替える。

ギアヘッド比は36:1、外部ギアはモーター側14歯・出力側37歯（37:14）で、公称出力軸1回転は約389,705 countとなる。実機のTIM4/MA732同期計測では387,286 count/回転だったため、通常角度制御とスタートアップには実測値を使用する。

ホーミング無効化前の確定ギア構成での実機確認では、機構端探索と542,200 countの中心復帰が成功した。スタートアップ後の±180度間TIM4差は387,778 countで設定値比+0.127%、MA732 raw循環差は約0.99度となり、回転方向と移動量が正常であることを確認した。

現在のFWはCAN dutyを±80%に制限して直接適用し、FW角度PDは±40%に制限する。100 ms通信断・FIFOあふれ・Bus-off時の停止を維持する。
