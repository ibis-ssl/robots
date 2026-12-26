# robots

AtlasとOrionのFW、機体上のソフトウェア、PCツールをまとめる公開リポジトリです。現在は移行先のフォルダ、[移行対象一覧](doc/overview.md)、[Orion_CM4の処理と分割案](doc/sbc_layers.md)を用意しています。実装と基板資料はまだ取り込んでいません。

[SBCの図解資料（PDF・3ページ）](doc/sbc_layers.pdf)では、指令と帰還の流れ、UARTとSPIの違い、共通処理と機種別処理の配置案を確認できます。

| 場所 | 内容 |
| --- | --- |
| [atlas/](atlas/) | Main・ステア・Sub・[電源](atlas/power/)のFW、シミュレーション、Atlasの機体資料 |
| [orion/](orion/) | Main・BLDC・Sub・[電源](orion/power/)のFW、シミュレーション、Orionの機体資料 |
| [shared/](shared/) | 両機種で使うソフトウェアの配置候補。[SBCの分割案](doc/sbc_layers.md)を検討中 |
| [host/](host/) | PCでの操作、診断、機体管理、配備 |
| [tools/](tools/) | 複数の基板にまたがる開発ツール |
| [tests/integration/](tests/integration/) | PC、SBC、基板を組み合わせる試験 |
| [specs/](specs) | [ibis-ssl/specs](https://github.com/ibis-ssl/specs) の共通仕様を参照するサブモジュール |
| [doc/](doc/) | [移行対象と配置先](doc/overview.md)、[SBCの処理分担](doc/sbc_layers.md)、[作業ログ](doc/work_log.md) |

[開発ルール](AGENTS.md)に従い、機種ごとに実装を変える必要がない限り、OrionとAtlasで同じ実装を使います。電源・キッカーのFWと資料は各機種のフォルダで管理します。

機種ごとの固定構成と配線は `atlas/doc/` と `orion/doc/` に文章と図で記載します。各 `hardware/` に置く資料は回路図、基板の外観データ、設計仕様に限ります。

クローン後に共通仕様を取得するには、リポジトリのルートで次のコマンドを実行します。

```sh
git submodule update --init specs
```
