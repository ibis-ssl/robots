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
| [tools/](tools/) | 複数の基板にまたがる開発ツール |
| [tests/integration/](tests/integration/) | PC、SBC、基板を組み合わせる試験 |
| [specs/](specs) | [ibis-ssl/specs](https://github.com/ibis-ssl/specs) の共通仕様を参照するサブモジュール |
| [doc/](doc/) | [構成とビルド](doc/overview.md)、[SBCの処理分担](doc/sbc_layers.md)、[作業ログ](doc/work_log.md) |

[開発ルール](AGENTS.md)に従い、機種ごとに実装を変える必要がない限り、OrionとAtlasで同じ実装を使います。電源・キッカーのFWと資料は各機種のフォルダで管理します。

[Atlas](atlas/hardware/README.md)と[Orion](orion/hardware/README.md)の基板資料には回路図、表裏の配置図、端子の資料を置きます。[運用上の判断事項](doc/decisions.md)は作業ログと分けています。

クローン後に共通仕様を取得するには、リポジトリのルートで次のコマンドを実行します。

```sh
git submodule update --init specs
```
