# Orion_F303_sub

[FW共通](../../doc/board_rules.md#全基板)・[対象基板の条件](../../doc/board_rules.md#orion-sub)・[開発の進め方](../../doc/development.md)・[記録と整理](../../doc/work_log_rules.md)・[作業ログ](../../doc/work_log.md)・[保管一覧](../../doc/work_log/archive/README.md)

STM32F303CBT6を使用したサブ基板用ファームウェアです。ドリブラーESC、サーボ、
ボールセンサ、バッテリ電圧、CAN通信、ESCテレメトリを扱います。

## ビルドと更新

PowerShellの起点は `orion/sub/` です。STM32CubeIDEのmake、Arm GCC、書き込みにはSTM32CubeProgrammerを使います。

| 目的 | 手順 |
| --- | --- |
| CAN、ボール検出、ESC、周期を確認 | [動作仕様](doc/overview.md)・[共通CAN仕様](../../specs/common/orion_can.md) |
| ブートとアプリをビルド | [ビルド](doc/bootloader.md#ビルド)。この段階では機体へ書き込みません |
| 稼働機の通常更新 | [CM4からの照会と差分更新](../../doc/firmware_update.md#orionの照会と差分更新) |
| 初回のST-Link導入 | [対象プローブとバックアップの確認](doc/bootloader.md#初回導入) |
| ブート導入後のSWD保守 | [アプリとメタデータの更新](doc/overview.md#ビルドと書き込み) |
| USART1ログ | [UARTの条件とコマンド](doc/overview.md#uart) |

## VS Codeでのコードブラウズ

基板フォルダを開き、Microsoft C/C++拡張を使用します。[生成スクリプト](Script/setup_vscode.ps1)は既存のDebug構成を読み込み、Release構成を作り直します。独自の構成を使用中の場合は既存設定を退避してから実行してください。

初回は `.vscode/` と `c_cpp_properties.json` が必要です。[初期設定例](doc/c_cpp_properties.example.json)は既存ファイルがない場合だけコピーします。

```powershell
New-Item -ItemType Directory -Path .vscode -Force | Out-Null
if (-not (Test-Path .vscode/c_cpp_properties.json)) {
    Copy-Item doc/c_cpp_properties.example.json .vscode/c_cpp_properties.json
}
```

[makeの選択](../../doc/overview.md#コード解析用のmake)後、次を実行します。Arm GCCがPATHにない場合は `-CompilerPath` で指定します。

```powershell
pwsh -File Script/setup_vscode.ps1 -MakePath $make
```

Debug・ReleaseとブートのMakefileを読み、各構成のコンパイルデータベースを生成します。機体への書き込みは行いません。
