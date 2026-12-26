# G474_SWCLDvier — 2ステア駆動

[基板別の開発ルール](../../doc/board_rules.md)・[記録と整理](../../doc/work_log_rules.md)・[作業ログ](../../doc/work_log.md)・[保管一覧](../../doc/work_log/archive/README.md)


2026-11-18：FWは[Atlas CAN](doc/can_protocol.md)へ変更済み。旧駆動RPC向けPCツールは新FWの駆動に未対応。
**現行仕様はDualDCMotorDriver_V4のM0/M1、1基板2ステア駆動。** 旧1ステア構成は参考資料として保存し、現行の配線・通信・設定・運転手順には使用しない。

Atlas通常CANの初期化キャリブレーションでは、原点探索・中立移動ともに各軸の電流上限は保存値と1.5 Aの小さい方、Duty上限は20%。[初期化キャリブレーションの仕様](doc/fw_spec.md)

- [全体像・文書一覧](doc/overview.md)
- [現行FW仕様](doc/fw_spec.md) / [開発・更新手順](doc/guides/development.md)
- [デバッグGUI・CLI](doc/guides/debug_gui_cli.md)
- [次回の作業一覧](doc/implementation_plan.md) / [ログ採取](doc/guides/logging.md)
- [ツール配置](Tool/README.md) / [Build・Flash入口](Script/README.md)
- [旧1ステア参考資料](doc/archive/single_axis/README.md)
- [ロボット共通仕様 specs](../../specs/README.md) / [Atlasの責務・互換設計](../../specs/common/atlas_can.md) / [MainFWのCAN詳細](https://github.com/ibis-ssl/4WS_MainFW/blob/main/doc/design/atlas_can.md)

共通仕様はGit submoduleで参照する。取得後に以下を実行する。

```powershell
git submodule update --init --recursive
```

```powershell
uv run dual-debug-gui
```
