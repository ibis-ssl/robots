# Atlas MainのVS Code設定

- 作業日　2026-10-10
- セットアップ　4WS_MainFW、STM32G474、VS Code設定
- 保管理由　基板統合前の構成・手順の記録

[保管一覧](README.md)

## 作業記録

### VS Codeコードブラウズの修正（2026-10-10）

- ユーザー設定でC_Cpp.intelliSenseEngine=disabled、既存のSTM32Cube clangdログで言語サーバー起動失敗を確認した。ワークスペースでC/C++解析を有効化し、STM32Cube clangdを無効化した。全体のユーザー設定と他プロジェクトは変更していない。
- 実ビルドのDebugコンパイルDB、Arm GCC 14.3.1、Cortex-M4/ハードFPU、gnu11とSTM32G474xxを設定。ヘッダー向けのフォールバックと、実機コードに限定したタグ索引も設定した。
- Debugビルド成功。設定JSONと全インクルードパス、GCC実行・標準ヘッダー検索、コンパイルDBの全ソース存在を照合した。開いている4WS_MainFWでboard_oled_i2c.cを開いた後、cpptools本体・Tag Parser・IntelliSense解析プロセスの起動を確認した。F12・補完のUI操作そのものは未検証。
- ファームウェア・CMake・生成コード・`.ioc`は変更せず、実機書込みは行っていない。

[VS Code拡張機能の確認](../../../atlas/main/doc/vscode.md)
