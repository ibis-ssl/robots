# 開発の進め方

[README](../README.md)・[AGENTS](../AGENTS.md)・[構成とビルド](overview.md)・[運用上の判断事項](decisions.md)

少人数の開発で、変更の意図、動作確認、参照先を次の担当者が追える状態にする。形式的な承認や書類は増やさない。

## 変更の進め方

1. [Gitの着手時確認](git_rules.md#着手時の確認)を行い、下表で今回の作業を選ぶ。複数に該当すれば、それぞれの手順を使う。
2. 変更する機能の定義元と実装を照合し、影響する機種、機器、操作、試験方法を確認する。動作や手順が変わるときは[文書の整備ルール](documentation_rules.md)に沿って同じ変更で更新する。
3. 変更した実装に関係するテストまたはビルドを実施する。実機でしか確認できない部分は未確認と明記する。文書だけの変更では、対象の記述・リンクと実装や運用との整合を確認する。
4. 区切りごとに[個別ログを記録](work_log_rules.md)し、[入口と検査](documentation_rules.md#入口と検査)を確認する。[Gitの手順](git_rules.md)に沿って共有し、反映先を照合する。

| 変更するもの | 着手前に確認する文書 | 判断の例 |
| --- | --- | --- |
| 機体・部品の物理設計 | [HWの参照先・設計元と表示ルール](hardware_rules.md) | カメラの取付位置を比較する |
| 基板上のMCUが実行するFW | [基板FWの共通条件と対象基板](board_rules.md)・[アプリFWの版管理](firmware_update.md#fwバージョンの更新) | 端探索処理を変える。機体には書き込まないビルドも含む |
| 機体への書き込み、実機試験 | [FW更新](firmware_update.md)・[基板別の試験条件](board_rules.md) | 既存のバイナリを配布する。対象の経路と機体を確認する |
| PC、SBC、シミュレータ | [PCツール](host_tools.md)・[SBCの運用](sbc_operations.md)・[シミュレーション](simulation.md)・[MobileVision](../tools/mobile_vision/README.md) | GUIの配置や記録形式を変更する。機体を操作するときは実機試験条件も確認する |
| 機器間の契約・データの意味 | [仕様と実装文書の更新](#仕様と実装文書の更新) | 送信値の単位、停止の責務、互換性が変わる |
| 文書、開発ルール、記録 | [文書の整備](documentation_rules.md)・[ログの整理](work_log_rules.md#仕様を変えたとき) | ルールの適用範囲やログの保存先を変更する |

## 機種間で共通にする範囲

同じ機能は、機種ごとに実装を変える必要がない限り、OrionとAtlasで同じ実装を使う。基板の仕様や接続方法などで分ける場合は、異なる箇所と理由を[作業ログ](work_log.md)に残す。電源・キッカーは[両機種への反映と試験条件](board_rules.md#atlasとorionの電源とキッカー)を確認する。

## 仕様と実装文書の更新

変更する項目ごとに定義元を選ぶ。複数の基板から参照される項目でも、Atlasの機体内で完結するCANの接続詳細はMainが管理する。

| 項目 | 定義元 | 変更時に照合する範囲 |
| --- | --- | --- |
| 上位指令・帰還の意味、単位、停止責務、互換性 | [specsの所有範囲](../specs/README.md#仕様の所有と未決事項) | [指令](control_packet.md)・[帰還](feedback_packet.md)、送受信側、シミュレータ、[crane連携](../specs/pc/crane_integration.md#仕様変更を取り込むとき) |
| Atlas Mainと周辺基板間のCAN ID、DLC、データ配置、周期 | [Atlas Mainの接続仕様](../atlas/main/doc/design/atlas_can.md)・[ID一覧](../atlas/main/doc/design/atlas_can_ids.csv) | [管理境界](../atlas/main/doc/specs_migration.md)、Main、該当する周辺FWとPC診断 |
| 機種別の内部処理、設定、ツール操作 | [各機種の文書](overview.md) | 該当実装、設定、操作例、試験。Orion Mainは[仕様の分担](../orion/main/doc/specs.md)も確認 |

共通契約を変更するときだけ[specsの変更手順](git_rules.md#specsの変更)を使う。robotsでは担当箇所の実装、変換、対応状況を記載し、共通の定義やパケット表へリンクする。specsから実装資料への案内リンクがあっても、共通契約の定義を実装側へ移さない。[全体構成](overview.md)と[SBCの運用](sbc_operations.md)からも該当する仕様と実装をたどれるか確認し、未確認の外部実装・配備状態は明示する。
