# Atlas MainのOLEDにマウスオドメトリ、SPI異常累計、Subの版とCRCを追加

- 参照範囲　マウスとSPIの試験条件は有効。FW表示は[日付と版の導入](2026-12-27-fw-version.md)前の記録。世代48からマウスは[5.4と5.5](2026-12-27-atlas-main-oled-groups.md)に移動した。
- 作業日　2026-12-27
- セットアップ　Windows開発PC、robots 64257dcから変更。Atlas 0番機、静止、通常給電、SW5解放、操作停止。A7Z（ibis、192.168.20.100）、J15 SPI2、SubのST-Link VCP COM167、2 Mbps。Main B世代46（1798304337、964B9543）からMainのみ更新。

[作業ログ一覧](../../work_log.md)・[OLED操作と表示](../../../atlas/main/doc/design/local_modes_oled.md)

## 表示と照会

6.3は既存の6.2を維持して追加。PC帰還と同じ補正後の累積位置と最新の1受信分の変位をmmで表示する。7.1はSPIチェックサム不一致累計を上位指令の拒否数から分けた。9.1ではMainの日時を1行にまとめ、C610の固定N/A行を省いてSubのビルドIDとCRC32Cを追加。表示中にCAN1でノード4への読取り専用照会を行い、周辺FW更新中は停止する。既存の診断経路とJ15の形式は変更なし。

## 試験

- MainのScript/test_drivers.pyが合格。OLEDモックでチェックサム異常の注入、位置14.10 mmと直近変位−7.05 mm、方位無効と期限切れ、Sub版・CRCと期限切れを確認。別バス、識別応答、重複・遅延応答は採用しない。電源とステアの表示も確認した。開発PCの tmp/oled-host-final.log。
- Script/build_atlas.ps1でA/Bを作成。照会・計画でMainのみを選択し、転送物のSHA-256を照合。スロットA（世代47、1798304881、CB5AF78D、118392 B）で仮起動・確定。再照会でconfirmed、ready、Sub 1798304289（6D3B9E97）、atlas-spi復帰と停止指令応答10件を確認。Sub、ステア、電源、ブートは変更なし。ログは tmp/oled-46955e0c49.log と tmp/oled-287b4ba4b1.log。
- 更新後の tmp/ir-020930.txt でPWM表示1500 µs、ESC eRPM 0、TEC・REC・Bus-Off 0。静止時のPC帰還4秒間500件の全件でCRCとオドメトリ・直近変位・品質の有限値を確認した（tmp/oled-mouse.csv）。実画面の目視、実移動時の距離精度、9.1からの実機照会は未確認。走行試験なし。

11月21日の起動照合、12月25日のJ15制御、12月27日のESC表示の各記録は既存機能の条件と結果を参照できるため維持した。
