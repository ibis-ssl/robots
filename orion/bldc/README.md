# Orion_F303_BLDC

[FW共通](../../doc/board_rules.md#全基板)・[対象基板の条件](../../doc/board_rules.md#orion-bldc)・[開発の進め方](../../doc/development.md)・[記録と整理](../../doc/work_log_rules.md)・[作業ログ](../../doc/work_log.md)・[保管一覧](../../doc/work_log/archive/README.md)

STM32F303で2モーターを駆動する基板です。左右で同一FWを使い、Flashの基板IDでCANの担当を区別します。速度制御の出力は電圧指令です。作業場所は `orion/bldc/` です。

| 作業 | 参照先 |
| --- | --- |
| 基板と配線を確認 | [ハードウェア仕様](doc/hardware_spec.md)・[基板資料](../hardware/README.md) |
| 速度制御とテレメトリの確認 | [主ループとCAN送信](doc/overview.md#1ms制御ループの処理順)・[PCのCANドライバ](doc/overview.md#pc用can低層ドライバ) |
| 作業環境とビルド | [解析用DB](doc/overview.md#vs-codeでのコードブラウズ)・[ビルド手順](doc/overview.md#ビルド手順cli)・[シミュレーション](sim/README.md) |
| 稼働中の機体の保守 | [CM4経由の更新](../../doc/firmware_update.md#orionの照会と差分更新)・[ブートと更新領域](doc/overview.md#can-ota更新) |

モーターは[MAD Motor EEE 4006](https://store.mad-motor.com/products/mad-4006-eee-brushless-motor-for-the-long-range-inspection-drone-mapping-drone-surveying-drone-quadcopter-hexcopter-mulitirotor)のカスタム品（200 kV／300 kV）。個体の仕様は搭載品で確認してください。
