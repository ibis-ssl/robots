# 2ステア基板のデバッグ・保守

現行の操作入口は[GUI・CLI手順](debug_gui_cli.md)。旧`maintenance_gui.py`/`encoder_calibration_gui.py`の1ステア手順は[参考保存](../archive/single_axis/maintenance.md)し、V4の設定・キャリブレーションに適用しない。

```powershell
uv run dual-debug-gui
uv run dual-debug --transport rtt status
uv run dual-debug --transport mock demo
```

## 接続と操作

- CANRush接続時はCANを自動選択。RTTはST-Link/OpenOCDを所有管理する。接続だけでは駆動しない。
- M0/M1の操作・初期化・基準を独立に扱い、両軸同時操作も条件成立時に一括反映する。
- 手動Dutyは初期化を要求しない。角度指令は対象軸の初期化完了が必要。
- 個別停止、両軸停止、Esc、切断を使用できる。終了・切断・FW更新時は指令を破棄し、接続復帰で運転を再開しない。
- ユーザー操作の連続指令と、自動試験の3秒/30秒制限を区別する。
- 異常時は接続欄の下に異常名・コード・発生軸を表示し、両軸の駆動操作を無効にする。通信断時には直近の異常表示と分かるように表示する。
- 「復帰：MCUリセット」は両軸を停止してMCUを再起動する。エラー状態はこのリセット時だけ解除され、停止・再接続・センサー復帰では解除しない。再接続後は出力0・角度未初期化となり、角度操作には再初期化が必要。異常条件が残っていれば再度異常となる。
- CLIからは`uv run dual-debug --transport rtt reset`を使う。CAN/RTTで共通のリセット操作となり、Flash設定は保持する。

詳細は[FW仕様](../fw_spec.md)と[デバッグRPC](../dual_v4_debug_rpc.md)。

## 設定とキャリブレーション

設定V3は基板共通情報とM0/M1の軸別情報を持つ。UID・対象軸・形式を確認し、片軸更新では他軸の設定を保持する。
GUIの角度初期化結果は接続内の揮発状態で、設定/LUTへ自動保存しない。
高度なV4診断・軸設定・LUT比較は`Tool/diagnostics/dual_v4.py`等に残る。対象の2軸FWとの契約を確認して使用する。
`Tool/diagnostics/`には旧1ステア用ツールも含まれるため、ディレクトリが同じことを互換性の根拠にしない。

FW書込は[開発手順](development.md)の設定保持方式を使用する。旧キャリブレーションページ専用の直接書込をV3設定保存の代わりに使わない。
M1は摩擦停止のため、機構調整まで駆動試験を保留する。
