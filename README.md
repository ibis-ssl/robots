# robots

AtlasとOrionのFW、機体上のソフトウェア、PCツールをまとめる公開リポジトリです。[構成とビルド手順](doc/overview.md)から各機種の実装と基板資料を参照できます。

AtlasはCubie A7ZとSPI2、OrionはRaspberry Pi CM4とUARTを使います。機体上の設置先はどちらも `~/robots` です。

[SBCのセットアップ](SETUP.md)・[SBC全体構成図（PDF）](doc/sbc_layers.pdf)

| 場所 | 内容 |
| --- | --- |
| [atlas/](atlas/) | Main・ステア・Sub・[電源](atlas/power/)のFW、シミュレーション、Atlasの機体資料 |
| [orion/](orion/) | Main・BLDC・Sub・[電源](orion/power/)のFW、シミュレーション、Orionの機体資料 |
| [shared/](shared/) | 通信パケットと指令・帰還の中継 |
| [cm4/](cm4/) | SBCのビルド・起動・配備、カメラ、FW更新 |
| [host/](host/) | PCでの操作、診断、機体管理、配備 |
| [tools/](tools/) | 複数の基板にまたがる開発ツール、[スマートフォンでの位置計測](tools/mobile_vision/README.md) |
| [tests/integration/](tests/integration/) | PC、SBC、基板を組み合わせる試験 |
| [specs/](specs) | [ibis-ssl/specs](https://github.com/ibis-ssl/specs) の共通仕様を参照するサブモジュール。[採用版の取得と上流の更新確認](doc/git_rules.md#specsの取得と照合) |
| [doc/](doc/) | [構成とビルド](doc/overview.md)、[SBCの処理分担](doc/sbc_layers.md)、[作業ログ](doc/work_log.md) |

両機種の実装を変更する場合は[機種間の共通化方針](doc/development.md#機種間で共通にする範囲)を参照してください。[Atlas](atlas/hardware/README.md)と[Orion](orion/hardware/README.md)の基板資料から回路図、表裏の配置図、端子の資料を確認できます。

## 開発ルールと作業記録

初めて作業するときは[開発の進め方](doc/development.md)で該当する作業を選びます。[AGENTS.md](AGENTS.md)はエージェント向けの着手・完了時の確認事項です。

| 目的 | 参照先 |
| --- | --- |
| 作業を始める・GitHubに反映する | [運用上の判断事項](doc/decisions.md)・[Git操作と反映確認](doc/git_rules.md)・[specsのPR](doc/git_rules.md#specsの変更) |
| 回路・PCBを設計する、機体・部品の物理配置を検討する | [HWの参照先と編集先](doc/hardware_rules.md#参照先と編集先)・[物理配置のビューワ](doc/hardware_rules.md#配置検討の表示ルール) |
| MCUのFWを変更・検証する | [基板FWの開発・検証ルール](doc/board_rules.md)・[VERSIONの更新](doc/firmware_update.md#fwバージョンの更新)・[機種別の書き込み](doc/firmware_update.md) |
| 機器間の仕様を変える | [共通仕様の更新ルール](specs/README.md#文書の参照方向と更新ルール)・[craneへの反映](specs/pc/crane_integration.md#仕様変更を取り込むとき) |
| Atlas Mainを開発する | [開発手順](atlas/main/doc/development.md)・[文書管理](atlas/main/doc/README.md)・[仕様の分担](atlas/main/doc/specs_migration.md) |
| Atlasステアを開発する | [開発と更新](atlas/steer/doc/guides/development.md)・[文書管理](atlas/steer/doc/README.md) |
| Orion Mainの仕様を確認する | [仕様の分担](orion/main/doc/specs.md) |
| 文書を更新する・結果を残す | [文書の整備ルール](doc/documentation_rules.md)・[記録と整理](doc/work_log_rules.md)・[作業ログ一覧](doc/work_log.md)・[保管一覧](doc/work_log/archive/README.md) |
