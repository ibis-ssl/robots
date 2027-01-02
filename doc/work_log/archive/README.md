# 保管した作業ログ

仕様変更や作業完了で通常の開発から外した記録です。当時の条件を調べる場合にのみ参照してください。現在の運用は[全体構成](../../overview.md)から確認できます。

[アクティブな作業ログ](../../work_log.md)・[整理の手順](../../work_log_rules.md)

| 日付 | 作業 | 保管理由 |
| --- | --- | --- |
| 2026-12-27 | [Atlas MainのOLEDページ構成とデータ配置の基準を整理](2026-12-27-atlas-main-oled-plan.md) | 世代48でページ移動とCommandへの改称を実装済み |
| 2026-12-26 | [基板別の開発ルールと作業記録の統合](2026-12-26-board-rules.md) | 8基板の旧記録の統合が完了し、FWの適用条件と記録先を再整理したため |
| 2026-12-26 | [開発ルールと作業ログの整理](2026-12-26-log-management.md) | 初回のログ分割とリンク検査の導入が完了し、文書と検査の運用を更新したため |
| 2026-12-26 | [Orionのボール認識調整と7番機の確認](2026-12-26-calibration.md) | 機体側での一時試行を扱う記録 |
| 2026-12-26 | [Orion 7番機のカメラ座標の小数精度](2026-12-26-coord-precision.md) | 整数形式との併用時の通信試験 |
| 2026-12-26 | [Orion 7番機の共通座標表示の有効化](2026-12-26-coord-display.md) | 原画像座標の選択と整数形式を含む試験 |
| 2026-12-26 | [共通カメラ座標の利用先の確認](2026-12-26-coord-consumers.md) | 整数座標の利用状況調査 |
| 2026-12-26 | [Orion 7番機の通常制御中の撮影モード切り替え](2026-12-26-camera-control.md) | V4L2直接取得と固定小数点化の前の試験 |
| 2026-12-26 | [カメラ配信の再接続時に撮影モードのボタンを更新](2026-12-26-viewer-reconnect.md) | 通常制御中に切替を禁止していた設定 |
| 2026-12-26 | [Orionのカメラ高速化とAtlasの推奨設定](2026-12-26-camera-pipeline.md) | 通常制御中の切替対応前の試験 |
| 2026-12-26 | [Orion 7番機の画像処理高速化試験](2026-12-26-camera-bench.md) | 処理方式選定時の比較 |
| 2026-12-26 | [Orion 7番機の切り替え時間短縮](2026-12-26-mode-timing.md) | V4L2直接取得の導入前の計測 |
| 2026-12-26 | [ビューアーからの撮影モード切り替え](2026-12-26-viewer-modes.md) | 単独起動に限定したモード切替 |
| 2026-12-26 | [Orion 7番機の1 m静止球の検出](2026-12-26-ball-1m.md) | 960×540と320×240での検出 |
| 2026-12-26 | [Orion 7番機のカメラ接続](2026-12-26-camera-startup.md) | カメラ単独起動時の接続手順 |
| 2026-12-26 | [Orion 7番機のフルHD出力上限と配信速度](2026-12-26-fhd-stream.md) | フルHD配信と320×240の試験 |
| 2026-12-26 | [Orion 7番機のフルHD縮小デコード試験](2026-12-26-fhd-decode.md) | フルHD縮小経路の試験 |
| 2026-12-26 | [Orion 7番機の解像度と撮影範囲](2026-12-26-field-of-view.md) | 撮影モード決定前の比較 |
| 2026-12-26 | [Orion 7番機の露出とボール検出](2026-12-26-exposure.md) | 320×240での測定 |
| 2026-12-26 | [GitHub Actionsの移行](2026-12-26-actions.md) | 移行当時の権限設定と廃止した管理ツールの検証 |
| 2026-12-26 | [FW・SBC・PCツールと基板資料の配置](2026-12-26-import.md) | 移行完了。移行元一覧を保存 |
| 2026-12-26 | [SBC全体構成図](2026-12-26-sbc-diagram.md) | 構成図の作成履歴 |
| 2026-12-26 | [電源基板の配置とSBCの図解](2026-12-26-power-layout.md) | 図と配置の検討段階 |
| 2026-12-26 | [公開範囲とSBCの処理分担](2026-12-26-publication.md) | 配置決定前の調査 |
| 2026-12-26 | [移行先の準備](2026-12-26-migration-plan.md) | 移行完了。初期の配置案を含む |

## 基板別の記録

| 日付 | 作業 | 保管理由 |
| --- | --- | --- |
| 2026-12-25 | [Atlas SubのCAN転送と復旧](2026-12-25-atlas-sub-recovery.md) | ESC設定機能の追加前の試験 |
| 2026-12-20 | [Atlas Mainの電源・ステアの更新とCAN再送](2026-12-20-atlas-main-ofw.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-20 | [Atlas Mainの絶対方位と警告・再起動](2026-12-20-atlas-main-mode.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-20 | [Atlas MainのMode 5の反転と巻き戻し](2026-12-20-atlas-main-reverse.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-19 | [Atlas Mainの電源帰還とブザー](2026-12-19-atlas-main-buzzer.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-19 | [Atlas Mainの連続旋回と操舵端の動作](2026-12-19-atlas-main-turn.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-19 | [Atlas Mainの極座標制御と舵角帰還](2026-12-19-atlas-main-polar.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-19 | [Atlas Mainの操舵制限と移動計測](2026-12-19-atlas-main-steer.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-19 | [Atlas Mainのステアの温度帰還と更新用RAM](2026-12-19-atlas-main-temperature.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-19 | [Atlas MainのOLEDとLEDの表示](2026-12-19-atlas-main-display.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-18 | [Atlas Mainの方位維持と基板更新](2026-12-18-atlas-main-imu.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-18 | [Atlas MainのJ13の通信と操作](2026-12-18-atlas-main-atlas-update.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-13 | [Orion MainのVision方位補正のレビュー](2026-12-13-orion-main-vision-yaw-review.md) | 仕様整理時の文書とレビューを保存 |
| 2026-12-13 | [Atlas Mainの方位補正](2026-12-13-atlas-main-yaw.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-13 | [Atlas MainのJ13の通信と操作](2026-12-13-atlas-main-feedback-sync.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-11 | [Atlas Mainの操舵初期化](2026-12-11-atlas-main-init.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-11 | [Atlas MainのJ13の通信と操作](2026-12-11-atlas-main-j13-uart-direction.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-12-10 | [Atlas MainのJ13の通信と操作](2026-12-10-atlas-main-cm4-uart-swap.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-11-29 | [Atlas MainのJ13の通信と操作](2026-11-29-atlas-main-cm4-uart.md) | AtlasのSBC接続をJ15 SPI2に統一したため |
| 2026-11-22 | [Atlas Mainの車体シミュレーターの移植](2026-11-22-atlas-main-chassis-sim-migration.md) | 単体シミュレーター削除済み |
| 2026-11-21 | [Atlasステアの初期の電流制限](2026-11-21-atlas-steer-atlas-init-current.md) | 初期化時の上限を12月に変更 |
| 2026-11-21 | [Atlas Mainの電源の初期接続とKeepalive](2026-11-21-atlas-main-power-board-live.md) | 電源のCAN2固定前の記録 |
| 2026-11-20 | [Atlas Mainのモーターデバッグ](2026-11-20-atlas-main-motor.md) | 基板統合前の構成・手順の記録 |
| 2026-11-18 | [Atlasステアの初期の電流制限](2026-11-18-atlas-steer-atlas-limits.md) | 初期化時の上限を12月に変更 |
| 2026-11-17 | [Atlas Mainとステアの仕様分担の整理](2026-11-17-atlas-main-specs.md) | SPI導入前の実装差を含むため |
| 2026-11-14 | [Atlasステアの診断画面・計測ログと冷却](2026-11-14-atlas-steer-dual-v4-cooling-policy.md) | V4導入時の設定と診断ツールでの試験 |
| 2026-11-14 | [Atlasステアの両軸制御・設定と書き込み](2026-11-14-atlas-steer-dual-v4-10hz-both-axes.md) | V4導入時の設定と診断ツールでの試験 |
| 2026-11-14 | [AtlasステアのFault診断と解除](2026-11-14-atlas-steer-dual-v4-fault-analysis-213955.md) | V4導入時の設定と診断ツールでの試験 |
| 2026-11-13 | [AtlasステアのV4の初期実装と動作試験](2026-11-13-atlas-steer-dual-v4-work-summary.md) | V4導入時の設定と診断ツールでの試験 |
| 2026-11-12 | [AtlasステアのV4の初期実装と動作試験](2026-11-12-atlas-steer-dual-v4-duty-debug.md) | V4導入時の設定と診断ツールでの試験 |
| 2026-11-11 | [AtlasステアのV4の初期実装と動作試験](2026-11-11-atlas-steer-dual-v4-implementation.md) | V4導入時の設定と診断ツールでの試験 |
| 2026-10-20 | [Orion Mainの文書整理と導入時の仕様](2026-10-20-orion-main-documentation.md) | 仕様整理時の文書とレビューを保存 |
| 2026-10-20 | [Atlas Mainの仕様集約と文書整理](2026-10-20-atlas-main-specs.md) | 基板統合前の構成・手順の記録 |
| 2026-10-18 | [Orion Mainの共通仕様のレビュー](2026-10-18-orion-main-specs-consolidation-review.md) | 仕様整理時の文書とレビューを保存 |
| 2026-10-10 | [Atlas Mainの表示・LED・スイッチ試験](2026-10-10-atlas-main-panel.md) | 基板統合前の構成・手順の記録 |
| 2026-10-10 | [Atlas MainのVS Code設定](2026-10-10-atlas-main-vscode.md) | 基板統合前の構成・手順の記録 |
| 2026-10-09 | [Atlas Mainの起動ブザー](2026-10-09-atlas-main-buzzer.md) | 基板統合前の構成・手順の記録 |
| 2026-10-09 | [Atlas MainのCAN VIO修正と受信](2026-10-09-atlas-main-vio.md) | 基板統合前の構成・手順の記録 |
| 2026-10-08 | [Atlas Mainの表示・IMU・CANの初期確認](2026-10-08-atlas-main-io.md) | 基板統合前の構成・手順の記録 |
| 2026-09-14 | [Atlas Mainの制御割り込み](2026-09-14-atlas-main-irq.md) | 基板統合前の構成・手順の記録 |
| 2026-09-13 | [Atlasステアの車体モデルの検証](2026-09-13-atlas-steer-simulation.md) | 単体シミュレーター削除済み |
| 2026-09-13 | [Atlas Mainの初期構成とドライバ](2026-09-13-atlas-main-initial.md) | 基板統合前の構成・手順の記録 |
| 2026-08-26 | [Orion BLDCの初回導入と並列更新](2026-08-26-orion-bldc-init.md) | 基板統合前の構成・手順の記録 |
| 2026-08-25 | [Orion Subの初回導入と故障注入](2026-08-25-orion-sub-boot.md) | 初回導入時のFlash配置・消去試験を含むため |
| 2026-07-28 | [Atlas旧ステアの起動・PWM・計測](2026-07-28-atlas-steer-startup.md) | 1軸構成のため |
| 2026-07-28 | [Atlas旧ステアの減速比とギアの確認](2026-07-28-atlas-steer-gear.md) | 1軸構成のため |
| 2026-07-27 | [Atlas旧ステアの出力方向・制限と文書整理](2026-07-27-atlas-steer-motor.md) | 1軸構成のため |
| 2026-07-27 | [Atlas旧ステアのRTTと校正値の保存](2026-07-27-atlas-steer-rtt.md) | 1軸構成のため |
| 2026-07-27 | [Atlas旧ステアのMA732の補正](2026-07-27-atlas-steer-encoder.md) | 1軸構成のため |
