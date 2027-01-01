# Atlas 0番のMain v52更新とMobileVisionへの改名・観測入力の自動選択

- 作業日　2027-01-02
- セットアップ　robots ca8bc00から変更。Windows、STM32CubeCLT 1.21.0、Clang、Android SDK、WSL NDK r27d。全輪を浮かせて固定したAtlas 0番、Cubie A7Z、J15 SPI2、CAN1にSubとSteer 0、CAN2にSteer 1とPower v2。P20 Pro（HW-01K、Android 9）、Wi-Fi、黄色0番。

[作業ログ一覧](../../work_log.md)・[前回の手動走行比較](2027-01-02-atlas00-mouse-validation.md)・[計測手順](../../host_tools.md#手動走行の観測入力を選ぶ)・[MobileVision](../../../tools/mobile_vision/README.md)

## Mainの距離換算と更新

v51の床面距離はVisionの約94%だった。X/Yとも約0.352564からOrion 7番と同じ0.375586 mm/countへ変更。旋回補正はAtlasの取付位置（X約14.103 mm、Y 0 mm）を維持した。生値、RTT、車輪、Powerの1600 CPI設定は変更なし。ドライバ試験66件に合格し、80 countで30.04688 mmになること、旋回時の補正、OLED表示を確認した。

GUIを終了し、停止・安定給電の状態でRelease A/Bをビルド。ビルドID 89FE0034を照合してMainのみを更新した。

| ビルド | bytes | CRC32C | 実機 |
| --- | ---: | --- | --- |
| A v52 | 118660 | 131E2C56 | 未書込。Aにはv51（8DE85EFE）を保持 |
| B v52 | 118664 | 8CDA1291 | 起動・確定済み |

更新後の再照合はmain_b、confirmed、ready、更新候補なし。Sub v1（4BC63CEB）、Steer 2枚 v1（7F7A650E）、Power v2（8C50D327）は不変。照会・計画・更新・再照合の各回で通常中継に復帰し、停止帰還を各10件確認。追加受信は初回0.6秒でタイムアウトし、疎通と中継を確認後に2.5秒で313件の有効な帰還を取得。マウス品質108～114、異常コードなし、最終全輪0 rpm。

再起動後の操舵は未校正。走行前に固定中にR1を離し、スティック中立でOptionsを長押しして4軸の校正完了を確認する。v52の接地走行は未実施。次回は向き・速度を揃えた往復でVisionとの残差を確認する。

## MobileVisionと手動走行GUI

- Android表示名、APK名、PCビューアー、起動用cmd、ログ表示をMobileVisionに変更。Androidのパッケージ名、署名、鍵、従来のPCペアリングを維持。新しいCSVの入力名は `mobile-vision`。改名前の `home-ssl` は同じ入力を表す。通信仕様とCSV列は変更なし。旧名称で記録された実測ログは当時の比較用として現行一覧に残した。
- 通常版とVP版をビルド。P20 Proの既存アプリをVP版で上書きし、端末APKとビルドのSHA-256が一致。再ペアリングなしでWi-Fiビューアーを再開。ストリーム試験10件とビューアー試験4件に合格。
- GUIは既定で自動選択。競技用の指定チームとMobileVisionの黄色について対象IDを確認し、SSL Tracker、SSL-Vision / Vision Processor、MobileVisionの順に優先。上位の連続3件で切替、500 ms超の途絶で再選択。入力ごとに回帰窓を分け、切替前の推定値が新しい表示・記録に混ざらないようにした。手動固定も可能。関連ホスト試験50件に合格。
- 送信タイマーを停止したGUIでP20 Proを実受信。自動で黄色0番を選択し、位置310件、速度・加速度285件を記録。次に同じ実受信とPC内の試験用マルチキャスト（31006、31010）を併用し、MobileVision → SSL-Vision → SSL Tracker → MobileVision → Vision Processor → MobileVisionの切替を確認。位置426件、速度・加速度434件。いずれも指令0件、記録落ち0件。競技場の実カメラは未試験。
- 開発PCの `runtime/2027-01-02/atlas00/main52/` にビルド・更新記録、固定時の帰還（fixed）、自動選択（auto）、切替（switch）を保存。終了時は機体停止、通常中継稼働、操縦GUI終了、MobileVision WiFiとPCビューアー稼働。
