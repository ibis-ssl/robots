# ログ採取・オフライン解析

種別：現行手順。対象：V4のGUI/CLI/Python共通バックエンドとUSART3診断。
実装の確認範囲は [永続ログ記録](../records/2026-11/dual_v4_debug_logging_validation.md)、
[UARTの通常行](../fw_spec.md)は200 ms周期で出力される。初回Fault後の次の周期では、通常行に代わって `FAULT_V2` が1回出力される。発生時刻、エラー番号、異常軸、各軸の最終SPI更新からの経過時間とSPIエラー累計（M0/M1順）、制御周期超過数には退避時の値が使われる。詳細はRAMに保持されるため、リセットする前に確認する。[旧UART診断記録](../records/2026-11/dual_v4_uart_fault_diagnostics_20261114.md)のV1形式は使用しない。

## 再現前に準備する

GUI/CLIは接続前からPCログを自動保存する。既定の保存先は
`%LOCALAPPDATA%/dual-debug/logs/<UTC日付>/<session_id>/`。
GUI/CLIの `--log-dir <directory>`、Pythonの `log_dir=` で変更できる。

初回FaultのFW情報はPCログとは別にUARTへ出る。**再現前からUARTの受信も開始する。**
GUIの約10 Hzの状態だけでFault瞬間の20 msの更新停止を確定しない。
FWの退避データはリセットで消え、既に送信したUARTの初回Fault行は再送しない。

```powershell
# リポジトリルートで、未使用の出力名を指定する
uv run python Script/capture_dual_uart.py --seconds 120 --output Tool/log/uart/reproduce.log
# VCPが複数の場合。COM番号は実際の接続へ合わせる
uv run python Script/capture_dual_uart.py --port COM167 --seconds 120 --output Tool/log/uart/reproduce2.log
```

USART3のPB10/PB11、2,000,000 baud、8N1。ST-Link VCPが1つなら自動選択する。
`--seconds 0` はCtrl+Cまで受信。生UARTと、PC受信時刻付きの同名 `.jsonl` を保存する。
受信専用で、MCUへの送信・リセット・駆動は行わない。既存ファイルは上書きしない。

## 異常が発生したら

1. GUIの異常コード・軸と、ログ保存状態・欠損数を確認する。
2. PCセッションの保存先とUARTファイルを確保する。必要な情報を集めてからMCUリセットする。
3. 異常後の生通信も必要なら10秒以上取得を続け、GUIの「異常保存 / ZIP」で書き出す。
4. GUI復帰後の状態と照合する。停止・再接続だけではFWのFaultは解除されない。

GUIの「保存先」はフォルダーを開く。「異常保存 / ZIP」は手動事象を記録し、
要求時点までのセッション全体を書き出す。直後の10秒を自動で待つ操作ではない。
先にZIPを書き出した場合、後続分を含めるには再書出しする。
保存先・最終保存時刻・書出し結果はログ状態のツールチップで確認する。

UARTのGUI自動受信・ZIP自動同梱は現在行わない。PCログとUARTログは一緒に保管する。
未対応・未検証の詳細は [LOG-01〜03](../implementation_plan.md) で管理する。

## 保存ファイルと解析

- `manifest.json`：セッション・版・閉じたファイルのハッシュ。
- `events-*.jsonl`：操作、送信/ACK/拒否、接続、状態遷移。
- `state-*.jsonl`：取得した状態と元フィールド、約10 Hz。
- `incidents/<id>/`：事象、保存範囲、異常前後の生通信。

```powershell
uv run dual-debug-log summary <session-directory-or-zip>
uv run dual-debug-log report <session-directory-or-zip> --output build/log-report
uv run dual-debug-log export <session-directory> --output build/incident.zip
```

解析は実機へ接続しない。CSV、電流グラフとイベント表を含むHTML、要約を生成する。
ZIPは単独で解析できる。時系列はPCの単調時刻 `t_us` と `seq` を使い、UTC表示だけで順序を決めない。
UARTの `ms` はFW起動からの時刻で、MCUリセットをまたぐと再開する。

`missing_files`、`hash_errors`、`partial_or_invalid_lines`、`loss_count` を確認する。
終了処理が未確定なら `unclean_shutdown`、稼働中に意図して作ったZIPなら `live_snapshot` で区別する。
生通信は時間・容量で制限される。`prehistory_complete=false` を完全な前30秒として扱わない。
再接続後の更新経過はFault瞬間の値ではない。

## 保管

[証拠の保管方針](../validation/README.md)に従い、ログ・対象FW・操作条件・結果を対応付ける。
保存量2 GiBは厳密な総容量上限ではない。ZIP/未終了セッションや別受信UARTの容量も確認する。
実装と設計要件の違いは [設計資料](../design/debug_logging.md) と [実装記録](../records/2026-11/dual_v4_debug_logging_validation.md) を区別して読む。
