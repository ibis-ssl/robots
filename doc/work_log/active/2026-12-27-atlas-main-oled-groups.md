# Atlas Mainのマウス表示をPowerへ移し分類7をCommandに変更

- 作業日　2026-12-27
- セットアップ　Windows開発PC、robots 78588adに表示変更を適用。Atlas 0番機、A7Z atlas-00、J15 SPI2、Main A世代47から更新。停止指令のみ。走行試験なし。

[作業ログ一覧](../../work_log.md)・[ページ構成](../../../atlas/main/doc/design/oled_page_plan.md)

SW7の0～2で5.4 MOUSE、5.5 MOUSE ODOM、6.1 ATLAS SUB、7.1 COMMAND LINKとした。Script/test_drivers.pyで全30画面、Sub単独ページの循環、方位無効・期限切れ、SPI異常数を確認した。Script/build_atlas.ps1でRelease A/Bを作成。ログは開発PCの tmp/pages-host.log と tmp/pages-build.log。

転送物のSHA-256を照合し、計画でMainのみを確認。B世代48（1798305387、CRC32C A5F4CF2A、118388 B）の仮起動・確定後、再照会でconfirmedとreadyを確認。Sub・Power・ステア・ブートは変更なし。atlas-spi復帰と停止指令応答10件を確認。実画面の目視は未実施。ログは tmp/oled-ef6e7bbc9f.log、tmp/oled-c88690aa8b.log、tmp/oled-a6a7fd2296.log。

設計案の記録を保管に移した。世代47の試験記録はマウス、SPI、Sub照会の検証条件を再利用できるため維持した。
