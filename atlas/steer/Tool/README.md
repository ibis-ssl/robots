# デバッグ・開発ツール

Build/FW更新などの日常的な実行入口は[Script](../Script/README.md)、変更・拡張が多いツール実装はここに置く。

| ディレクトリ | 内容 |
|---|---|
| `dual_debug/` | 現行1〜2基板（2〜4軸）GUI・独立CLI・CAN/RTTバックエンド |
| `diagnostics/` | 個別診断、端探索/LUTキャリブレーション、旧GUI、CAN動作確認 |
| `openocd/` | RTT接続設定 |
| `log/` | 今後のデバッグ・シミュレーションログ（Git対象外） |

リポジトリルートで実行する。

```powershell
uv run dual-debug-gui
uv run dual-debug --transport mock demo
Get-Content Tool/dual_debug/demo.jsonl | uv run dual-debug --transport mock shell
uv run python Tool/diagnostics/dual_v4.py --help
```


`uv run dual-debug-gui`と`uv run dual-debug`の起動方法は変更していない。
GUIから通信処理を分離した構造も維持している。[操作手順](../doc/guides/debug_gui_cli.md)を参照。

`diagnostics/`には旧1軸FW向けのツールも含む。現在の2軸GUIは`dual_debug/`を使う。
`_project_paths.py`は診断スクリプトを直接起動した際のリポジトリ参照を解決する内部部品。
FW更新共通部品は`Script/firmware_tools/`に置き、GUIを読み込まずFW更新だけを実行できる。

整理前の`Script/log/`の実測ログとバックアップは保全した。過去の試験記録や`doc/archive/`中のパスは当時の配置を示す。
配置変更後は、起動中のGUIを再起動して新しいモジュールとOpenOCD設定を読み込む。

配置整理後にホストテスト218件、Debug/Releaseビルド、GUIのオフスクリーン起動、CLI/FW更新入口のヘルプ表示を確認した。
FW更新入口はuvを使わないPythonでも、別の作業ディレクトリから起動できることを確認した。配置整理で実機への接続・書込・リセットは行っていない。
