# 2基板4ステアのデバッグGUI・CLI


FW・PCはAtlas通常CANで駆動し、RTTでLUTや設定を読み出す。2026-11-18に同一CANバス上の2基板・4軸を実機確認した。[実機記録](../../doc/records/2026-11/atlas_two_boards_20261118.md)
Python/PySide6の現行GUIと、GUI非依存のCAN/RTTバックエンドを置く。

```powershell
uv run dual-debug-gui
uv run dual-debug-gui --transport mock
uv run dual-debug --transport mock demo
```

- [GUI・CLI操作](../../doc/guides/debug_gui_cli.md)
- [ログ採取・保存先・オフライン解析](../../doc/guides/logging.md)
- [通信RPC](../../doc/dual_v4_debug_rpc.md)
- [ログ設計要件](../../doc/design/debug_logging.md) / [実装確認記録](../../doc/records/2026-11/dual_v4_debug_logging_validation.md)
- [ツール全体](../README.md)

設定値・保護条件は [現行FW仕様](../../doc/fw_spec.md)、未対応は [作業一覧](../../doc/implementation_plan.md) で管理する。

GUIは引数なしで2基板4ステアを開く。既定の保守offsetはID 0が16、ID 1が0。CLIの2基板操作は個別に起動引数を指定する。[2基板の手順](../../doc/guides/debug_gui_cli.md#2基板4軸)
