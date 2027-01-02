# Orion Power

[FW共通](../../doc/board_rules.md#全基板)・[対象基板の条件](../../doc/board_rules.md#atlasとorionの電源とキッカー)・[開発の進め方](../../doc/development.md)・[記録と整理](../../doc/work_log_rules.md)・[作業ログ](../../doc/work_log.md)・[保管一覧](../../doc/work_log/archive/README.md)

Orionの電源・昇圧・キッカーとADNS3080を制御するSTM32F303CBT6用FWです。作業場所は `orion/power/` です。

- [共通の動作条件とCAN](../../doc/power/overview.md)・[ハードウェアと保護](../../doc/power/hardware_spec.md)・[Orionの基板資料](../hardware/README.md)
- [開発ビルドと初回導入](../../doc/power/README.md)・[通常更新はCM4経由](../../doc/firmware_update.md#orionの照会と差分更新)
- [メインループ](Core/Src/main.c)・[CAN送信](Core/Src/can.c)・[マウス読み取り](Core/Src/adns3080.c)・[アプリの版](VERSION)
