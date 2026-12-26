# Atlas MainとステアのCAN更新時の再送処理を取り込み

- 作業日　2026-12-27
- セットアップ　Windows開発PC、robots `72d6ffe`、STM32CubeCLT 1.21.0、Clang、uv。Atlas MainとDualDCMotorDriver_V4のホスト模擬試験とビルド。実機接続・書き込みなし。

[作業ログ一覧](../../work_log.md)

## 作業記録

旧Mainの [d4df22d](https://github.com/ibis-ssl/4WS_MainFW/commit/d4df22d) と旧ステアの [cfa65bc](https://github.com/ibis-ssl/4WS_G474_Controller/commit/cfa65bc) を比較し、対応する差分を適用した。app_steer_update.cとboot_main.cのGit blobは各移行元と一致した。Atlas固有のステア更新経路で、共通パケットとOrionに変更はない。

Mainは消去・全体確定の要求、独立ブートは処理済みの応答を、CAN未送信が確定した場合だけ再投入する。詳細は[Mainの更新手順](../../../atlas/main/doc/atlas_update.md)と[ステアのCAN仕様](../../../atlas/steer/doc/can_protocol.md)を参照。

- Mainの `Script/test_drivers.py` で66件合格。初回の調停負けと、送信済み・結果不明で450 ms遅延した応答を模擬した。`Script/build_atlas.ps1` でブートとA/Bをビルドし、アプリは117512、117516バイト。
- ステアのDebug・Releaseをビルドした。Releaseのブートは変更前の12596バイトから12816バイトになり、旧リポジトリの修正済みReleaseとSHA-256が一致した。`Script/test_dual.ps1` のC試験とPython 247件、`Script/test_fw_update.ps1` の更新試験とPython 8件が合格した。
- 追加の一時ホスト試験ではsendReplyを抽出し、時刻・DWT・FDCANを模擬した。送信成功、連続未送信、3回目成功、結果不明、保留期限切れ、空きなし、投入失敗、完了と取消の同時成立の8条件で、回数・待ち時間・取消を確認した。

実機のブートとの一致は未確認。旧ブートからの更新には両基板それぞれで[ST-Linkによる初回導入](../../../atlas/steer/doc/guides/development.md)が必要。C610帰還中の消去・全体確定の要求と応答、欠落率は実機で未検証。

旧リポジトリの保管ログに取り込み先を追記した。0番機のJ15更新ログは旧ブートでの欠落と復旧の比較に使うため残した。保管への移動はない。

## Atlas 0番機のMain更新（2026-12-27）

- セットアップ　Windows開発PC、robots `c6e0e94` のMain A/B、atlas-00（192.168.20.100）、Cubie A7Z、J15 SPI2。全輪を浮かせて固定し、操作停止と給電維持を担当者に確認した。

既存の更新ツールの接続ユーザー、作業ディレクトリ、実行ユーザーを実行時だけibisに合わせ、MainのA/Bアプリだけを渡した。事前照合で確定済みのB（世代44、CRC32C 95CAB840）を確認し、Bを保持してAに書き込んだ。

Aは世代45、ビルドID 1798297813、117512バイト、CRC32C 036061D7。仮起動と確定の両方で周辺起動成功。再照合でAがSAME、更新対象なし。atlas-spi復帰後に停止指令の応答番号とCRCを10件確認した。左右ステア（D5691CA2）と電源（92B637C5）の版は変わらず、Subと全ブートも書き込み対象外。走行・キックとステア更新時の再送試験は未実施。走行前に操舵の初期化キャリブレーションが必要。
