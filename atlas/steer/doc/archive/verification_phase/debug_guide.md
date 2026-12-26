> **旧1ステアの参考記録・現行手順として使用しない。** 現在の正は[2ステア仕様](../../overview.md)。

# デバッグ手順・メモ

> 動作確認フェーズの保存記録。旧仕様を含むため、今後の設計基準は[FW目標仕様](../single_axis/fw_spec.md)を参照する。整理日: 2026-09-11。

## CAN移行後の確認

最新変更: 起動後はREADY・出力ゼロで待機し、GUIのCAN指令でFW側角度初期化を開始する。初期化前でもduty指令は使用でき、初期化完了後は±380°のFW角度制御を使用できる。UART/RTT `c`ではキャリブレーションを開始しない。以下のキャリブレーション手順は旧FWの記録。現行GUIは[Python CANチェックツール](can_check.md)を使用する。

現在の操作・フレーム例・ホストテスト手順は[CAN制御仕様](can_control.md)を参照する。通常運転のSW1、UART/RTT `t`、`c`は無効。以下の旧出力マッピング、目標切替ログ、起動ログによる確認は移行前の記録であり、現在はCAN状態フレームで確認する。

## ビルド

Debugビルド:

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\build.ps1 -Configuration Debug
```

Releaseビルド:

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\build.ps1 -Configuration Release
```

クリーン後にDebugビルド:

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\build.ps1 -Configuration Debug -Rebuild
```

## ST-LINKと書き込み

接続確認:

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\flash.ps1 -List
powershell -ExecutionPolicy Bypass -File .\Script\flash.ps1 -ConnectOnly
```

Debug ELFの書き込み:

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\flash.ps1 -Configuration Debug
```

ビルド後に書き込み:

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\build_and_flash.ps1 -Configuration Debug
```

## UARTログ

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\monitor_uart.ps1
powershell -ExecutionPolicy Bypass -File .\Script\monitor_uart.ps1 -Port COM60 -BaudRate 2000000 -DurationSec 5
powershell -ExecutionPolicy Bypass -File .\Script\monitor_uart.ps1 -Port COM60 -BaudRate 2000000 -MaxLines 100 -LogPath .\uart_log.txt
```

## RTTキャリブレーションログ

ST-LINKを接続し、他のCubeProgrammer、OpenOCD、デバッガーを終了してから実行する。

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\collect_rtt_calibration.ps1
```

スクリプトはOpenOCDを非表示で起動し、ST-LINK経由でRTT channel 0をTCP 19021へ公開する。通常モードへRTT `c`、続いて`l`を送り、complete packetまでバイナリsampleを収集する。終了時および例外時はRTT `s`を送信する。

既定保存先は`log/YYYYMMDD_HHMMSS_rtt_calibration/`である。セッションごとに次を分離して保存する。

- `measurement.csv`: 純粋な計測値だけを格納するCSV
- `metadata.md`: 計測目的、開始・終了時刻、集計結果、キャリブレーション条件、Git branch/commit/status、ELF SHA256
- `openocd_stdout.log` / `openocd_stderr.log`: RTT接続診断ログ

計測目的は次のように指定できる。

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\collect_rtt_calibration.ps1 `
  -Purpose "MA732交換後の8%往復再キャリブレーション"
```

正常終了例:

```text
rtt_calibration_complete,samples=14105,positive=7503,negative=6602,sequence_gaps=0,spi_errors=0,path=...\measurement.csv
```

OpenOCD診断ログの`rtt: Control block found`、`accepting 'rtt' connection`を確認する。`sequence_gaps`が0以外ならUp buffer不足またはホスト読出し停止が発生しているため、そのデータでLUTを更新しない。

## モーター・MA732キャリブレーション

COM167、2 Mbpsでログを保存する例:

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\monitor_uart.ps1 -Port COM167 -BaudRate 2000000 -LogPath .\ma732_calibration.csv
```

キャリブレーションモードへは、原点探索完了後のREADY中にCOM167またはRTTへASCII文字`c`を送って入る。SW1は通常CAN運転では使用せず、キャリブレーション中のみ回転/停止に使用する。PG10-NRSTは双方向リセットとして使用するためSW2入力には使用しない。

キャリブレーションモードは必ず停止状態で開始する。操作は次のとおり。

- SW1: 回転/停止
- UART `f`: 既定+16%で正転開始
- UART `r`: 既定-16%で逆転開始
- UART `s`: 停止
- UART `d`: 停止中の方向反転
- UART `p`: MA732のBCT、ETX、ETY、MGH、MGLを表示
- UART `x` / `y` / `n`: 停止中に補正軸をX / Y / 無効へ設定
- UART `bNNN` + Enter: 停止中にBCTを0～255で設定
- UART `h`または`?`: 操作表示

回転中は次の形式で200 Hz出力する。

```text
cal_csv,t_ms,seq,dir,enc_before,enc_after,enc_mid,ma732_raw,duty_pm,current_raw,spi_errors,ma732_corrected_raw
```

測定時は正転・逆転とも5～10出力軸回転分を取得し、方向反転後の最初の1回転はバックラッシの影響を避けるため解析対象外とする。停止を確認してからリセットし、通常モードへ戻す。

MA732 rawは16 bitで折り返すため、サンプル間差分が`-32768`未満なら65536を加算し、`+32768`より大きければ65536を減算してアンラップする。現在の正しい構成はギアヘッド36:1、モーター側14歯・出力側37歯であり、公称値は約389,705 TIM4 count/output revとなる。実機同期計測値は387,286 count/output revのため、制御には実測値を使用する。

MA732内蔵BCT補正の実機比較では、補正なしの同条件再測定がRMS 6.54°、2次誤差振幅7.99°だったのに対し、BCT=32・X軸はRMS 7.36°、2次誤差振幅9.50°へ悪化した。BCT=68ではX/Yとも2次誤差振幅が約12°まで悪化した。この取付状態ではBCT補正を使わず、BCT=0、ETX=0、ETY=0とする。`MGL=1`も継続しているため、ソフトウェア補正より先に磁石強度、磁石とセンサーの距離、取付姿勢を確認する。

### LUT再キャリブレーション・確認手順

1. BCT=0、ETX=0、ETY=0を確認し、キャリブレーションモードを停止状態で開始する。
2. `f`でCW回転し、立上がり1回転を捨てた後の10回転を保存して`s`で停止する。
3. `r`でCCWも同様に10回転保存する。方向切替直後の1回転はバックラッシと過渡応答を避けるため使用しない。
4. `enc_mid`を基準にMA732をアンラップし、各方向で線形な回転比と位相を除去する。MA732角度ごとに誤差の逆符号を平均し、CW/CCWを等重みで合成して256点LUTへ量子化する。
5. LUT書込み後は学習に使っていない別のCW/CCW各10回転を取得する。`ma732_raw`と`ma732_corrected_raw`を同じ`enc_mid`基準で比較し、RMS、peak-to-peak、SPIエラーを確認する。
6. 終了時は必ず`s`を送信し、停止を確認してから通常モードへ戻す。

回転範囲が開始位置から±1回転に制限される場合は、手順2～3の代わりにUART `l`を送る。ファームウェアが±340,000 count内で自動反転し、正負各10全ストロークの完了後に停止する。`cal_sweep,complete,positive=10,negative=10`を確認する。反転直後は20,000 countを解析対象外とし、各ストロークの位相を独立に除去してから方向別平均を求める。

標準速度は8%である。速度を変更する場合は停止中に`v80`のようにpermille値とEnterを送信し、`cal_config,duty_pm=80`を確認してから`l`を送る。2 Mbpsで文字列を自動送信するスクリプトではUARTポーリングの取りこぼしを避けるため、各文字間に50 ms以上の間隔を入れる。

キャリブレーションFlashのST-Linkバックアップ:

ST-Link接続中はCPUが一時停止するため、実行前にUART `s`でモーター停止を確認する。

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\ma732_calibration_flash.ps1 -Action Read
```

既定保存先は`build/calibration/ma732_calibration_flash.bin`で、常に2,048 byteとなる。復元は次のとおり。書込み前にサイズとmagicが検査される。

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\ma732_calibration_flash.ps1 -Action Write
```

起動後に`cal_lut,flash_valid=1,crc=0xe9599596`を確認する。`flash_valid=0`の場合は補正が無効になっているため、バックアップを復元するか、アプリケーションELFを再書込みする。

2026-07-27の独立検証では、RMS誤差はCW 6.58°から0.89°、CCW 7.05°から0.88°へ低下した。peak-to-peakはCW 27.95°から5.60°、CCW 27.32°から6.29°へ低下し、SPIエラーは0だった。

±1回転制限方式を同じ連続10回転検証データへ適用した比較では、RMSはCW 0.99°、CCW 1.11°、peak-to-peakはCW 6.95°、CCW 7.70°だった。制限往復で取得した別データによる実機確認では、RMSは正方向1.14°、負方向1.09°で、SPIエラーは0だった。

## VS Code

- `Ctrl+Shift+B`: Debugビルド
- `STM32G474: Build & Debug (ST-LINK)`: ビルド、書き込み、デバッグ開始
- `STM32G474: Attach (ST-LINK)`: 実行中ターゲットへ接続
- `CubeProgrammer: Flash Debug`: Debug ELFを書き込み、検証して実行
- `CubeProgrammer: List Probes`: 接続可能なプローブを表示

STM32CubeCLTの既定パスは`C:/ST/STM32CubeCLT_1.21.0`である。別バージョンを使う場合は`.vscode/settings.json`の`STM32VSCodeExtension.cubeCLT.path`を変更する。

## 調査時の注意点

- UART、SPI、ADC処理は1 kHz制御割り込み内へ追加しない。
- USART1はTX DMA未設定のため、`p()`を制御周期の高速経路で呼ばない。
- TIM4のエンコーダモードがCubeMX再生成で`TIM_ENCODERMODE_TI1`へ戻っていないことを確認する。
- MA732通信でCLK/MOSI/MISOが動かずNSSだけLowになる場合は、SPIの`CR1.SPE`を確認する。
- MA732のPA5/PA6/PA7は約10.5 Mbpsで使うため、GPIO速度をHighとする。
- 通常角度制御の正規化指令±1.0は、PWMフルスケールの±20%に対応する。直接PWM指定を含むハードウェア保護上限は±800 permille（±80%）である。
- 通常制御は指令絶対値0.02以下を停止とし、それを超えると通常制御上限の40%から100%へ線形変換する。現在は物理PWM 8%から20%となる。
- 起動時機構端探索・中心復帰は±200 permille（±20%）を使用する。
- キャリブレーションモードの固定出力は既定±160 permille（±16%）、設定範囲±20～±200 permille（±2～±20%）とし、初期状態は停止とする。

## 起動時機構端探索の確認

起動UARTで次の順序を確認する。

```text
startup,search_begin,duty_pm=100,max_counts=1161858
startup,limit_found,...
startup,center_begin,target_counts=542200,duty_pm=-100
startup,center_reached,...
startup,complete,...
```

機構端を検出できない場合は次のログとなり、モーターが停止して通常制御へ進まないことを確認する。

```text
startup,error,limit_not_found,travel=1161858,max=1161858
startup,fault,motor_disabled,control_not_started
```

異常ログ後はモータードライバがDisableされ、通常制御ログやスイッチによる角度移動が発生しないことを確認する。

機構限界復旧後の初回試験では、端当たり中に長時間通電しないよう、100 ms窓の移動量と3窓連続判定が妥当か電流・音・機構変形を同時監視する。機構端検出後に約1.4回転戻り、実用範囲中央で停止することを確認する。

機構限界復旧後の実機試験では、機構端検出と約1.4回転の中心復帰が正常に完了することを確認済み。通常モードではSW1を押すたびに+180度と-180度を交互に選択し、`target,switch=...`ログと実際の停止角度を確認する。キャリブレーション開始はCOM167またはRTTの`c`だけとする。

ボタン操作を自動試験する場合は、通常モード中にCOM167またはRTTへ`t`を送る。ボタンと同じトグル関数を通り、`target,switch=UART,...`または`target,switch=RTT,...`を出力する。

正しい構成はギアヘッド36:1、外部ギア14:37で、公称値は約389,705 count/出力軸回転である。実機同期計測値387,286 countとの差は約-0.62%であるため、制御には実効値を使用する。直前の最終試験では、-180度から+180度のTIM4差が387,721 count、設定値に対して+0.112%だった。両位置のMA732 raw循環差は166 count、0.912度であり、1出力軸回転として整合した。UARTの`ma732=...`は16 bit機械角だが、`rad=...`は5461 count周期の電気角であり、機械角差が約12倍に表示される。出力軸1回転の確認にはraw循環差を使用する。

歯数確定後の再試験では、スタートアップ後の±180度間TIM4差が387,778 count、設定値比+0.127%、MA732 raw循環差が約179 count、約0.99度となった。詳細ログは`log/20260728_gear_36_14_37_hardware_check`を参照する。
