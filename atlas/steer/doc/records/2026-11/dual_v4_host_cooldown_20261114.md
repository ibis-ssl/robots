> **履歴記録**：本文中の「現在」・数値・未対応事項は記録当時のもの。現行の条件は [FW仕様](../../fw_spec.md)、次回の課題は [実装・検証計画](../../implementation_plan.md) を参照。

# AIデバッグの冷却待ちをCLIへ移管

2026-11-14。30秒の起動待ち・停止後冷却をFWから撤去した。GUI・通常CLI・通常制御では待機しない。AIデバッグにはCLIの`--automatic-test`を使い、Python APIでは`automatic_test=True`を指定する。FWは最大3秒の試験枠・初期化区間、通信リース、明示的な開始操作を引き続き管理する。

CLIの待ち時間はM0/M1別に管理する。冷却中は駆動指令を送らず拒否し、初期化のRESUMEも30秒待つ。冷却終了だけで通常駆動を再開しない。保存先は`%LOCALAPPDATA%/dual-debug/ai-cooldown.json`で、CLI再起動・再接続後も有効。別基板にも同じホストの待ち時間を適用する。駆動前には最大3秒の駆動枠と30秒を予約し、停止を観測できた場合はその時点から30秒とする。GUIはこの記録を参照しない。

FWのRPC op6は連続駆動許可の選択だけを担う。冷却残msフィールドは互換用に残し、常に0を返す。GUIの`--automatic-test`オプションは廃止した。AIの実機検証手順は`AGENTS.md`にも記載した。

検証:

- Cテスト9構成とPython 230件に合格。FWの起動直後・停止直後の再アーム、3秒打切り、冷却中の送信拒否、CLI再作成時の待ち時間保持、軸別管理、初期化区間の再開待ち、指令更新での試験枠延長拒否を確認した。
- Releaseビルド: Flash 46,748 B、RAM 70,008 B。実機へ書込み済み。
- 保存設定SHA256は書込み前後で一致。バックアップは`Script/log/flash_backup/20261114_170048_247359/`。
- 実機ではAI接続直後のFW冷却残0 ms、ホスト側約30秒、待機中の駆動拒否を確認した。待機終了後は入力ピンをGPIO Lowに固定し、初期化1 A／2 AのPWM・DAC反映を確認した。実駆動は行っていない。
- 停止後もFWの冷却残0 msとホスト側の待ち時間を確認し、PWM停止・DACゼロを確認してからGPIOを復元した。

ログ: `build/host_cooldown_tests.log`、`build/host_cooldown_release.log`、`build/host_cooldown_flash.log`、`build/host_cooldown_hardware.log`、`Tool/log/host_cooldown_20261114/initialisation_results.json`。
