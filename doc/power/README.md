# Powerのビルドと初回導入

[共通FWとCAN](overview.md)・[ハードウェア](hardware_spec.md)・[開発条件](../board_rules.md#atlasとorionの電源とキッカー)

## 作業場所と通常更新

| 対象 | PowerShellの作業場所 | 稼働機の更新 |
| --- | --- | --- |
| [Atlas](../../atlas/power/README.md) | `atlas/power/` | [A7ZからSPI経由](../firmware_update.md#cubie-a7zから全基板をspiで更新する) |
| [Orion](../../orion/power/README.md) | `orion/power/` | [CM4から更新](../firmware_update.md#orionの照会と差分更新) |

## ビルド

STM32CubeIDE付属のmake、STM32Cube FW_F3 V1.11.5、CubeCLTとCubeProgrammerを使用する。対象機種のフォルダで実行する。以下はビルドだけを行う。

```powershell
# 開発時の確認
.\Script\build.ps1 -Configuration Debug
.\Script\build.ps1 -Configuration Release -Rebuild
# 更新用のアプリとメタデータ
.\Script\build_application.ps1 -Configuration Debug
# 初回導入用のブートローダー
.\Script\build_bootloader.ps1
```

[FWの版管理](../firmware_update.md#fwバージョンの更新)に従う。更新用のアプリは `build_application.ps1` がビルドし、版を書き込んでからbinとメタデータを生成する。通常の開発ビルドだけではこの組は生成されない。起動ログにはコンパイル日時が埋め込まれる。同じソースと版でもビルドごとにCRCが変わり得るため、対象機種の成果物を照合する。両機種の起動ログは共通で `ORION BOOST` を出力するため、ログの文字列だけで機種を識別しない。

## 初回導入

実機の出力停止、接続先のプローブ、給電条件を[基板の試験条件](../board_rules.md#atlasとorionの電源とキッカー)に沿って確認する。以下は実機に接続する操作。稼働機の通常更新は上表を使う。

- `Script/install_bootloader.ps1` は既定でSWD接続し、Flashをバックアップする。書き込みは行わない。プローブは `-ProbeSerial` で選べる。
- 対象とバックアップを確認して `-Execute` を指定すると全Flashを消去し、ブート、アプリ、メタデータを書き込んで検証し、リセットする。`Script/flash_all.ps1` はビルドからこの書き込みまでを実行する。
- `Script/flash.ps1` とこれを呼ぶ `build_and_flash.ps1` はELFの書き込みでメタデータを一緒に更新しない。常駐ブートでの更新には使用しない。

## PCでの確認

- UARTの表示例は `powershell -ExecutionPolicy Bypass -File .\Script\monitor_uart.ps1 -Port COM60`。ポートは実際の接続に合わせる。
- VS Codeでは対象機種のPowerフォルダを開く。`.vscode/` はローカル設定。Microsoft C/C++拡張でArm GCCのパスを設定し、アプリの `Debug/makefile` とブートの `Bootloader/Makefile` それぞれのマクロとインクルード先を使う。設定後は両方のソースで定義ジャンプを確認する。
