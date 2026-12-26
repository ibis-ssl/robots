> **履歴記録**：本文中の「現在」・数値・未対応事項は記録当時のもの。現行の条件は [FW仕様](../../fw_spec.md)、次回の課題は [実装・検証計画](../../implementation_plan.md) を参照。

# 2026-11-14 作業区切り・残課題

対象はDualDCMotorDriver_V4、1基板2ステア（M0/M1）。本レビューでは実機の操作・リセット・駆動は行っていない。
直近の実機FWは `e59e02b` のSPI修正版（Release 48,936 B、RAM 70,432 B）。
最後の実機検証では両軸無出力・error=0を確認した。これは検証終了時の記録であり、レビュー時点の実機読戻しではない。

## 今回までに成立した内容

| 項目 | 完了範囲・根拠 |
|---|---|
| 電流取得 | PWM同期ADC/DMA、0.5 ms平均、GUI用最大20 ms移動平均。低Duty・停止中も取得。有効性喪失はNA |
| 電流・初期化設定 | Duty/角度/初期化の電流は初期値1 A・上限2 A。GUIから探索Duty・初期化電流を設定 |
| 角度制御 | 角度と中立移動の共通Duty上限は初期値20%、設定0.1～80%。変更だけで始動しない |
| 操作GUI | 高密度実機GUI、Duty/角度の1クリック切替、異常詳細・ラッチ状態・MCUリセット復帰 |
| AI冷却 | CLI `--automatic-test` / Python `automatic_test=True` のみ30秒待ち。FW・通常GUI/CLIには適用しない |
| 永続ログ | 接続前から操作・RPC・状態を保存、異常前後のraw、ZIP・CSV・HTMLによるオフライン解析 |
| 初回Fault | 状態消去前の固定長RAM退避と非同期UART出力。両軸の更新経過、SPI失敗、割込み時間を記録 |
| SPI競合修正 | ADC割込み後の誤タイムアウトを修正。CAN 180秒、RTT再試験45秒の静止監視、SPI故障注入、M0短時間駆動を確認 |

詳細：[現行FW仕様](../../fw_spec.md)、[SPI修正と検証](dual_v4_spi_wait_fix_20261114.md)、
[永続ログ](dual_v4_debug_logging_validation.md)、[UART診断](dual_v4_uart_fault_diagnostics_20261114.md)。

## 残す内容と優先順位

| 優先 | 内容 | 現在の根拠・次の確認 |
|---|---|---|
| 高 | RTTの100 ms生存通知切れ | SPI修正後の最初のRTT監視で約80秒後にPING応答約158 ms、セッション解除。BOARD error=0・SPIエラー0。PC/OpenOCD/RTTの遅延を切り分ける。安全監視を緩和する修正は行っていない |
| 高 | 実電流の精度・低設定時の制限 | 80 kHz時は設定0.25/0.5 Aで約0.8 Aのプローブ観測。ユーザーがVREF反映を確認。20 kHz変更後は0.5 A設定で0.5 A、低設定でGUI約0.4 Aとの報告。平均取得変更後の外部プローブとの照合・IN/OUT/IPROPI波形確認が必要 |
| 高・機構待ち | M1の摩擦/干渉 | 約278°の停止幅を正規範囲として採用しない。機構調整まではM1追加実駆動・両軸同時実駆動を保留。設定上限・Dutyを増やして押し切らない |
| 中 | 初回FaultとGUIログの統合 | RAM退避とUART出力は実装済み。RPCでの退避データ読出し、UARTのGUI自動受信・ZIP自動同梱は未実装。現状はUARTを再現前から別途保存し、リセット前に確保する |
| 中 | ログの運用仕上げ | 事象単位の選択UI・履歴リンク、後続10秒を待つ自動ZIPは未実装。現状のZIPは要求時点までのセッション全体。後続分には再書出しが必要 |
| 中 | 大容量・障害時ログ | ZIP/解析のRAM使用量はセッション容量に比例。キュー容量は見積りで、プロセスRAM上限ではない。低速ディスク・長時間負荷試験は未完了。2 GiBは厳密な総容量上限ではなく、保護/未終了セッションやZIPは別途管理が必要 |
| 機構確認後 | 両軸動作・角度精度 | 同時操作はホスト試験と無出力の論理確認まで。両軸同時の負荷運転、誤差・再現性・バックラッシュ・整定時間は未合格 |
| 仕様確定後 | 温度・耐久・混在CAN | NTC仕様/許容温度、長時間負荷、混在バスのID/帯域/最悪遅延を別に検証する |

SPIの誤タイムアウト修正をもって、電流・機械・温度・全通信条件の検証完了とはしない。
M0の0.3秒試験は機能確認であり、角度精度や電流制限精度の保証には使用しない。

## 区切りレビューで整理・補修したもの

- 実装計画の古い「最大1 A・初期値0.5 A」を、現行の最大2 A・初期値1 Aへ修正した。
- CAN/RTTのHTML資料に残っていたRPC `0x01000004`、500 mA上限、FW側の30秒待ちを修正。
  `0x01000007`、op30/31/32、AXIS13/14、BOARD診断拡張、Fault時の読取り専用診断を反映した。
- RPC文書に残っていた「通常角度は20%上限」を、角度/中立共通の可変上限へ修正した。
- ログの第2段階が全て未着手という見え方を改め、UART退避済み／GUI・RPC統合未対応を区別した。
- オフライン解析の2点を修正した。manifestにあるファイルが失われていても整合性エラーにならなかった点、
  `session.end` だけ先に書かれて終了manifestが確定していない場合を正常終了としていた点。
  欠損は `missing_files` と `hash_errors`、終了未確定は `unclean_shutdown` に出す。
  稼働中に意図して作ったZIPの `live_snapshot` は区別を維持する。

最後の2点は修正前に回帰テストで失敗を再現し、修正後の `Script/test_dual.ps1` は
**C側10構成・Python 254件成功**。HTMLのオフライン計算も1/2000 mA受付、2001 mA拒否、offset切替を確認した。
この区切りでFWコードは追加変更せず、書込みも行っていない。

## 証跡と再開手順

主要な実測値・初回Fault行・元ログのSHA256を [小さい検証サマリー](../../validation/20261114_checkpoint.json) に保存した。
生ログは `build/spi-fix-hardware/`、`build/spi-fix-followup/`、`build/uart-diag-hardware-final/` にある。
使い捨ての実機検証スクリプトは `build/spi_fix_hardware.py`、`build/spi_fix_followup.py` などにある。
**`build/` の清掃前に必要な生ログを別保管する。** サマリーは生ログ全体の代替ではない。
書込み前の設定バックアップは `Script/log/flash_backup/20261114_222646_484596/`。

1. `doc/overview.md` → `doc/fw_spec.md` → 本書で対象・制約を確認し、`git status` を見る。
2. GUI入口は `uv run dual-debug-gui`。RTTの遅延切り分け前は利用可能ならCANを選ぶ。
3. PCログは `%LOCALAPPDATA%/dual-debug/logs/`。`uv run dual-debug-log summary <session-or-zip>` で確認する。
4. 初回Faultの詳細が必要なら、再現前から `uv run python Script/capture_dual_uart.py --seconds 120 --output Tool/log/uart/reproduce.log` で別受信する。
   ST-Link VCPが複数なら `--port` を指定する。既存ファイルは上書きしない。
5. AIが駆動を伴う場合は `--automatic-test` / `automatic_test=True` を使い、M1保留と冷却条件を維持する。

履歴文書にある旧上限・旧周波数・旧冷却条件は、その実施時点の条件として読む。
現行設定の入口はFW仕様と更新済みの [CAN/RTT資料](../../communication_protocol.html) とする。
