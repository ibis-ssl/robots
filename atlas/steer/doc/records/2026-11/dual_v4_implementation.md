> **履歴記録**：本文中の「現在」・数値・未対応事項は記録当時のもの。現行の条件は [FW仕様](../../fw_spec.md)、次回の課題は [実装・検証計画](../../implementation_plan.md) を参照。

> **2ステア導入時の実装詳細・履歴**
> 本文は2026-11-11時点の記録と追補を含む。現在の操作、CAN ACK、UART、リアルタイム指令、時間制限は[現行FW仕様](../../fw_spec.md)と[操作手順](../../guides/debug_gui_cli.md)を正とする。
> 電流センスは現在、低Duty・出力変更直後・停止中も連続取得する。本文の約24%閾値と2msの出力安定待ちは撤廃済み。ADCの未取得・異常・更新停止はNAとし、低Duty等の巻線電流精度は未検証。

# DualDCMotorDriver_V4 実装仕様

> 2026-11-13時点の実装・実機到達点・保存設定・中断理由は[作業結果まとめ](dual_v4_work_summary_20261113.md)を参照。現在の走査Dutyは15%、全駆動経路の制限は0.5 A・連続3秒・30秒冷却。M0のLUTは暫定補正を保存済み、M1は未キャリブレーション。ユーザー指示により実機作業を中断中。

> 段階1: 全駆動経路に0.5 A・3秒上限と30秒冷却、起動後30秒待機、RTT op=20による明示開始許可を適用。[段階実装・試験仕様](dual_v4_staged_validation.md)を優先する。試験中の角度PIDは出力上限20%。

> 2026-11-12: SPI CSの物理軸対応をM0=PB1、M1=PB12へ変更。GUIはOpenOCDを所有し、FW書込が優先権を取ると停止・退避し、書込終了後に診断だけ再接続する。[操作・排他仕様](dual_v4_duty_debug.md)を参照。

> UART現行表示: 200 msに1行、ゼロ埋めなし。電源mVとM0/M1のABカウント・SPI raw/磁気mrad・測定電流mA・電流上限mA、区間CAN受信数を表示する。無効な測定はNA。起動/SW/LEDの個別UART行は省略。[表示項目と出力例](dual_v4_duty_debug.md)を参照。下記の固定桁・複数行は過去の仕様・試験記録。

> 2026-11-12追補: モーター・エンコーダー接続後の[Dutyデバッグ駆動](dual_v4_duty_debug.md)を追加。Release実機は出力抑止OFF版へ更新。RTT op=19は保守中の選択1軸にRAM限定のDuty/電流上限を適用し、指令途絶100 msで両軸停止する。UARTはON/OFF両ビルドで200 ms周期・固定桁表示を継続する。CAN監視時は全IDを受信カウントする。

> 2026-11-11追補: 既定ビルドは`DUAL_NO_MOTOR_TEST=ON`。LEDは実出力、モーターPWM/DACは0固定、CAN受信は200 msごとの区間数・累計数だけをUART表示する。CAN activeも拒否する。UARTはUSART3/PB10、2 Mbps/8N1。[今回のUART・LED確認手順](dual_v4_no_motor_test.md)を参照。以下の通常駆動・能動CAN仕様はOFFビルドに対するもの。

2026-11-11。現行ビルドは `Core/Dual/` の2軸アプリとV4専用ブートを使用する。旧 `Core/Src/main.c`、`can_control.c`、`maintenance.c`、`tim.c` 等の1軸処理はビルド対象外。共有するのはHAL/CMSIS、startup、syscalls/sysmem、RTT transport、キャリブレーション運動アルゴリズムである。

本書と[モーターなし実機確認手順](dual_v4_no_motor_test.md)は導入時点の記録で、現行の規定は[FW仕様](../../fw_spec.md)にまとめる。`design/dual_axis_*.md` は設計時の検討記録。ホスト検証の合格と実機の動作確認を区別する。

## 採用値と起動条件

| 項目 | 実装 |
|---|---|
| MCU / クロック | STM32G474、HSE 8 MHz（ユーザー確認）、PLL 168 MHz、APB1/2分周なし |
| 制御 | TIM6、2 kHz、固定順M0→M1。SysTickは1 ms時刻専用。PID dt=0.0005秒 |
| センサー | MA732（ユーザー確認）、SPI2 mode 3、16 bit、5.25 MHz、NCSはM0=PB1、M1=PB12 |
| PWM | 80 kHz、TIM1/15、PWM2/active high。駆動中のオフ期間は両入力Highのslow-decay、停止は両入力Low。CCR preloadを同時反映 |
| CAN | Classic 11 bit、1 Mbps、サンプル点約81%。**毎回のアプリ起動で監視専用** |
| 新規・旧形式設定時 | commissioned=0、enabled_mask=0、電流上限=0、未キャリブレーション。通常駆動禁止 |
| 動作の許可 | 明示したV3設定＋対象軸有効＋正の電流上限＋通常モード。CAN指令は別途CAN activeが必要 |
| 定数 | 各軸CPR初期値387286、Kp=5/Ki=0/Kd=0.025。実機未調整の出発値 |
| 出力・保護 | 共通PWM上限80%、角度PID出力最大20%、キャリブレーション走査15%（既存の不感帯・始動補償を継承）、29,000～30,000 rpmで加速方向を抑制 |
| 電流 | 保存形式の上限は0～2.0 Aを維持するが、実行値・新規指令・最終DAC境界は0.5 A以下に制限 |

モーター配線、ENCのCPR、減速比、正方向は後日の実機試験で確定する。encoder_direction / motor_direction / magnetic_directionは軸別設定。M1のTIM3 CH1/CH2がA/Bと逆である補正はハード層で行い、設定上の極性とは分離した。

CAN activeはRTTで当該起動中だけ明示する。量産・通常運用で起動時からCAN指令を受け付ける方針へ変更する場合は、バスID・負荷確認後に別途変更する。現在の無駆動試験用設定では再起動でCAN送信が再開しない。

## モジュールと実行場所

| ファイル | 責務 |
|---|---|
| `dual_main.c` | 起動、ISR、CAN受信FIFO32件、更新・リセット調停、種別別最新値TXスロット |
| `dual_board.c` | 固定ピン、TIM/ADC/DMA/SPI/DAC/UART/I2C、スイッチ、DWT計測 |
| `dual_output.c` | 物理PWM/DACの最終出力、no-motorの強制抑止、電流測定窓の有効性 |
| `dual_diagnostics.c` | CAN受信カウント集計、mainでのUART非ブロッキング送信、LED実出力 |
| `dual_control.c` | HAL非依存の基板状態・軸別指令/期限/PID/原点探索/rpm、キャリブレーション・保守lease |
| `dual_settings.c` | V3検証、旧offset保持、A/B保存、CRC・世代・確定語 |
| `dual_service.c` | V3 RTT診断、軸選択、キャリブレーション、候補転送・反映・保存 |
| `Boot/` | 起動直後から4本IN Low / NCS High、対象ハード/形式/CRC/ベクタ検査、CAN更新 |

割込優先度はSysTick=0、TIM6=1、FDCAN=2。制御・ハード層はDebugでも`-O2`、他のアプリ処理はDebug `-O0` / Release `-Os`。ブートは常に`-Os`。周期処理で動的メモリー確保・文字列整形・UART/I2C待ち・Flash操作を行わない。

DWTの直近・最大ISR cycleと125 µs超過回数をRTTへ公開する。周期間隔1 ms超、または通常/キャリブレーションISR自身500 µs以上で周期異常をラッチする。125 µsは受入目標であり、実測済み性能ではない。Flash保存と設定反映は両軸停止・制御タイマー停止中に行い、復帰時に時間差分の基準を再設定する。

## ADC / PWM / その他I/O

TIM1更新TRGO→TIM15 ITR0 resetでPWMを同期する。TIM1 CH4はピンなしPWM2、CCR4=252、OC4REF→TRGO2→ADC1。PWM立上がり1.5 µs後にADC1を起動し、M0電流(CH2)、M1電流(CH1)、電源(CH15)を42 MHz / 12.5-cycle sampleでスキャンする。3変換は約1.79 µs。電流2変換の終了目安は立上がりから約2.69 µs。

DMAは3値×32スキャンの循環バッファー。2 kHz側が書込中と反対の16スキャンを平均し、NDTRの半分境界を跨いだコピーは破棄する。転送停止/エラー/ADC overrun時は鮮度が失効する。平均化の窓は約200 µs、ブロック確定は5 kHz。80 kHzのCPU割込はない。

IPROPI電流は絶対値である。オン時間3 µs超（duty約24%超）、同じPWM設定が2 ms以上継続、起動後1 ms以上、新規DMA値ありの場合だけ有効にする。低duty・コースト・方向反転/出力変更直後はNaN。**可変dutyや電流制限作動中の実波形・ブランキングは未検証**。全運転領域で常時有効な電流を測れると扱わない。負荷試験でサンプル窓/ADC値と実電流を照合する。

ADC2はPA6/PA7温度入力を低速連続取得しrawのみ公開する。NTC定数未確定なので温度はNaN、過熱・持続過負荷保護は未実装。電源換算は3.3 V基準・11倍、電流換算は1.5 V/Aであり実基準電圧の誤差を含む。

DRV8231Aは最初の明示PWMでスリープ復帰する（メーカー規定tWAKE最大250 µs）。別のブレーキパルスは挿入しない。停止・例外経路は4本INをLowへ戻し、致命的例外はHAL/通信待ちを使わない。CPU停止/リセット中の波形は実測が必要。

USART3はPB10/PB11、2 Mbps、通常の周期出力なし。I2C1はPB8/PB9、約100 kHz、LP5814アドレス0x2Cだけを操作する。手動モード・DC=5（25.5 mAレンジで約0.5 mAピーク）・PWM=64で低輝度点灯を試験可能。SWはPB2/PB3/PA15の内部プルアップ、10 ms×3回以上で確定し、bit0/1/2へ公開する。SWに駆動開始機能は割り当てない。

## 状態・保護

基板mode: 0=SERVICE_REQUIRED、1=NORMAL、2=MAINTENANCE、3=FAULT、4=UPDATING。軸mode: 0=DISABLED、1=IDLE、2=DUTY、3=ANGLE、4=HOMING。

通常指令は軸ごと・種類ごとに受信時刻から100 ms未満で有効。duty優先、duty=0も100 ms優先。角度基準未確立では角度を保持するだけ。電流制限0では指令を破棄し、その間の駆動指令も受け付けず、制限復帰後の新規指令で再開する。通常の電流制限0では既存角度基準は保持する。

原点探索は軸別。未キャリブレーションでは拒否・キャリブレーション不備をラッチ。+20%で探索し、測定済み可動幅+20°/未測定760°または5秒で停止。停止検出後、磁気角の回転区間を確立し、期限内角度へ即引継ぎ可能。指令がなければ中立へ戻し、戻しは10秒で打切る。距離/時間上限は端検出より優先する。

エラー: 0=なし、1=磁気更新20 ms停止、2=CAN FIFOあふれ/bus-off、3=制御周期異常、4=原点探索失敗、5=未キャリブレーション。原因軸は0/1、基板共通原因は255。最初の原因を保持し両軸停止・制御基準無効化。他軸自身の故障を捏造しない。角度差10°/500 msの不一致停止は引き続き無効。

FAULTからも診断保守・設定変更・更新が可能。診断保守待機では故障センサーのために設定復旧経路を閉じない。キャリブレーション駆動中は磁気更新停止保護を適用する。キャリブレーション不備だけは有効なキャリブレーションの反映後に解除でき、それ以外はMCUリセットが必要。

保守は基板全体を通常運転から外し、選択1軸だけをキャリブレーションする。500 ms lease・RTT DOWN1専用STOPで両軸停止、通常指令・キャリブレーション状態を破棄。保守終了・CANモード切替・更新後に過去の指令や基準を復元しない。

## CAN V4契約

通常IDは`base + board_offset + axis*0x20`。board_offsetは0/16。M0基本ID=0x400、M1=0x420。数値はlittle-endian。

| base | 内容 | 長さ / 周期 |
|---|---|---|
| 0x400 | duty指令float32 [-1,1]、実適用は±0.8制限 | 4 byte |
| 0x406 | 電流制限float32 A | 4 byte |
| 0x408 | 単発opcode=1原点探索、2 MCU全体リセット、残り4 byte=0 | 5 byte |
| 0x409 | 角度指令float32 rad、±370° | 4 byte |
| 0x401 | float32電流 + int32 count | 8 byte / 1 kHz |
| 0x402 | float32磁気角 + float32連続角 | 8 byte / 1 kHz |
| 0x403 | float32電圧、**M0側のみ** | 4 byte / 100 Hz |
| 0x404 | float32温度、現在NaN | 4 byte / 10 Hz |
| 0x40B | 下記状態 | 8 byte / 10 Hz |
| 0x40C | 原因軸uint8、0、error uint16、予約uint32=0 | 8 byte / fault時10 Hz |

0x40Bはbyte0=軸mode、1=原点探索結果(0未開始/1実行中/2完了/3中断)、2=基板mode、3=flags、4..5=基板error、6=原因軸、7=探索phase。flags bit0=軸有効、bit2=SPI値取得済み、bit3=電流有効、bit7=角度基準有効。**旧1軸状態形式とは意味が異なる**。無効軸でも磁気raw/角度の診断取得は継続するが、通常運転許可には使わない。

TXは11個の固定最新値スロットを公平に巡回する。高速値2 ms、低速値100 msで失効し、過去の値を蓄積しない。1バス2軸の高速通知を前提とし、4軸分を無計算で同じバスに載せない。他機器がある現バスではCAN activeを使用しない。

## 設定V3と更新V3

設定payloadは1152 byte。先頭4個のuint32がhardware=0x34444344、can_offset、enabled_mask、commissioned。続いてM0/M1各568 byte。軸内順序は`dual_settings.h` / `dual_v4.AXIS`が正で、CPR・ゼロ・中立・左右端のfloat×5、磁気/ENC/モーター符号int32×3、キャリブレーション/範囲フラグuint32×2、PID/電流float×4、LUT int16×256である。

レコードは管理16 byte + payload + CRC/予約8 byte + 最終commit8 byte = 1184 byte。A/B各4 KiBの配置は維持し、他方を消去→書込→比較→最終commit→再検証。旧V1/V2はCRC・確定語を検査してoffsetのみ維持し、キャリブレーション・軸設定を自動変換しない。新保存は旧有効コピーと反対側へ行う。旧設定の読戻しバックアップは初回ST-Link導入時に残す。

アプリ/ブートとも0x200オフセットのハード識別子を持つ。アプリはhardware/V3、ブートはさらにboot種別0x34425444。メタデータmagic=0x34415050、末尾2語=hardware/V3。通常起動でも全体CRC・ベクタ・識別子を検査する。旧1軸アプリ/ブートは書込ツールで拒否する。

CAN更新IDは基板共通0x600/601/602+offset。従来のop1..4/0x10..0x20に、op5=hardware照会、op6=TARGET（24-bit argument=3、value=hardware）を追加。TARGET成功前にBEGIN消去を行わない。ブートは両軸の0x408/428リセットを受付。アプリ不正でブートに残る場合も、明示ENTER受信前は監視専用。明示更新要求で入ったブートは能動通信する。

初回はV4ブートとアプリをST-Linkで同時導入する。通常更新はアプリ/メタデータだけ、設定/旧キャリブレーション領域は保持する。旧ブートへ新アプリだけをCAN更新しない。

## RTT V3

UP0/DOWN0=行コマンド/JSON応答、DOWN1=任意1 byteで専用STOP、UP2=32 byteキャリブレーションストリーム。OpenOCDのTCPポートは19021/19022/19023。

要求は`D4 seq op axis argument [payload]\n`。軸指定は0/1必須。応答は`v=3,seq,ok`を含むJSON。float診断値はuint32のIEEE754 bit列として返し、PCで復号する。旧バイナリRTT要求をV3の設定へ解釈し直さない。

op: 0情報、1snapshot、2保守開始、3heartbeat、4保守終了、5選択軸確定、6範囲キャリブレーション、7LUT往復、8停止、9設定32 byte読出し、10候補BEGIN、11連続chunk、12CRC検証・RAM反映、13保存、14CAN監視/能動切替、15更新、16MCUリセット、17キャリブレーション結果、18LED mask。

候補BEGINにはUID3語と全候補CRCを要求し、chunkは軸・連続offset・最大32 byte・200 ms期限を検査する。候補反映では他軸設定が現行値と同一であることを確認する。バックアップ/復元とキャリブレーション候補はUID＋軸＋版で管理する。GUIは停止時に待ち行列と候補を破棄し、再接続まで操作を再開しない。

## 根拠と未検証範囲

タイマ・ADCの対応は[RM0440](https://www.st.com/resource/en/reference_manual/dm00355726.pdf)と同梱HAL/CMSIS定義、LED手順は[LP5814データシート](https://www.ti.com/lit/ds/symlink/lp5814.pdf)、駆動・電流観測条件は[DRV8231Aデータシート](https://www.ti.com/lit/ds/symlink/drv8231a.pdf)を参照する。

`.ioc`もV4のピン/周辺機器へ更新したが、CubeMXでの再読込・コード再生成は未実施。実際の初期化は`Core/Dual/dual_board.c`が正で、CubeMX生成の旧1軸ソースは使わない。再生成でCMake、割込、リンカー、識別子、停止GPIOを上書きしないよう差分を確認する。

実機書込、PWM/ADC位相、DAC電圧、MA732応答、LED、CAN負荷、実ISR時間、モーターの正方向/原点/PID、Flash電源断は今回未確認。温度保護・持続過負荷保護・磁気角不一致停止の成立も主張しない。

## 2軸基本実装のホスト検証記録（UART診断追加前、2026-11-11）

| 成果物 | Flash使用量 | RAM予算（heap/stack予約込み） |
|---|---:|---:|
| Debugアプリ | 52,512 byte / 98,304 byte | 63,320 byte / 131,072 byte |
| Releaseアプリ | 35,300 byte / 98,304 byte | 63,320 byte / 131,072 byte |
| ブート（両構成） | 10,684 byte / 16,384 byte | 6,264 byte / 131,072 byte |

Debug/Releaseビルド成功、新規2軸ソースは`-Wextra -Werror`で確認。周期2モジュールは両構成で`-O2`。アプリstack予約8 KiB、ブート4 KiB。コンパイラーのstack-usage出力も確認した。

- C制御試験: 独立100 ms期限、duty=0優先、角度引継ぎ、電流0中の指令拒否、復帰時の古い指令破棄、共有fault、診断保守、無効軸、lease、更新、原点探索上限、count/時刻周回、V3/旧形式の検証に成功。
- C更新試験: 範囲、TARGET必須、重複再送、CRC、転送中断、最終commit途中失敗、ハード不一致メタデータ拒否に成功。
- Python unittest全146件成功。最終のV4クライアント修正後にもV4専用7件を再確認。GUIは接続せず構築・破棄を確認。
- `dual_control.c` / `dual_settings.c`のClang静的解析で指摘なし。
- 両アプリのELFロード範囲・ベクタ・識別子を検査し、設定/旧キャリブレーション領域を含まないことを確認。ブートのベクタ・V4識別子・16 KiB上限も検査。
- 最終アプリCRC32: Debug `0x0126D5B6`、Release `0x74103836`。metadataは各buildフォルダーへ生成。

これらはホストでの検証である。ST-Link接続・書込・リセット・モーター通電・実CAN送信は行っていない。

## モーターなしUART診断の検証記録（2026-11-11追補）

既定を`DUAL_NO_MOTOR_TEST=ON`へ変更した。Debug/Releaseのアプリ・ブートをビルドし、通常運転用OFFビルドも`build/NoMotorDisabled/`で確認した。配布・書込対象の`build/Debug` / `build/Release`はONのままとした。

| 確認用アプリ | Flash | RAM（heap/stack予約込み） | CRC32 |
|---|---:|---:|---|
| Debug / no-motor ON | 55,044 byte | 67,768 byte | `0x631CDF89` |
| Release / no-motor ON | 36,728 byte | 67,384 byte | `0x9F9B2320` |

実際の`dual_output.c`をホストのTIM/DACレジスターモデルで実行し、通常運転・キャリブレーション状態・保存設定が有効でも、ONビルドで4本PWM・両DACが0になることを確認した。OFFビルドでは正逆PWMと軸別DAC割当、FAULT停止を確認した。CAN表示は軸/offset、拡張ID・リモートの非解釈、不正長、NaN、予約byte不正、対象外ID、短い出力バッファーを検証した。既存C制御・更新試験とPython 146件も成功した。

ログはCAN受信ISRの16件キューとmain専用UART 4 KiBリングを用い、ISRで文字列化・UART待ちはしない。詳細CAN表示を64件/秒に制限し、省略数・ハードFIFOあふれ通知・UART省略行数を表示する。LEDは起動色別点灯、その後のスイッチ/CAN/heartbeat表示を実行する。RTT手動LED指定は自動表示より優先し、リセットまで維持する。

ELF範囲とメタデータを再検査・生成した。今回も実機書込・リセット・UART受信・LED目視・実CAN受信は未実施。

## 実機書込・CAN集計表示への変更（2026-11-11）

ユーザー指定により、CANの個別フレーム表示・復号表示・ログ用受信キューを削除した。1秒周期のSTATUSへcan_rx_interval（前回からの件数）、can_rx_total（累計）、can_hw_lostだけを出す。LEDの通常切替も受信ごとのUARTログにはせず、定期led_maskで確認する。センサーageはsnapshot取得後のHAL時刻との差に修正した。

Release 35,744 byte、CRC32 `0xF020394E`をST-Linkで書込・読戻し照合し、ソフトウェアリセットした。128 KiB実機のDBANKと起動設定を本FWの配置へ合わせた。[詳細とバックアップ先](verification_20261111_no_motor.md)を参照。

## UART 200 ms・固定桁表示（2026-11-11追補）

定期STATUS/AXISを200 msへ変更した。数値はゼロ埋め固定幅とし、uint32の時刻/カウンター10桁、符号付き値は符号＋10桁、磁気raw 5桁、ADC raw 4桁、bit列16進8桁。状態やフラグも各有効範囲を収める固定幅とした。

Debug/Releaseビルド成功。Release 35,824 byte、CRC32 `0x76C65C98`を通常更新で実機へ書込・照合し、設定保持とリセットを確認した。RAM上のUART送信リングで4回分のSTATUSを確認し、interval_ms=200、STATUS 300文字/AXIS 274文字で桁幅が一定、mode=0/error=0を確認した。外部UART端子受信の確認とは区別する。
