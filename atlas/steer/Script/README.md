# 日常操作用スクリプト

このディレクトリには、ユーザーが直接実行するBuild・FW更新・UART監視・検証の入口を置く。
GUI・診断・キャリブレーションの実装は[Tool](../Tool/README.md)に置く。
コマンドはリポジトリルートから実行する。

| ファイル | 用途 |
|---|---|
| `build.ps1` | Debug/Releaseビルド |
| `initial_flash.ps1` | 初回専用。Releaseをビルドし、ブート＋アプリを設定保持・照合付きで導入 |
| `build_and_flash.ps1` | ビルド後にST-Linkで書き込み |
| `flash.ps1` / `flash_firmware.py` | 設定保持・バックアップ付きST-Link更新 |
| `can_fw_update.py` | CAN経由のFW更新 |
| `fw_image.py` | FWイメージ/ELF検証とメタデータ生成 |
| `monitor_uart.ps1` | UART受信・ログ保存 |
| `capture_dual_uart.py` | V4 UARTの受信専用保存。生ログとPC時刻付きJSONL |
| `check_docs.py` | 現行文書のリンク・RPC版/op一覧/電流境界を検査。実機・ネットワーク接続なし |
| `test_*.ps1` | ホスト検証の実行入口 |
| `firmware_tools/` | FW更新とGUIが共有するST-Link排他・プロセス所有の内部部品 |

```powershell
./Script/build.ps1 -Configuration Release
# 新しい基板への初回導入（-Provisionを自動指定）
./Script/initial_flash.ps1
# 2回目以降の通常更新
./Script/build_and_flash.ps1 -Configuration Release -Serial 002D00373033510635393935
uv run powershell -NoProfile -ExecutionPolicy Bypass -File Script/test_dual.ps1
```

初回専用スクリプトは既定でRelease、通常の`build_and_flash.ps1`は既定でDebug。
FWと書込ツールを変更する際の対応箇所と検証手順は[Flashツール確認](../doc/guides/development.md#fw変更時のflashツール確認)を参照。
ST-Linkが1台ならシリアル指定は不要。複数台を接続した場合は`-Serial`で対象を指定する。
初回導入ではMCU・容量・オプション設定を取得し、128 KiB品は物理両バンクを退避する。
両バンクが全FFの場合だけ`DBANK=0 / nSWBOOT0=0 / nBOOT0=1`へ合わせ、読戻し照合する。
データがある128 KiBデュアルバンク基板の配置変換は拒否し、バックアップを残す。
`initial_flash.ps1`もCMakeのキャッシュ値を勝手に変更しない。no-motorのON/OFFは[開発手順](../doc/guides/development.md)に従って明示する。
`-Configuration Debug`、`-Rebuild`、`-ProgrammerPath`、`-ConnectionMode`、`-NoReset`も指定できる。

`flash_firmware.py`、`can_fw_update.py`、`fw_image.py`は従来のパスで起動できる。
`firmware_tools`は標準ライブラリだけを使い、FW更新のためにGUIを読み込まない。
`log/`の既存測定記録とFWバックアップは移動していない。
実行中セッションとの排他を維持するため、ST-Linkロックと所有記録も従来の`Script/log/`を使用する。
