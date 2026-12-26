> **旧1ステアの参考記録・現行手順として使用しない。** 現在の正は[2ステア仕様](../../overview.md)。

# 実装仕様

> 動作確認フェーズの保存記録。旧仕様を含むため、今後の設計基準は[FW目標仕様](../single_axis/fw_spec.md)を参照する。整理日: 2026-09-11。

> 本書は動作確認フェーズの実装記録で、旧経路の説明も含む。2026-09-11以降のFW整理の基準は[FW目標仕様](../single_axis/fw_spec.md)とする。新しい要求が現行コードに反映済みとは扱わない。温度センサーは現在未接続であり、以下の換算実装は過熱保護の成立を示さない。

## CAN制御の現在仕様（2026-09-10）

起動直後はREADY、PWM=0、VREF=0で待機する。角度初期化は自動実行せず、GUIからCAN base+8指令を受けた場合だけFW側で非同期実行する。初期化前・初期化中・初期化後のいずれでもduty指令を直接適用でき、duty指令は初期化・角度制御より優先する。初期化完了後はCAN base+9の±380°目標をFW側1 kHz PDで制御する。

通信、状態遷移、指令優先順位は[CAN制御仕様](can_control.md)を正とする。`can_control.c`が1 kHz制御、100 ms通信監視、RX 32件/TX 16件のFIFOを管理する。SW1/UART `t`による旧目標角度トグルと自動起動シーケンスは使用しない。以下のキャリブレーションモード記述は保守用の旧経路であり、現在のCAN通常運転からは開始しない。

## プロジェクト構成

- 対象MCU: STM32G474CBT6（Arm Cortex-M4F）
- システムクロック: 168 MHz
- HAL: STM32Cube FW_G4 V1.6.3
- ビルド: CMake + Ninja + GNU Tools for STM32
- ビルド構成: Debug / Release
- CubeMX生成コードは `Core`、HAL/CMSISは `Drivers` に配置する。
- ユーザー追加ソースはルートの `CMakeLists.txt` に登録する。CubeMX再生成対象の `cmake/stm32cubemx/CMakeLists.txt` は直接編集しない。

## 周辺機能とピン

- ADC1: PA0/ADC1_IN1（バッテリー電圧）、PA3/ADC1_IN4（モーター温度）
- ADC2: PA1/ADC2_IN2（モーター電流、TIM8 TRGO2同期）
- FDCAN1: PA11/PA12、Classic CAN、1 Mbps
- SPI1: PA5/PA6/PA7、16 bit、Mode 3、約10.5 Mbps。PB0をMA732のNSSに使用する。
- TIM4: PB6/PB7、A/B相エンコーダ入力
- TIM8: PB8/PB9、PWM CH2/CH3。内部CH4をADC2トリガに使用する。
- USART1: PA9/PA10、2 Mbps
- DAC1: PA4/DAC1_OUT1（DRV8231A VREF、電流制限設定）。0 VおよびVDDA近傍までの範囲を使用するためDAC出力バッファは無効とする。
- GPIO出力: PC13/PC14（LED）
- PA2: 未使用
- GPIO入力: PC15（SW1、Low active）
- NRST: PG10-NRST。オプションバイト`NRST_MODE=0x3`の双方向リセットとして使用し、GPIOには割り当てない。

## ADC

- ADC1はIN1、IN4をRank 1/2で連続変換し、DMA1 Channel 1 circularで電圧・温度を更新する。
- ADC2はIN2を単一変換し、TIM8 TRGO2 risingで起動する。ADC hardware oversamplingは64回、右6 bit shift、multi-trigger、DMA1 Channel 2 circularとする。
- ADC1/2は非同期42 MHz（SYSCLK/4）、12 bit、シングルエンドで、初期化時にキャリブレーションする。ADC2サンプリング時間は12.5 cycleとする。
- TIM8 CH4はPWM2とし、dutyに応じてslow-decay区間中央へCCR4を更新してADC2を起動する。通常範囲では`CCR4=duty+(2100-duty)/2`、inactive区間が336 count未満の場合は`CCR4=duty/2`とする。CH4はGPIO出力しない。
- 初期化後に`adcStartDma()`を一度呼ぶ。`adcReadInputs()`は両DMAバッファの現在値をコピーし、`adcPollFreshInputs()`は電圧・電流・温度別の更新bitを返す。

## 基本I/O API

- `p()` / `uartWrite()`: USART1への同期送信。`p()`の内部バッファは384 byte。制御周期の高速経路では使用しない。
- `canStart()` / `canSend()` / `canSendStd()` / `canReceive()` / `canRxPending()`: Classic CANの開始、送受信、受信数確認。最大データ長は8 byteで、受信はRX FIFO0をポーリングする。
- `setLedRed()` / `setLedGreen()`: PC13/PC14のLEDを駆動する。
- `isPushedSW1()`: PC15のSW1状態を返す。
- `drv8231SetCurrentLimitVrefMv()` / `drv8231GetCurrentLimitVrefMv()`: DRV8231Aの電流制限用VREF設定値を0～3300 mVで設定・取得する。上限超過値は3300 mVへ飽和する。
- `motorEnable()` / `motorDisable()` / `motorIsEnabled()`: PA4/DAC1_OUT1のVREF出力でモータードライバの有効状態を制御・取得する。Disable時は0 V、Enable時は保持しているVREF設定値を出力する。起動時はDisable、起動後の既定設定値は3300 mVとする。
- DACコードはVDDA=3300 mVを基準に換算する。実際のVREF電圧と電流制限精度はVDDA、DAC誤差、PA4の外部負荷に依存する。
- DRV8231Aの電流トリップ値は `ITRIP × 1500 µA/A = VREF / RIPROPI` で決まる。実電流値への換算には基板上のRIPROPI抵抗値を使用する。
- `adcReadInputs()`: バッテリー電圧、モーター電流、モーター温度のADC値を返す。

## モーターPWMとエンコーダ

- TIM8クロック168 MHz、ARR=2099で80 kHz PWMとする。出力極性はLow active。
- `motorPwmSetDuty()`は`-2100..+2100`の符号付き指令を扱う。交換後のモーター回転方向に合わせ、正値はCH2=PWM/CH3=0、負値はCH2=0/CH3=PWMとする。角度計算およびPD演算の符号は反転しない。
- `motorPwmSetDutyPermille()`は`-1000..+1000`の符号付きpermilleを扱う。
- `motorPwmSetDutyNormalized()`は`-1.0f..+1.0f`を受け、`-400..+400` permilleへ変換する。角度制御出力上限はPWMフルスケールの±40%である。
- `motorPwmCoast()`はCH2/CH3を0、`motorPwmBrake()`はCH2/CH3を100%にする。
- TIM4は`TIM_ENCODERMODE_TI12`でA/B相をカウントする。CubeMX再生成後も設定を確認する。
- `motorEncoderGetCount()`は16 bitカウンタ差分を積算した32 bit拡張値を返す。
- `motorEncoderGetDelta()`は前回呼び出しからの差分を返す。呼び出し間隔内の移動量は32767 count未満とする。

## CAN指令による機構端探索

- CAN base+8の角度初期化指令で`startupSequenceStart()`を呼び、SysTickから`startupSequenceTick()`を1 ms周期で実行する。MCU起動だけでは開始しない。
- 現在の出力制限に相当する+200 permilleで一方向へ回し、モーター側エンコーダーが100 ms当たり500 count以下となる状態を3回連続で検出したら機構端と判定する。起動直後500 msは判定しない。
- 初期位置が反対側の機構端でも到達できるよう、探索上限は外部ギア14:37構成でMA732により実測した387,286 count/回転の3倍、1,161,858 countとする。
- 3回転以内に機構端を検出できない場合はPWMをcoast停止してモータードライバをDisableし、赤LED点灯の起動異常状態へ移行する。`motorControlInit()`および`motorControlStart()`は実行せず、リセットされるまで通常制御を開始しない。
- 機構端検出後はエンコーダーを一度0にし、反対方向へ408,802 count、380°移動して中立点とする。停止後にエンコーダーを再度0へ設定する。
- 中心復帰が10秒以内に完了しない場合もPWMを停止してモータードライバをDisableし、通常制御を開始しない。

## ステアリング角度制御

- `motor_control.c`はSysTickの1 ms割り込みから呼ばれる1 kHz角度PD制御モジュールである。
- 割り込み内ではエンコーダ読み出し、PD演算、PWM更新のみを行う。
- 目標角度はCAN base+9で指定し、範囲は中立点基準±380°とする。角度未初期化時は角度指令を拒否する。
- 外部ギア変更前のMA732補正LUTは、変更後の±180度試験で補正後角度差約18.7度となったため無効化する。Flash version 2を要求し、現在格納されているversion 1 LUTは適用せずraw角度を使用する。新ギア構成で再キャリブレーション後にversion 2 LUTへ更新する。
- 公称構成はエンコーダ1024 pprの4逓倍、ギアヘッド比36、外部ギア比37:14（約2.642857:1）で、公称約389,705 count/回転となる。変更後実機のTIM4/MA732同期計測では実効値387,286 count/出力軸回転だったため、角度制御には実効値を使用する。
- 外部ギアで方向が反転するため、角度は`count * -2pi / 387286`で算出する。
- ゲインはKp=10.0、Ki=0.0、Kd=0.05。I項は計算しない。
- 角度制御出力は-1.0～+1.0で表し、絶対値1.0を物理PWMの40%とする。制御上限は`MOTOR_PWM_CONTROL_LIMIT_NORMALIZED`の0.4である。
- 正規化指令の絶対値が0.02以下ならPWMを0とする。0.02を超えた範囲は始動オフセット0.40から1.0へ線形変換するため、物理PWM 16%から40%に対応する。
- 直接permille指定を含むハードウェア保護上限は`MOTOR_PWM_HARD_LIMIT_NORMALIZED`の0.8、±800 permille（±80%）とする。通常角度制御の上限とは分離する。
- 始動オフセットは角度制御上限比0.40を維持し、物理PWM 16%とする。
- 起動時機構端探索・中心復帰は±200 permille（±20%）、キャリブレーションモードは最大±200 permille（±20%）を直接指定する。
- 正規化制御出力は`motorPwmSetDutyNormalized()`へ渡し、実PWM出力を常に±400 permille（±40%）以内に制限する。
- UART診断は制御モード、初期化完了、目標角度を併記する。

## MA732 SPIエンコーダ

- SPI1は16 bit、Mode 3、NSS手動制御で使用する。PB0はアイドルHigh、転送中Lowとする。
- 角度読み出しは16 clockで`Angle(15:0)`をMSB firstで受信する。
- `ma732Update()`は角度を読み、`ma732.raw`を更新する。
- `ma732ReadRaw()` / `ma732GetRaw()` / `ma732GetDelta()`はraw角度、最新値、wraparound考慮差分を返す。
- `ma732GetElectricalRaw()`はraw角を5461 count周期に折り返し、`ma732GetAngleRad()`は0..2π radへ変換する。
- 設定レジスタのread/writeは2つの16 bitフレームを使い、write後のreadbackまで20 ms待つ。
- SPIデータレジスタを直接操作するため、`HAL_SPI_Init()`後にSPIを有効化しておく。

## モーター・MA732キャリブレーションモード

- 通常モード中にUSART1またはRTTへ`c`を送信するとキャリブレーションモードへ入る。ボタン操作ではキャリブレーションモードへ移行しない。
- キャリブレーションモードへ入ると角度PD制御を停止し、PWMをcoastにした停止状態から開始する。
- SW1で回転/停止を切り替える。停止中の方向切り替えはUART/RTTの`d`コマンドを使用する。
- UARTコマンドは`f`（正転開始）、`r`（逆転開始）、`s`（停止）、`d`（停止中の方向切替）、`h`または`?`（ヘルプ）とする。
- MA732設定確認・調整コマンドは`p`（BCT/ETX/ETY/MGH/MGL表示）、`x`（X軸trim）、`y`（Y軸trim）、`n`（trim無効）、`bNNN`（BCTを0～255で設定）とする。書き込み系コマンドは停止中だけ受け付ける。
- キャリブレーション時の固定指令は既定±160 permille（PWMフルスケールの±16%）、最大±200 permille（±20%）とする。
- 回転中は5 ms周期（200 Hz）で、TIM4取得前値、MA732 raw、TIM4取得後値、その中間値、指令、モーター電流、SPIエラー数をCSV形式で出力する。
- MA732読み出し前後のTIM4値から`enc_mid = enc_before + (enc_after - enc_before) / 2`を計算し、SPI取得時刻に近い基準カウントとする。
- キャリブレーションモードから通常制御へは復帰しない。終了時は`s`またはSW1で停止した後にリセットする。
- 実機比較ではBCT=32/68とX/Y軸trimのいずれも補正なしを安定して上回らなかったため、通常設定はBCT=0、ETX=0、ETY=0とする。

## MA732角度LUT補正

- 外部ギア先のMA732に生じる周期角度誤差を、`ma732_correction.c`の256点・符号付き16 bit LUTで補正する。
- LUTはモーター側TIM4エンコーダーを正として、始動直後の1回転を除外したCW 10回転とCCW 10回転を各角度で平均し、両方向を等重みで合成した値である。
- MA732 rawの上位8 bitをLUT index、下位8 bitを補間率として、隣接2点を固定小数点線形補間する。実行時に浮動小数点演算、除算、探索処理は行わない。
- `ma732.raw`と`ma732GetRaw()`は診断用の未補正値を保持する。`ma732.corrected_raw`と`ma732GetCorrectedRaw()`は補正値を返す。
- 電気角`ma732.electrical_raw`および`ma732GetAngleRad()`は補正後rawから計算する。
- キャリブレーションCSV末尾に`ma732_corrected_raw`を追加し、未補正値との同時計測を可能にする。
- 可動範囲制限下ではUART `l`で自動往復キャリブレーションを開始する。開始位置を0として±340,000 TIM4 count（実測約±0.87出力軸回転）で反転し、初回半ストロークを除外して正負各10全ストロークを取得する。
- 手動`f`/`r`にも開始位置基準の同じソフトリミットを適用し、到達時はcoast停止する。
- LUTはSTM32G474CBの最終Flash page、`0x0801F800..0x0801FFFF`の2 KiBを専用領域として保存する。リンカ上の通常アプリ領域は126 KiBへ縮小し、重複配置を禁止する。
- Flashキャリブレーションデータはmagic、format version、LUT点数、CRC32、エンコーダー制限、方向別ストローク数、256点LUTで構成する。起動時CRCが不正なら補正を無効化してraw値を使用する。
- 標準キャリブレーション速度は160 permille（16%）とする。停止中にUART `vNNN`とEnterを送ると20～200 permilleの範囲で試験速度を変更できる。

## RTTキャリブレーション経路

- `rtt_transport.c`はRAM上にSEGGER RTT互換control block、32 KiB Up buffer、256 byte Down bufferを持つ。ST-LINKとOpenOCDのRTT serverからアクセスする。
- Down channel 0はUARTと同じ1 byteキャリブレーションコマンドを受け付ける。通常モードで`c`、続いてキャリブレーションモードで`l`を受けることで、UARTなしで制限付きキャリブレーションを開始できる。`s`で停止する。
- Up channel 0は36 byte固定長のlittle-endianバイナリpacketを送る。packet種別はsample、start、reverse、complete、stoppedとする。
- sampleには時刻、sequence、方向、TIM4基準値、MA732 raw/補正値、指令、電流、SPIエラー、方向別ストローク数を含む。
- RTT送信は非ブロッキングとする。Up buffer不足時は制御処理を待たせずpacketを破棄する。PC側はsample sequenceの欠番から欠損数を検出する。
- RTT経由で開始した場合は200 Hz UART CSVを停止し、UART整形出力による計測負荷を避ける。状態表示とUART手動操作は維持する。
- PC収集スクリプトは`log`配下へ計測単位のセッションフォルダを作る。純粋な計測CSVと、目的・条件・FW Git状態・ELF SHA256・集計結果を含むメタ情報を別ファイルで保存する。通常ログはGit管理対象とし、設定ミスや重複など再利用価値が低いものだけをGit管理対象外の`log/low_value/`へ分離する。
