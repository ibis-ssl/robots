# robots

AtlasとOrionのFW、機体上のソフトウェア、PCツールをまとめる公開リポジトリです。[構成とビルド手順](doc/overview.md)から各機種の実装と基板資料を参照できます。

AtlasはCubie A7ZとSPI2、OrionはRaspberry Pi CM4とUARTを使います。機体上の設置先はどちらも `~/robots` です。

[セットアップ](SETUP.md)・[SBC全体構成図（PDF）](doc/sbc_layers.pdf)

| 場所 | 内容 |
| --- | --- |
| [atlas/](atlas/) | Main・ステア・Sub・[電源](atlas/power/)のFW、シミュレーション、Atlasの機体資料 |
| [orion/](orion/) | Main・BLDC・Sub・[電源](orion/power/)のFW、シミュレーション、Orionの機体資料 |
| [shared/](shared/) | 通信パケットと指令・帰還の中継 |
| [cm4/](cm4/) | SBCのビルド・起動・配備、カメラ、FW更新 |
| [host/](host/) | PCでの操作、診断、機体管理、配備 |
| [tools/](tools/) | 複数の基板にまたがる開発ツール、[スマートフォンでの位置計測](tools/mobile_vision/README.md) |
| [tests/integration/](tests/integration/) | PC、SBC、基板を組み合わせる試験 |
| [specs/](specs) | [ibis-ssl/specs](https://github.com/ibis-ssl/specs) の共通仕様を参照するサブモジュール |
| [doc/](doc/) | [構成とビルド](doc/overview.md)、[SBCの処理分担](doc/sbc_layers.md)、[作業ログ](doc/work_log.md) |

[機種間の共通化方針](AGENTS.md)に従い、機種ごとに実装を変える必要がない限り、OrionとAtlasで同じ実装を使います。電源・キッカーのFWと資料は各機種のフォルダで管理します。

[Atlas](atlas/hardware/README.md)と[Orion](orion/hardware/README.md)の基板資料には回路図、表裏の配置図、端子の資料を置きます。

ハードウェアの詳細は [AtlasHardware](https://github.com/ibis-ssl/AtlasHardware) と [OrionHardware](https://github.com/ibis-ssl/OrionHardware) を参照してください。両リポジトリの `PCB/` は参照用コピーです。基板の設計・修正は [KiCAD_Projects](https://github.com/ChikuwaRobo/KiCAD_Projects) で行います。

クローン後に共通仕様を取得するには、リポジトリのルートで次のコマンドを実行します。

```sh
git submodule update --init specs
```

## 開発ルールと作業記録

配置を検討したら、必ず[配置検討の表示ルール](atlas/doc/camera_study/README.md#配置検討の表示ルール)に従い、結果を簡易ビューワで示す。

開発マスターでの変更は、他の環境からも参照できるように、[共有手順](doc/development.md#変更の進め方)に沿って作業の区切りごとにGitHubへpushします。

アプリFWの変更を確定するときは[FWバージョンの更新](doc/firmware_update.md#fwバージョンの更新)に従い、対象基板の `VERSION` を1増やして変更と一緒にコミットする。

基板を変更する前に[基板別の開発・検証ルール](doc/board_rules.md)で対象の基板と試験条件を確認する。

- [Atlas Mainの文書管理](atlas/main/doc/README.md)・[Atlas Mainの仕様管理](atlas/main/doc/specs_migration.md)
- [Atlasステアの文書管理](atlas/steer/doc/README.md)・[Orion Mainの仕様管理](orion/main/doc/specs.md)
- [共通の開発手順と文書管理](doc/development.md)・[作業ログの記録と整理](doc/work_log_rules.md)
- [Atlas Mainの開発手順](atlas/main/doc/development.md)・[Atlasステアの開発と更新](atlas/steer/doc/guides/development.md)
- [共通仕様の更新ルール](specs/README.md#文書の参照方向と更新ルール)・[craneへの反映手順](specs/pc/crane_integration.md#仕様変更を取り込むとき)
- [作業ログ一覧](doc/work_log.md)・[保管一覧](doc/work_log/archive/README.md)・[運用上の判断事項](doc/decisions.md)
