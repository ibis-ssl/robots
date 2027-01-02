# Main開発文書

Mainファームウェア内部の実装・開発・操作を扱う。システム全体に跨る仕様は[specsの目次](../../../specs/README.md)を参照し、配置・単位・停止閾値を本書で再定義しない。文書の担当範囲と更新方法は[仕様の管理](specs.md)。

| 文書 | 内容 |
|---|---|
| [ハードウェア実装](board_spec.md) | クロック、ピン、ペリフェラル、割り込み、CAN送信FIFO |
| [速度制御](hw_control.md) | 加速度・ヨー・車輪角度の内部演算と状態 |
| [UART実装](uart_cm4.md) | FIFO受信、DMA送信、atomic更新、契約との差 |
| [ブートローダー](bootloader.md) | 起動検証、安全IO、ビルドと初回導入 |
| [診断](diagnostics.md) | DRIVE_LOG、エンコーダーノイズ、CAN計測 |
| [VS Code](vscode.md) | 補完、定義ジャンプ、コンパイルDB |
| [履歴](history/README.md) | 過去の実機結果・レビュー・今回の整理記録 |

## モード切り替え（ロータリースイッチ）

スイッチの値がそのまま `main_mode`（`management.h` の列挙）になる。エラー時は `MAIN_MODE_ERROR` に移る。

| 値 | `main_mode` | モード |
|---|---|---|
| 0 | `MAIN_MODE_FULL_AI_CONTROL` | 通常動作モード |
| 1 | `MAIN_MODE_MANUAL_CONTROL` | デバッグ用マニュアルモード（Communication Tester で動かすためのモード）。加速度をロボット側で適用する。旧カメラ補正の適用範囲は[UART実装](uart_cm4.md#共通契約との差)を参照 |
| 2 | `MAIN_MODE_CMD_DEBUG_MODE` | デバッグ用（走行出力なし） |
| 3 | `MAIN_MODE_MOTOR_TEST` | モーター動作テスト。UI のボタンの方向へ移動する。真ん中は旋回 |
| 4 | `MAIN_MODE_DRIBBLER_TEST` | ドリブラーモーター動作テスト |
| 5 | `MAIN_MODE_KICKER_AUTO_TEST` | キッカー動作テスト。ドリブラーとボールセンサーあり（ボールセンサーが反応したらキック） |
| 6 | `MAIN_MODE_KICKER_MANUAL` | キッカー動作テスト。ボールセンサーなし（ボタンを押したらキック） |
| 7 | `MAIN_MODE_LATENCY_CHECK` | レイテンシ確認 |
| 8 | `MAIN_MODE_MOTOR_CALIBRATION` | モーターキャリブレーション。左右同時に実行してはいけない。左右どちらかのボタンを長押しで開始 |
| 9 | `MAIN_MODE_ERROR` | エラーモード（モード遷移のデバッグ用） |

## LED 表示

| 色 | 意味 |
|---|---|
| 白 | IMU キャリブレーション中 |
| 緑 | PC（AI）との通信確立中 |
| 赤 | エラー状態 |
| 青 | メインルーチンの動作確認用の点滅 |

## ビルドと書込み

作業場所は `orion/main/`。STM32CubeIDEのmake、GNU Tools for STM32、STM32CubeCLTのSTM32_Programmer_CLIを使用します。

### ビルドのみ

A/B更新用のDebug版を同じbuild IDで生成する。機体やST-Linkには接続しない。

```powershell
pwsh -NoProfile -File Script/build_slot_b.ps1 -Configuration Debug
```

通常の開発ビルドは `Script/build.ps1`、ブートローダー単体は `Script/build_bootloader.ps1`、Slot A単体は `Script/build_slot_a.ps1` を使う。

### 書き込み

通常の更新は[Orionの照会と差分更新](../../../doc/firmware_update.md#orionの照会と差分更新)に従う。以下はST-Linkで導入・復旧するときの注意点。

- 通常アプリは Slot A（`0x08008000`）にリンクされる。**通常アプリだけを CLI で書き込むと metadata と食い違うので禁止**。書き込み手段は導入状態に応じて選ぶ。
- `build_and_flash.ps1` は、bootloader を導入済みの基板でだけ `-BootloaderInstalled` を付けて使う。初回は必ず `install_main_bootloader.ps1` を使う（[ブートローダー](bootloader.md#初回導入)）。
- bootloader、Debug 版 Slot A アプリ、metadata をまとめて再ビルドし、Flash 全体を退避してから一括で書き込むときは `flash_all.ps1` を使う。確認オプションなしで直ちに書き込むので、対象の基板と安全な状態を確認してから起動する。
- `build_slot_b.ps1` は A/B を同じ build ID で生成し、両スロットの metadata も必ず作り直す。ビルドごとに Git hash と dirty 状態が `Script/Logs/Build/` に JSON で保存される。
- 成果物は `G474_Orion_main.elf` / `.map` / `.list`。リンカの RWX 警告は現行のリンカ設定によるもの。

### Orion 7番・1600 CPI用のビルド

7番の2026Aで Power が1600 CPIの v2（試験機の CRC32C は `0C2F806C`）の場合に限り、次の組を使います。照会・更新には[Orionの照会と差分更新](../../../doc/firmware_update.md#orionの照会と差分更新)に従い、先に7番のホスト名・Power・周辺版を確認します。

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File Script/build_slot_b.ps1 -Configuration DebugOrion07
~~~

`DebugOrion07/` に Debug のビルド規則を複製し、`ORION07_CALIBRATED` を定義して毎回全体をビルドします。通常の Debug / Release とは出力先を分けます。Main の版番号は共通なので、配布時はディレクトリと A/B の CRC32C で区別します。自動的な号機・Power 判定はありません。旧Power（9172D70B）へは適用できません。2027-01-01の試験終了時の7番の稼働版は v6 B（2F332E72）です。非稼働 A（94631A9A）は距離が約半分になる試行版です。[補正方法](hw_control.md#7番の1600-cpi用オドメトリ)・[試験記録](../../../doc/work_log/active/2027-01-01-orion7-1600.md)

### ST-Linkの識別とUARTログ

ST-Linkを一覧表示する場合は次を実行する。

```powershell
powershell -ExecutionPolicy Bypass -File .\Script\flash.ps1 -List
```

`-ConnectOnly` は実機へ接続する。Under Resetによる接続は機体の停止とプローブの識別後に行う。

UARTの記録は `Script/monitor_uart.ps1 -Port COM60 -BaudRate 2000000 -DurationSec 5` のように行う。ポートは実機に合わせ、必要なら `-MaxLines 100 -LogPath ./uart_log.txt` を指定する。

実機評価では、起動シーケンス、キャリブレーションシーケンス、保護動作、通信周期を必ず回帰確認する。

## デバッグ UART（LPUART1、2 Mbps）

起動ログ、状態表示、表示ページの切り替え、ゲイン調整に使う。通信設定は [デバッグ UART](../../../specs/stm/orion_board_spec.md#デバッグ-uart) を参照。表示ページの名前と周期は `Core/Src/main.c` の `print_page_config[]` にまとめている。

| キー | 動作 |
|---|---|
| `0`〜`9` | 対応するページを直接選ぶ |
| Enter | 次のページ |
| Delete | `AI_CMD` ページ |
| `g` | `DRIVE_LOG` ページ（[診断機能](diagnostics.md#直進加速診断ログdrive_log)） |
| `t` | CM4 への通常テレメトリ送信を一時停止・再開する（[CM4 との UART](uart_cm4.md#dma送信)） |
| `q` / `a` | オムニ角度制御の kp を 1.1 倍 / 1/1.1 倍 |
| `w` / `s` | 同 kd を 1.1 倍 / 1/1.1 倍 |
| その他 | 前のページ |

## マウスとSubの受信

[Power](../../../doc/power/overview.md#送信)の0x241を[CAN受信処理](../Core/Src/can_ibis.c)で復号する。床面換算は[通常版と7番専用版](hw_control.md#7番の1600-cpi用オドメトリ)で異なる。機体番号から自動選択しない。PC帰還の直近変位はm単位で、速度に換算する場合は更新間隔を区別する。

Subの通信監視は0x214と0x240で更新する。[Subの送信周期と位置コード](../../sub/doc/overview.md#can通信)を参照。0x240のbyte 0と1を[帰還生成処理](../Core/Src/ai_comm.c)でそれぞれbyte 17と18に転送する。機体のボール検出は[共通帰還仕様](../../../specs/common/feedback_packet.md)のbyte 17を使う。
