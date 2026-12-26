# robots

AtlasとOrionの機体開発をここで管理します。現在は移行先のフォルダと[移行元の一覧](doc/overview.md)を用意しています。FW、SBC、PCツール、設計データはまだ取り込んでいません。

| 場所 | 置くもの |
| --- | --- |
| [atlas/](atlas/) | Main、ステア、SubのFWと、Atlasの基板設計、シミュレーション、機体資料 |
| [orion/](orion/) | Main、BLDC、SubのFWと、Orionの基板設計、機構資料、シミュレーション、機体資料 |
| [shared/](shared/) | 両機種で使うSBCのソース、電源・キッカー基板のFWと設計 |
| [host/](host/) | PC用の操作・診断アプリ、機体管理、配備ツール |
| [tools/](tools/) | 複数の基板にまたがる開発ツール |
| [tests/integration/](tests/integration/) | PC、SBC、基板を組み合わせる試験 |
| [doc/](doc/) | [移行対象と配置先](doc/overview.md)、[作業ログ](doc/work_log.md) |

各機種の固定構成と配線は `atlas/doc/` と `orion/doc/` に文章と図で記載します。通信パケット、単位、停止条件は [ibis-ssl/specs](https://github.com/ibis-ssl/specs) を参照してください。
