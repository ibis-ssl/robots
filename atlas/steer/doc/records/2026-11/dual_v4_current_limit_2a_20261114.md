> **履歴記録**：本文中の「現在」・数値・未対応事項は記録当時のもの。現行の条件は [FW仕様](../../fw_spec.md)、次回の課題は [実装・検証計画](../../implementation_plan.md) を参照。

# 電流制限の初期値1 A・上限2 A

2026-11-14。M0/M1の手動Duty・角度操作・角度初期化について、GUI/CLIとデバッグセッションの電流制限初期値を1 A、設定上限を2 Aに統一した。初期化用と通常操作用の設定は独立する。設定のFlash自動保存は行わない。

FWの入出力境界・保守操作の上限も2 Aへ更新した。保守経路の初期化は1 Aを使用する。既存の保存設定は保持する。

初期化設定RPC op30は電流を11bit、探索Dutyをbit11..18、中立Dutyをbit19..26に格納する。機能照会を0x01000005に更新し、旧FWと新版ツールの接続を拒否する。

検証結果:

- Cテスト9構成、Python 225件に合格。初期化の2 A指定・2.001 A拒否、通常操作の2 A指定・上限超過拒否、GUIの初期値と最大値、DACの1 A／2 A変換を確認した。
- Releaseビルド成功。Flash 47,080 B、RAM 70,008 B。実機へ書込み済み。
- 書込み前後の保存設定SHA256は一致。バックアップは`Script/log/flash_backup/20261114_165147_030946/`。
- 実GUIからRTT経由でM0初期化1 A・M1初期化2 Aを送信し、FW読戻し1 A／2 A、DACコード1861／3722、探索Duty10%／18%を確認した。
- PA2/PA3/PA8/PA9をGPIO Lowに固定して検証し、実駆動は行っていない。停止後のPWM停止・DACゼロを確認してGPIO設定を復元した。実負荷での電流制限精度は本検証の対象外。

ログは`build/current2a_tests.log`、`build/current2a_release.log`、`build/current2a_flash.log`、`build/current2a_hardware.log`、`Tool/log/current2a_20261114/initialisation_results.json`。
