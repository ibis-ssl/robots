# G474_SWCLDvier — 文書の入口


FWとPCツールはAtlas通常CAN・限定RTTに対応する。
対象は **DualDCMotorDriver_V4、1基板2ステア（M0/M1）**。旧1ステアの配線・CAN・設定・運転条件を適用しない。
STM32G474、168 MHz、TIM6の2 kHz制御。`uv run dual-debug-gui` で2基板4ステアの操作画面が開く。

## 次回はここから読む

1. [現行FW仕様](fw_spec.md)：現在の動作・設定・保護条件。
2. [実装・検証計画](implementation_plan.md)：未解決事項の唯一の一覧。優先順位・再開条件・確認方法。
3. [GUI・CLI操作](guides/debug_gui_cli.md) / [ログ採取・解析](guides/logging.md)：実行手順。

## 文書の分類

| 分類 | 内容 |
|---|---|
| 現行仕様 | [FW](fw_spec.md)、[アーキテクチャ](architecture.md)、[CAN](can_protocol.md)、[共通RPC](dual_v4_debug_rpc.md)、[機構](mechanical_parameters.md)、[回路](hardware_dual_dc_motor_driver_v4.md)、[回路図PDF](../../hardware/steer/schematic.pdf) |
| 手順 | [GUI/CLI](guides/debug_gui_cli.md)、[開発・書込み](guides/development.md)、[保守](guides/maintenance.md)、[ログ](guides/logging.md) |
| HTML参照 | [CAN / RTTプロトコル資料](communication_protocol.html)。数値・条件の正本は上のMarkdown仕様 |
| 設計 | [設計資料一覧](design/README.md)。採用した理由と未採用案を区別する |
| ロボット共通仕様 | [specs](../../../specs/README.md)。[Atlasの責務・互換設計](../../../specs/common/atlas_can.md)と[MainFWのCAN詳細](https://github.com/ibis-ssl/4WS_MainFW/blob/main/doc/design/atlas_can.md)を区別。Main/ステアへの実装は未完了 |
| 履歴 | [実装・調査・検証記録](records/README.md)。本文の数値・未対応は記録当時の状態 |
| 証拠 | [検証サマリーと保管方針](validation/README.md)、[ログSchema](dual_debug_log.schema.json) |
| 補助資料 | [シミュレーター・他機器の参考](reference/README.md) |
| 旧構成 | [旧1ステア・初期確認](archive/README.md)。現行仕様として使用しない |

## 現在地

M0の初期化・小角度制御、電流の連続取得、SPI待ち判定修正を実機確認済み。
M1の機構調整とその後の実駆動、電流・角度精度、長時間負荷の確認は完了していない。
詳細な課題は [実装・検証計画](implementation_plan.md) だけで更新する。
直近の根拠は [2026年11月の記録](records/2026-11/README.md) から参照できる。

文書の追加先・更新方法は [文書管理方針](README.md) を参照する。
