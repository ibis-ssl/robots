# G474_SWCLDvier — 2ステア駆動

[FW共通](../../doc/board_rules.md#全基板)・[対象基板の条件](../../doc/board_rules.md#atlasステア)・[開発の進め方](../../doc/development.md)・[記録と整理](../../doc/work_log_rules.md)・[作業ログ](../../doc/work_log.md)・[保管一覧](../../doc/work_log/archive/README.md)

**現行の対象はDualDCMotorDriver_V4のM0/M1、1基板2ステアです。** 旧1ステア構成は参考資料として保存し、現行の配線・通信・設定・運転手順には使いません。

通常CANで初期化するときは[ステアFWの探索・中立復帰・過電流保護](doc/fw_spec.md#標準の初期校正)を確認してください。[通常の操舵指令](doc/can_protocol.md)とは電流とDutyの設定方法が異なります。

- [全体像・文書一覧](doc/overview.md)
- [現行FW仕様](doc/fw_spec.md) / [開発・更新手順](doc/guides/development.md)
- [デバッグGUI・CLI](doc/guides/debug_gui_cli.md)
- [次回の作業一覧](doc/implementation_plan.md) / [ログ採取](doc/guides/logging.md)
- [ツール配置](Tool/README.md) / [Build・Flash入口](Script/README.md)
- [旧1ステア参考資料](doc/archive/single_axis/README.md)
- [ロボット共通仕様 specs](../../specs/README.md) / [Atlasの責務・互換設計](../../specs/common/atlas_can.md) / [MainFWのCAN詳細](../main/doc/design/atlas_can.md)

[共通仕様の取得と照合](../../doc/git_rules.md#specsの取得と照合)はrobotsのルートで行います。次の操作は `atlas/steer/` から実行します。

```powershell
uv run dual-debug-gui
```
