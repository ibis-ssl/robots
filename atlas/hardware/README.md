# Atlasの基板資料

詳細は [AtlasHardware](https://github.com/ibis-ssl/AtlasHardware) の `PCB/` を参照してください。設計・修正時は[HWの参照先と編集先](../../doc/hardware_rules.md#参照先と編集先)と[物理配置の表示条件](../../doc/hardware_rules.md#配置検討の表示ルール)を確認してください。

設計元のフォルダは [AtlasHardware の基板一覧](https://github.com/ibis-ssl/AtlasHardware#基板プロジェクト)で確認できます。Main は `Atlas/mother_4steer_v3/`（ローカル管理）、Sub は `Atlas/AtlasSubBoard_V1/` です。IR は `Atlas没/AtlasIR_LED_V1/` の参考資料です。

外観図には基板の外形、部品配置、シルクを表示します。裏面図は裏側から見た向きです。

| 基板 | 回路図 | 外観 |
| --- | --- | --- |
| mother_4steer_v3 | [PDF](main/schematic.pdf) | [表](main/F.svg)・[裏](main/B.svg) |
| DualDCMotorDriver_V4 | [PDF](steer/schematic.pdf) | [表](steer/F.svg)・[裏](steer/B.svg) |
| AtlasSubBoard_V1 | [PDF](sub/schematic.pdf) | [表](sub/F.svg)・[裏](sub/B.svg) |
| AtlasIR_LED_V1 | [PDF](ir/schematic.pdf) | [表](ir/F.svg)・[裏](ir/B.svg) |
| CubieA7Z_Power_V1 | [PDF](a7z/schematic.pdf) | [表](a7z/F.svg)・[裏](a7z/B.svg) |
| ORION_boost_v4 | [PDF](power/schematic.pdf) | [表](power/F.svg)・[裏](power/B.svg) |

[ステアの端子割り当て](steer/PIN_ASSIGNMENT.md)と[A7Z給電基板のJ13](a7z/Pinout.md)を参照してください。

[ステア基板の外部エンコーダー接続](../steer/doc/hardware_dual_dc_motor_driver_v4.md#62-磁気エンコーダーコネクター)を参照してください。
