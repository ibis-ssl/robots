# OrionとAtlasの開発ルール

[共通の進め方](doc/development.md)と[運用上の判断事項](doc/decisions.md)に従い、着手時に[Gitの手順](doc/git_rules.md)で対象リポジトリと既存差分を確認する。基板の開発・文書点検や機器間通信の変更時は[specsの更新有無](doc/git_rules.md#specsの取得と照合)も確認する。作業内容に当てはまる行をすべて適用する。

## 作業を選ぶ

| いつ | 行うこと |
| --- | --- |
| 両機種で使う機能を変更する | [共通化方針](doc/development.md#機種間で共通にする範囲)に従い、機種差が必要なら理由を記録する。電源・キッカーの共通修正は[両機種に反映して検証する](doc/board_rules.md#atlasとorionの電源とキッカー) |
| HW設計で機体や基板上の部品位置・向き・配線経路を検討する | [物理配置の表示ルール](doc/hardware_rules.md#配置検討の表示ルール)に従い、毎回、各案を簡易ビューワで示す。GUI、文書、ファイル、Flashの配置は対象外 |
| 回路図やPCBを設計・修正する | [HWの参照先と編集先](doc/hardware_rules.md#参照先と編集先)を確認する。AtlasHardwareとOrionHardwareは参照専用。設計元はKiCAD_Projects |
| 基板のFWコード・設定・ビルド・書き込み処理を変更する前、または基板で実機試験する前 | [基板FWの開発・検証ルール](doc/board_rules.md)の共通条件と対象基板の節を読む。アプリFWを確定するときは[VERSIONの更新](doc/firmware_update.md#fwバージョンの更新)、書き込むときは[機種別の更新手順](doc/firmware_update.md)を確認する |
| 機体とcraneの通信など、機器間の共通仕様を変更する | [仕様の分担](doc/development.md#仕様と実装文書の更新)、[共通仕様](specs/README.md#文書の参照方向と更新ルール)、[craneへの反映](specs/pc/crane_integration.md#仕様変更を取り込むとき)を確認する。specsのmainへの直接pushは禁止。[PRのマージ後に参照を更新する](doc/git_rules.md#specsの変更) |
| 文書やルールを変更する | [文書の整備ルール](doc/documentation_rules.md)に従い、定義元と参照元を同じ変更で直す。ルールの追加・移動・改名・廃止時はREADMEとAGENTSの直接リンクも更新する |

## 作業の区切り

- [記録と整理の手順](doc/work_log_rules.md)に従い、日付とセットアップを含む個別ログを作り、[作業ログ一覧](doc/work_log.md)を更新する。前提が変わった記録は[保管一覧](doc/work_log/archive/README.md)へ整理する。
- 完了前にrobotsのルートで `python tools/check_development_docs.py` を実行する。[Gitの反映手順](doc/git_rules.md#反映の確認)に従い、変更した各リポジトリのコミットをGitHubへ必ずpushし、反映を確認する。

## 対象別の参照先

- Atlas Main　[開発手順](atlas/main/doc/development.md)・[文書管理](atlas/main/doc/README.md)・[仕様の分担](atlas/main/doc/specs_migration.md)
- Atlasステア　[開発と更新](atlas/steer/doc/guides/development.md)・[文書管理](atlas/steer/doc/README.md)
- Orion Main　[仕様の分担](orion/main/doc/specs.md)
