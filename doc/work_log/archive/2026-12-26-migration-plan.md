# 移行先の準備

- 作業日　2026-12-26
- セットアップ　開発PC上のAtlas・Orionの移行元とrobotsの配置案
- 記録元　[75d47e22](https://github.com/ibis-ssl/robots/commit/75d47e2257e6fc8c0aacc56f79ea3d76f2efca8)
- 保管理由　移行完了。初期の配置案を含む

[保管一覧](README.md)

## 作業記録

AtlasとOrionを同じリポジトリで開発するため、機種別のフォルダと共通部分の置き場を作り、[移行対象と配置先](../../overview.md)を整理した。既存のGit履歴は取り込まず、必要な判断、実機での確認結果、未解決事項をこのログに残す。固定の機体構成は文章と図で管理する。

### 移行元の照合結果

- FWとSBC・PCツールの7リポジトリで、手元のコミットが一覧の各リモートブランチの先頭と一致した。Atlas SubのFWはCubeIDEの作業フォルダにある。
- Orion Mainは `Documents/CubeProjects` 側を選んだ。CubeIDE側の同名フォルダにはGitHubの `main` との差分があった。`Orion_CM4_unwind` は `Orion_CM4` の別作業ツリーで、独自のコミットはなかった。
- `KiCAD_Projects` ではAtlasのMain、Sub、赤外線LED、Cubie A7Z給電基板が未追跡で、ステア基板に未コミットの変更があった。移行時は手元のファイルも確認する。
- Orion Mainの `mother_orion_v5` はGitHubと手元で回路図・PCBが一致し、プロジェクト設定に差があった。設定を照合してから一組だけ取り込む。

### ソース移行時に確認すること

- `host/apps/atlas_update.py` のFW検索先と、`host.atlas_sim` の実行手順を配置先に合わせる。
- `host/lib/fleet/deploy.py` ではリポジトリ全体が配備用に圧縮される。SBCへの配備対象を絞り、基板設計や機構資料が含まれないことを確認する。
- 各基板のビルドに必要なファイルを選び、認証情報、端末固有の設定、生成物、作業用ログは取り込み対象から外す。
