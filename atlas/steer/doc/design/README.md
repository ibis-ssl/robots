# 設計資料と参考資料の区分

**現行仕様は[2ステアFW仕様](../fw_spec.md)。** 設計案や参照元の数値を、そのまま採用済みの仕様として扱わない。

## 現行の契約

- [2ステア全体像](../overview.md)
- [アーキテクチャ](../architecture.md)、[CAN](../can_protocol.md)、[デバッグRPC](../dual_v4_debug_rpc.md)
- [回路仕様](../hardware_dual_dc_motor_driver_v4.md)、[機構パラメーター](../mechanical_parameters.md)
- [開発・更新](../guides/development.md)、[GUI・CLI](../guides/debug_gui_cli.md)
- [V4 基板のLED表示](led_patterns.md)

## 2ステア化の設計検討記録

- [接地校正と外乱推定による出力制限](ground_homing_observer.md)（MOT-04、未実装）

- [Atlas CANへの移行とFW対応範囲](atlas_can_id_allocation.md)：CAN割当・wire詳細は[MainFWの設計](https://github.com/ibis-ssl/4WS_MainFW/blob/main/doc/design/atlas_can.md)、責務・互換性は[specs](../../../../specs/common/atlas_can.md)で管理。本repoは設定移行と実装差を管理。実装課題は[CAN-02](../implementation_plan.md)。

### 採用した設計・実装との対応

- [PWM同期の平均電流取得](dual_current_average_adc_timing.md)：設計と採用時の検討。現行の周期・有効性は[FW仕様](../fw_spec.md)、根拠は[平均電流検証](../records/2026-11/dual_v4_average_current_validation_20261114.md)。
- [永続ログ設計](debug_logging.md)：一部実装。現行手順は[ログ採取・解析](../guides/logging.md)、未対応は[LOG-01〜03](../implementation_plan.md)。設計要件を全て検証済みとは扱わない。

### 移行前の案・比較

- [FW設計方針](dual_axis_fw_policy.md)
- [階層状態設計](dual_axis_state_transitions.md)

これらは移行前の案を含む参考記録。現在の状態名、同時初期化、保護、通信契約は上の現行文書とコードを優先する。

## 補助調査・モデル

- [CAN帯域計算](can_bandwidth.md): 当時の送信周期による参考計算。現在のGUI要求/応答負荷の実測ではない。
- [Orion参照](orion_error_update_reference.md): 他プロジェクトの実装と旧G474との比較。現行V4の通信契約ではない。
- [M2006/C610公開仕様とモデル](m2006_c610_reference.md)、[C610の通信・実測](../reference/c610_can_control.md)
- [4WS摩擦制約の調査](fourws_friction_references.md)
- [機体シミュレーター設計](chassis_sim_implementation.md)、[操作](../reference/chassis_simulator.md): 削除済みツールの記録。

## 旧1ステア参考資料

旧キャリブレーションGUI、更新設計、1輪実機ブリッジ等は[旧1ステア参考資料一覧](../archive/single_axis/README.md)へ移動した。
現行の手順として使用しない。
