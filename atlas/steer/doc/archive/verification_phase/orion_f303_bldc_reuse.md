> **旧1ステアの参考記録・現行手順として使用しない。** 現在の正は[2ステア仕様](../../overview.md)。

# Orion_F303_BLDC 流用確認

> 動作確認フェーズの保存記録。旧仕様を含むため、今後の設計基準は[FW目標仕様](../single_axis/fw_spec.md)を参照する。整理日: 2026-09-11。

> 以下は初期立ち上げ時の調査記録で、G474の現在構成と異なる記述を含む。2026-09-11時点の用途は1モーターのステアリング制御。今回の参照対象であるエラー通知・CAN FW更新は[新しい参照記録](../../design/orion_error_update_reference.md)、今後の基準は[FW目標仕様](../single_axis/fw_spec.md)を参照する。

## 確認対象

- 現プロジェクト: `C:/Users/hiroyuki/Documents/CubeProjects/G474_SWCLDvier`
- 比較元: `C:/Users/hiroyuki/STM32CubeIDE/workspace_1.17.0/Orion_F303_BLDC`

`Orion_F303_BLDC` は、STM32F303RBTx向けの2モータBLDC制御プロジェクトである。G474側はCubeMX生成直後に近い状態のため、Orion側の実装はそのままコピーせず、周辺設定と実ハード仕様を合わせたうえで段階的に移植する。

## Orion_F303_BLDC の主要構成

- `Core/Src/main.c`: 30 kHz TIM割り込み、1 kHzメインループ、共有状態の実体定義。
- `Core/Src/foc_math.c`: SimpleFOC相当の電圧FOC数式。C実装でC++依存なし。
- `Core/Src/foc_control.c`: MT6835 raw角、ゼロ角、手動オフセット、q軸補正、位相進角からFOC電気角を作る。
- `Core/Src/foc_driver_hal.c`: TIM1/TIM8 のCCRへ三相PWM比較値を直接反映するHALブリッジ。
- `Core/Src/spi.c`: MT6835のCRC付きburst read、21bit raw角、status監視、連続異常カウント。
- `Core/Src/adc.c`: ADC injected結果の直接読み、電流/電圧/温度の換算とフィルタ。
- `Core/Src/protect.c`: 過電流、電圧異常、温度異常、過負荷、エンコーダ異常時の停止処理。
- `Core/Src/comms.c`, `Core/Src/can.c`, `Core/Src/usart.c`: CAN指令、UARTコマンド、UART DMAログ。
- `Core/Src/calibration.c`: エンコーダゼロ角キャリブレーションと速度係数キャリブレーション。
- `Core/Src/control_mode.c`: 起動、通常、キャリブレーション、フリーウィール、fault、FOC診断のモード分岐。
- `Core/Src/startup_sequence.c`: 起動時ロード、自己チェック、PWM/通信初期化。
- `Core/Src/diagnostics.c`: ランタイム診断と非回転I/Oチェック。
- `sim/`: FOC角度規約、位相進角、dqモデルを確認するPCシミュレータ。
- `Script/`: ビルド、書き込み、UART監視、シミュレータ起動用PowerShell。

## 優先度が高い流用候補

- FOC数式: `foc_math.c/h` はC実装で依存が少なく、G4へ移植しやすい。高速化済みの `focBuildSinePwmUq()` は1 kHz超の制御周期でも有用。
- MT6835 SPI処理: CRC付きburst read、statusチェック、連続異常監視は安全性に直結する。G474のSPI1ピンとCS GPIOに合わせて移植候補。
- 状態管理: `app_context.h` に共有状態を集約し、`control_mode.c` でモード分岐する構成は保守性が高い。
- 保護処理: 過電流、低電圧/過電圧、温度、エンコーダ異常、過負荷を分けた構成は流用価値が高い。
- UART DMAログ: 2 MbpsログをDMA二重バッファで出す実装は、実機調整と診断で有用。
- 診断コマンド: 非回転I/Oチェック、FOC角度状態出力、位相進角調整は立ち上げ時に役立つ。
- シミュレータ: `sim/` はG474実機投入前に角度規約、相順、位相進角を確認する用途で流用しやすい。

## 条件付きで流用するもの

- `foc_driver_hal.c`: OrionはTIM1/TIM8の各3相PWM前提。G474は現状TIM8 CH2/CH3のみなので、3相PWMを使うならCubeMX設定を先に変更する必要がある。
- `adc.c`: OrionはADC1/2/3とinjected変換前提。G474はADC1通常変換1chなので、チャンネル割り当てと変換トリガを再設計する必要がある。
- `can.c` / `comms.c`: OrionはbxCAN、G474はFDCAN。アプリ層のCAN IDやペイロード設計は流用できるが、HALドライバ呼び出しは書き換えが必要。
- `calibration.c`: MT6835、2モータ、12極対、三相PWM前提。モータ数、極対数、出力方式を確定してから移植する。
- `flash.c`: F303のFlashアドレス前提。G474のFlash容量、ページ構成、消去単位に合わせて作り直す。
- `Script/`: ビルド/書き込み/ログ監視の考え方は流用できるが、G474側はCMake + Ninja構成なのでパスと成果物名を合わせる。

## そのまま流用しにくい点

- MCU世代とHALが異なる。F303はSTM32F3 HAL、G474はSTM32G4 HAL。
- CANがbxCANからFDCANへ変わる。
- OrionのPWMはTIM1/TIM8それぞれ3相コンプリメンタリ出力だが、G474現設定はTIM8の2ch PWMのみ。
- OrionのSPI1はMode 3、G474現設定はMode 0。MT6835を使う場合はG474側をMode 3へ変更する必要がある。
- Orionは2個のMT6835をPB6/PB7 CSで選択するが、G474のPB6/PB7はTIM4エンコーダ入力に割り当て済み。
- OrionはADC injected変換と高速ISR内のレジスタ直接アクセスを前提にしている。G474現設定は通常ADCのみ。
- Orionのドキュメントにも一部文字化けがあるため、移植時はコードと `.ioc` を正として確認する。

## 移植の推奨順

1. G474側の実ハード仕様を確定する。モータ数、3相PWMの使用有無、ゲートドライバ、電流センス、エンコーダ種別、CSピン、CAN IDを先に決める。
2. CubeMXで周辺設定を合わせる。3相PWM、SPI Mode 3、FDCAN割り込み、USART TX DMA、ADC injected変換が必要かを確定する。
3. 依存の少ない順に `foc_math.c/h`、シミュレータ、状態管理、UARTログを移植する。
4. SPIエンコーダ、FOC出力、ADC、保護処理を実機ピンと周辺設定に合わせて移植する。
5. 最後にキャリブレーション、CANコマンド、Flash保存を統合する。

高速制御パスでは、Orion同様にHAL呼び出しを避け、レジスタ直接アクセスやinline関数を使う方針がよい。ただしG474はF303より周辺機能が異なるため、移植単位ごとにビルドと実機診断を分ける。
