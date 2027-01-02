# robotsの構成とビルド

## 機種ごとの実装

| 対象 | Atlas | Orion |
| --- | --- | --- |
| Main | [4WS](../atlas/main/) | [G474](../orion/main/) |
| モーター | [ステア2枚](../atlas/steer/) | [左右BLDC](../orion/bldc/) |
| Sub | [Atlas Sub](../atlas/sub/) | [Orion Sub](../orion/sub/) |
| 電源・キッカー | [Atlas用](../atlas/power/) | [Orion用](../orion/power/) |
| SBC | [操舵・走行・オドメトリ・SPI](../atlas/sbc/) | [位置制御](../orion/sbc/control/) |
| シミュレーション | [走行評価](atlas_sim.md) | [CM4プロセス](simulation.md) |
| 回路図・外観・端子 | [Atlasの基板](../atlas/hardware/README.md) | [Orionの基板](../orion/hardware/README.md) |

左右の基板には機種ごとに同じソースを使います。電源・キッカーには[両機種への反映と検証条件](board_rules.md#atlasとorionの電源とキッカー)があります。

## SBCとPC

機体上の設置先は両機種とも `~/robots` です。AtlasはCubie A7ZとMain J15をSPI2で接続し、指令・帰還とFW更新に使います。OrionはCM4とMainをUARTで接続します。

[全体構成図](sbc_layers.md)と[起動・運用](sbc_operations.md)を参照してください。

- [共通パケット](../shared/protocol/)と[中継処理](../shared/bridge/)では、craneからの指令と機体からの帰還を扱います。
- [Orion CM4の省電力設定](../SETUP.md#orion-cm4の省電力設定)、[Orionのカメラ設定とデバッグ](camera.md)、[Atlasのカメラ搭載時の推奨設定](atlas_camera.md)を参照してください。
- [cm4/](../cm4/)にはビルド、起動、配備、Pythonの通信処理、カメラ、FW更新を置きます。[セットアップ](../SETUP.md)と[FW更新](firmware_update.md)を参照してください。
- [PCツール](host_tools.md)、[機体管理](fleet.md)は `host/` に置きます。
- 共通仕様はルートの [specs](../specs) から参照します。craneとDuckは別リポジトリで管理します。

指令と帰還の変更では、[定義と実装の参照先](../specs/common/control_packet.md#定義と実装の参照先)と[craneへの反映手順](../specs/pc/crane_integration.md#仕様変更を取り込むとき)を確認します。

## ビルド

[build](../.github/workflows/build.yml) では[開発文書を検査](documentation_rules.md#入口と検査)し、LinuxでSBCとシミュレータをビルドして、通信、配備、帰還、FW更新の模擬試験を実行します。STM32のFWは下記の手順で別途ビルドします。[シミュレータの公開と利用](simulation.md)も参照してください。

Linuxでリポジトリのルートから `bash cm4/build.sh` を実行すると、SBCの中継処理とOrionのシミュレータがビルドされ、テストが実行されます。PCツールには `uv sync --frozen --extra main-gui --extra fleet` で依存パッケージを導入します。

FWはWindowsで各フォルダに移動し、次のコマンドでビルドします。実機には書き込まれません。

| フォルダ | コマンド |
| --- | --- |
| `atlas/main` | `pwsh -File Script/build_atlas.ps1` |
| `atlas/steer` | `pwsh -File Script/build.ps1 -Configuration Release` |
| `atlas/sub` | `python Script/build_can.py` |
| `orion/main` | `pwsh -File Script/build.ps1` |
| `orion/bldc`、`orion/sub`、`atlas/power`、`orion/power` | `pwsh -File Script/build_application.ps1` |

## コード解析用のmake

Orion Main・BLDC・Subのコード解析は各基板フォルダから実行します。解析用の一部のスクリプトは既定でCubeIDE 1.17.0のmakeを参照します。次は標準のインストール先からmakeを選ぶPowerShellの例です。複数の版がある場合は表示されたパスを確認してください。

```powershell
$make = Get-ChildItem 'C:/ST/STM32CubeIDE_*/STM32CubeIDE/plugins/*make.win32*/tools/bin/make.exe' |
    Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
if (-not $make) { throw 'make.exe のパスを指定してください' }
$make
```

同じPowerShellで[Main](../orion/main/doc/vscode.md)、[BLDC](../orion/bldc/doc/overview.md#vs-codeでのコードブラウズ)、[Sub](../orion/sub/README.md#vs-codeでのコードブラウズ)の手順に進みます。生成された解析用JSONはローカル環境用です。

[開発の進め方](development.md)・[基板FWの開発・検証ルール](board_rules.md)・[作業ログの記録と整理](work_log_rules.md)・[作業ログ一覧](work_log.md)・[保管一覧と移行元の記録](work_log/archive/README.md)・[判断事項](decisions.md)
