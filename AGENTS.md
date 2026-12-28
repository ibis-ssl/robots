# OrionとAtlasの開発ルール

同じ機能は、機種ごとに実装を変える必要がない限り、OrionとAtlasで同じ実装にする。

ハードウェアの詳細は [AtlasHardware](https://github.com/ibis-ssl/AtlasHardware) と [OrionHardware](https://github.com/ibis-ssl/OrionHardware) を参照する。両リポジトリは参照専用とし、基板の設計・修正は [KiCAD_Projects](https://github.com/ChikuwaRobo/KiCAD_Projects) で行う。

- 電源・キッカーのFWは `orion/power/` と `atlas/power/` に置く。両機種に当てはまる修正は両方に反映し、両方の動作を確認する。
- 基板の仕様や接続方法などにより実装を分ける場合は、異なる箇所と理由を [作業ログ](doc/work_log.md) に残す。
- 機体とcraneの通信仕様はルートの `specs/` を参照する。仕様を変更するときはspecsの作業ブランチからPRを作り、マージ後のコミットに参照を更新する。mainへ直接pushしない。下記のcraneへの反映手順に沿って影響と試験結果を記録する。
- 作業の区切りに日付とセットアップを含む個別ログを作り、一覧を更新する。仕様変更時は関連ログを見直し、前提が変わったログを保管へ移して整理結果を記録する。
- 開発ルールの追加・移動・改名・廃止時はREADME.mdとAGENTS.mdの両方から各ルールへのリンクを同じ変更で更新する。完了前に `python tools/check_development_docs.py` を実行する。

## 開発ルールと作業記録

配置を検討したら、必ず[配置検討の表示ルール](atlas/doc/camera_study/README.md#配置検討の表示ルール)に従い、結果を簡易ビューワで示す。

この環境を開発マスターとする。作業の区切りごとに、変更した各リポジトリでコミットをGitHubへ必ずpushし、リモートへの反映を確認する。[共有手順](doc/development.md#変更の進め方)に従い、specsは作業ブランチからPRを作る。

アプリFWの変更を確定するときは[FWバージョンの更新](doc/firmware_update.md#fwバージョンの更新)に従い、対象基板の `VERSION` を1増やして変更と一緒にコミットする。

基板を変更する前に[基板別の開発・検証ルール](doc/board_rules.md)で対象の基板と試験条件を確認する。

- [Atlas Mainの文書管理](atlas/main/doc/README.md)・[Atlas Mainの仕様管理](atlas/main/doc/specs_migration.md)
- [Atlasステアの文書管理](atlas/steer/doc/README.md)・[Orion Mainの仕様管理](orion/main/doc/specs.md)
- [共通の開発手順と文書管理](doc/development.md)・[作業ログの記録と整理](doc/work_log_rules.md)
- [Atlas Mainの開発手順](atlas/main/doc/development.md)・[Atlasステアの開発と更新](atlas/steer/doc/guides/development.md)
- [共通仕様の更新ルール](specs/README.md#文書の参照方向と更新ルール)・[craneへの反映手順](specs/pc/crane_integration.md#仕様変更を取り込むとき)
- [作業ログ一覧](doc/work_log.md)・[保管一覧](doc/work_log/archive/README.md)・[運用上の判断事項](doc/decisions.md)
