# 2026年11月のV4記録

本文は記録当時の状態。現行の課題は [実装・検証計画](../../implementation_plan.md)。

主な直近記録は [SPI修正](dual_v4_spi_wait_fix_20261114.md)、[UART診断](dual_v4_uart_fault_diagnostics_20261114.md)、[区切りレビュー](dual_v4_checkpoint_20261114.md)。

| 分類 | 記録 |
|---|---|
| FW・操作 | [初期化キャリブレーションの電流上限1.5 A 2026-11-21](atlas_init_current_20261121.md) |
| FW・操作 | [角度制御中のfloatゲイン反映と停止後の保存 2026-11-19](steering_gain_live_20261119.md) |
| FW・操作 | [ステア制御設定の実機書込みと自動保存 2026-11-19](steering_params_live_20261119.md) |
| FW・操作 | [同一CANバスの2基板・4軸実機確認 2026-11-18](atlas_two_boards_20261118.md) |
| FW・操作 | [探索20%・1 A、角度100%・既定1 Aへの変更 2026-11-18](atlas_limits_20261118.md) |
| 操作・GUI | [Atlas通常CANへPC移行・1基板M0/M1の実機確認 2026-11-18](atlas_pc_live_20261118.md) |
| FW・通信 | [Atlas CAN・限定RTTのFW実装とホスト検証 2026-11-18](atlas_can_fw_20261118.md) |
| FW・導入 | [シリアル指定なしの初回Flash実機確認 2026-11-18](initial_flash_20261118.md) |
| FW・導入 | [DualDCMotorDriver_V4 実装仕様](dual_v4_implementation.md) |
| FW・導入 | [DualDCMotorDriver_V4 モーターなし実機確認手順](dual_v4_no_motor_test.md) |
| FW・導入 | [20 kHz PWM版の書込み確認 2026-11-14](dual_v4_pwm20khz_flash_20261114.md) |
| FW・導入 | [V4 モーターなしFW 実機書込記録（2026-11-11）](verification_20261111_no_motor.md) |
| 区切り | [2026-11-14 作業区切り・残課題](dual_v4_checkpoint_20261114.md) |
| 区切り | [DualDCMotorDriver_V4 一連の作業結果](dual_v4_work_summary_20261113.md) |
| 操作・GUI | [約10 Hz更新・両軸同時操作 2026-11-14](dual_v4_10hz_both_axes_20261114.md) |
| 操作・GUI | [冷却制限の適用範囲変更 2026-11-14](dual_v4_cooling_policy_20261114.md) |
| 操作・GUI | [高密度GUIの実機統合と確認](dual_v4_dense_gui_live_20261114.md) |
| 操作・GUI | [V4 デバッグツールからのDuty駆動](dual_v4_duty_debug.md) |
| 操作・GUI | [GUI電流上限からDACまでの反映確認 2026-11-14](dual_v4_gui_dac_validation_20261114.md) |
| 操作・GUI | [FHD向けGUI試作：情報密度と異常表示](dual_v4_gui_density_prototype_20261114.md) |
| 操作・GUI | [2軸GUI / CLI 実装・実機確認 2026-11-14](dual_v4_gui_real_validation_20261114.md) |
| 操作・GUI | [AIデバッグの冷却待ちをCLIへ移管](dual_v4_host_cooldown_20261114.md) |
| 操作・GUI | [GUIからの初期化Duty・電流設定 2026-11-14](dual_v4_init_settings_20261114.md) |
| 操作・GUI | [GUIリアルタイム操作・自動接続 2026-11-14](dual_v4_realtime_gui_20261114.md) |
| 操作・GUI | [角度指令・中立移動の共通Duty上限](dual_v4_shared_duty_limit_20261114.md) |
| 操作・GUI | [V4 段階実装・実機確認](dual_v4_staged_validation.md) |
| 異常・ログ | [永続ログの実装と実機確認](dual_v4_debug_logging_validation.md) |
| 異常・ログ | [2026-11-14 21:39:55 JSTの停止解析](dual_v4_fault_analysis_20261114_213955.md) |
| 異常・ログ | [GUIの異常表示とMCUリセットによる復帰](dual_v4_fault_reset_20261114.md) |
| 異常・ログ | [SPI待ち判定修正と実機検証](dual_v4_spi_wait_fix_20261114.md) |
| 異常・ログ | [無回転時のセンサーFault：UART診断追加と実機確認](dual_v4_uart_fault_diagnostics_20261114.md) |
| 電流 | [DRV8231Aの電流制限仕様再確認 2026-11-14](drv8231a_current_regulation_review_20261114.md) |
| 電流 | [PWM周期内多点取得・平均電流の実機確認 2026-11-14](dual_v4_average_current_validation_20261114.md) |
| 電流 | [電流上限設定の最大1 A対応 2026-11-14](dual_v4_current_limit_1a_20261114.md) |
| 電流 | [電流制限の初期値1 A・上限2 A](dual_v4_current_limit_2a_20261114.md) |
| 電流 | [200 µH負荷と電流リミット下限の考察 2026-11-14](dual_v4_current_limit_rl_analysis_20261114.md) |
| 電流 | [電流センス連続取得の実機確認 2026-11-14](dual_v4_current_sense_validation_20261114.md) |

[移動前後のパス一覧](path_changes.json)。ファイル名と本文の試験条件は維持した。
