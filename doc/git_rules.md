# Git操作とGitHubへの反映

[共通の進め方](development.md)・[文書の整備](documentation_rules.md)・[作業ログ](work_log_rules.md)

この環境を開発マスターとする。作業の区切りごとに、変更した各リポジトリで対象の変更をコミットし、GitHubの `origin` へ必ずpushして反映を確認する。ここでの区切りは、目的ごとの変更と確認結果を他の環境から参照できる形にまとめた時点を指す。

## 対象を決める

| 変更対象 | 作業場所と反映先 | 完了時に確認すること |
| --- | --- | --- |
| robotsの実装、手順、ツール、記録 | robotsの目的別ブランチ。通常のmain反映とPR経由は[robotsの変更](#robotsの変更)を参照 | 共有先ブランチのコミット、依頼にマージが含まれる場合は取り込み結果 |
| 共通契約・共通の提案 | 別リポジトリ `specs/` の作業ブランチからPR。**specsのmainへの直接pushは禁止** | [specsの変更](#specsの変更)に従い、マージ後のコミットとrobotsが参照する版が一致 |
| 参照用の機構・回路資料 | [HWの参照先と編集先](hardware_rules.md)。AtlasHardwareとOrionHardwareは参照専用 | 基板設計を変更する場合は設計元のリポジトリでその手順を確認 |

以下のコマンドの起点はすべて **robotsのルート**。 `git -C specs` はspecsだけを操作する。`git add -- specs` はrobotsにサブモジュールの参照を登録する。二つの履歴を区別する。

## 着手時の確認

```sh
git status --short --branch
git remote -v
git submodule status --recursive
```

- 対象リポジトリ、現在のブランチ、既存の変更を確認する。作業中の差分や他の人の変更を退避・破棄・一括登録しない。既存の目的別ブランチで作業を続ける場合はそれを使う。
- 新しい作業は対象の基準ブランチを確認してから目的別ブランチを作る。例として、robotsの最新のmainから文書作業を始める場合は `git fetch origin` の後に `git switch --no-track -c docs/development-rules origin/main` を使う。
- 基板の開発・文書点検、機器間通信や共通仕様を扱う作業では、[specsの取得と照合](#specsの取得と照合)で上流の更新も確認する。ほかの外部資料を根拠にする場合は参照した版と変更の有無を確認し、確認できなかった範囲を記録する。

## robotsの変更

1. [担当範囲の確認](development.md#変更の進め方)を済ませる。アプリFWを確定する場合は[版の更新とコミットの条件](firmware_update.md#fwバージョンの更新)を確認する。
2. `git diff` と `git status --short` で差分と新規ファイルを確認する。対象パスだけを指定して登録する。例は `git add -- doc/git_rules.md`。版の履歴は `git log -p -- atlas/main/VERSION` のように対象を指定して確認できる。部分的な変更は `git add -p` で選ぶ。ログ、生成物、サブモジュール参照に無関係な変更や秘密情報がないか確認する。
3. `git diff --cached` と `git diff --cached --check` で登録内容を確認してコミットする。すでに登録された他の作業も混ぜない。
4. `git fetch origin` で共有先の先行変更を確認し、次のいずれかで反映する。先行変更は保持する。履歴が分岐したら差分を統合して影響範囲を再検証する。強制pushで解消しない。

| 共有の目的 | 操作 |
| --- | --- |
| 作業ブランチの共有・PR | 作業ブランチ上で `git push -u origin HEAD`。PRの場合は対象ブランチ、変更範囲、試験結果を明記する。PRの作成・マージとブランチのpushは別々に確認する |
| 通常のrobotsのmain反映 | 作業ブランチに取り込むべき変更がそろい、ローカルとリモートのmainから早送りできることを確認する。例は下記。作業先やPRの指定がある場合はその指定に従う |

次はrobotsの作業ブランチ `docs/development-rules` を反映する例。各段階の成功を確認してから次へ進む。`git merge-base --is-ancestor` は終了コード0なら早送りできる。ローカルのmainに対象外のコミットがあればこの例は使わない。

```sh
git log --oneline origin/main..docs/development-rules
git merge-base --is-ancestor origin/main docs/development-rules
git merge-base --is-ancestor main docs/development-rules
git switch main
git merge --ff-only docs/development-rules
git push origin main
```

## specsの取得と照合

初回は `git submodule update --init specs` でrobotsが固定した版を取得する。取得済みの作業ツリーはそのままにし、robotsのルートで次を実行する。

```sh
python tools/check_development_docs.py --check-specs
```

この指定でのみspecsの上流mainを取得する。robotsの採用版（HEAD）、登録中の版（インデックス）、手元のspecs、上流mainの4つを比較し、文書を検査する。作業ファイルや採用版は変更しない。

| 結果 | 次に行うこと |
| --- | --- |
| 一致 | 採用版の仕様を参照する |
| 上流に追加あり | 表示された採用版と上流のIDで `git -C specs log --oneline <採用版>..<上流>` と `git -C specs diff <採用版> <上流> -- common stm pc` を確認する。対象の仕様、送受信側、試験への影響と採用・保留の判断をログに残す。追加だけでは検査を失敗させない |
| 作業差分、分岐、取得失敗 | 比較が成立しない状態をエラーにする。既存作業を保ち、差分や取得状況を調べる。オフラインで続けるときは採用版と上流未確認の旨を記録する |

点検では差分の有無にかかわらず、実装と採用版を照合し、specs側の記述にも更新が必要か確認する。食い違いがあれば対象のフィールド、利用側への影響、現行の扱いを記録する。

すでにマージされた版を採用するときは[次節](#specsの変更)の手順3以降に従う。新しい仕様変更が必要なら手順1から行う。通常のオフライン検査やCIでは上流の更新有無は分からない。

## specsの変更

[定義元の判定](development.md#仕様と実装文書の更新)で共通契約の変更が必要な場合に使う。参照のみ、機器内部の実装変更、robots内の説明修正は対象外。

1. [specsの更新ルール](../specs/README.md#文書の参照方向と更新ルール)を確認する。`git -C specs fetch origin` で先行変更を確認し、specsの作業ブランチを作る。最新のmainから始める例は `git -C specs switch --no-track -c docs/packet-units origin/main`。サブモジュールがdetached HEADでも、その状態のまま変更を確定しない。
2. specs側で対象ファイルを選んでコミットし、`git -C specs push -u origin HEAD` で作業ブランチを共有する。specsのmainを対象にPRを作成する。[crane連携手順](../specs/pc/crane_integration.md#仕様変更を取り込むとき)に沿って、送受信側・シミュレータへの影響と試験結果を記録する。
3. マージ後に `git -C specs fetch origin` を実行し、PRが取り込まれたコミットを確認する。作業ブランチの先端や無関係な別変更を含む版をそのまま使わない。確認したコミットIDを `<SHA>` に入れ、`git -C specs merge-base --is-ancestor <SHA> origin/main` が終了コード0になることを確認する。`git -C specs switch --detach <SHA>` でその版に切り替える。
4. robotsで `git diff --submodule=log -- specs` を確認し、`git add -- specs` の後に `git diff --cached --submodule=log -- specs` と `git rev-parse :specs` で登録した版を照合する。対応する実装・文書・結合確認をそろえる。採用コミットと試験結果を各更新PRに記載する。
5. robotsで反映後、`git rev-parse HEAD:specs` で固定した版を再確認する。マージ待ちなら作業ブランチとPRの状況を共有し、未マージの参照をrobotsの採用版として確定しない。

## 反映の確認

robotsのmainへ直接反映した場合の例。

```sh
git rev-parse HEAD
git ls-remote origin refs/heads/main
git status --short --branch
```

対象ブランチのコミットIDを照合する。作業ブランチを共有した場合はそのブランチ名に、specsを確認する場合は `git -C specs` に読み替える。直後に別の変更が入っていれば、再取得して目的のコミットが含まれるか確認する。PRのマージではマージ結果と変更内容を照合する。

変更内容、確認結果、反映先、残る確認事項を共有する。反映できなかった場合は対象と理由を明記する。
