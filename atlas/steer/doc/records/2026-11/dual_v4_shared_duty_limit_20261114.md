> **履歴記録**：本文中の「現在」・数値・未対応事項は記録当時のもの。現行の条件は [FW仕様](../../fw_spec.md)、次回の課題は [実装・検証計画](../../implementation_plan.md) を参照。

# 角度指令・中立移動の共通Duty上限

2026-11-14。通常の角度制御にあった20%固定上限を撤去し、軸ごとの共通設定を使用する。初期化の中立移動も同じ値を参照する。範囲は0.1～80%、初期値20%。端探索Dutyは独立した0.1～20%（初期15%）のまま。

GUIの角度モードでは「Duty指令」欄を「Duty上限」として有効にする。初期化欄の「移動上限」と同じ値を同期表示する。初期化前・角度保持中・中立移動中も変更できる。設定の変更だけでは停止中の軸を始動せず、未送信の目標変更を破棄する。保持中の目標や駆動開始時刻は変更しない。Flashへ自動保存しない。

新規op32は上限permille（1..800）だけを変更し、echoを返す。AXIS14で共通上限を読める。op30のbit19..28も同じ上限であり、bit29..31は予約。通常角度指令と中立移動はFWの同一フィールド`angle_duty`を使う。機能照会を0x01000007へ更新した。

CLI例:

```powershell
uv run dual-debug --transport rtt --automatic-test shell
```

```json
{"op":"angle_limit","axis":0,"duty_limit":5}
{"op":"initialize","axis":0,"search_duty":15,"neutral_duty":5,"current":1}
{"op":"realtime","axis":0,"mode":"angle","value":10,"current":1,"duty_limit":5}
```

接続・冷却・初期化完了の確認は従来どおり必要。初期化用の`neutral_duty`は共通上限を設定する互換名。期限付きangleの`--duty-limit`、initializeの`--neutral-duty`/`--duty-limit`も対応する。

## 検証

- Cテスト9構成・Python 243件に合格。角度・中立での同一値参照、保持中の変更、始動しない設定更新、8%の最低Dutyより低い上限、80%の出力境界、軸独立、駆動期限の非延長を確認した。
- Release: Flash 46,976 B、RAM 70,016 B。実機へ書込み済み。保存設定SHA256は書込み前後で一致。バックアップは`Script/log/flash_backup/20261114_195322_221868/`。
- 全モーター入力PA2/PA3/PA8/PA9をGPIO Lowに固定し、GUI→CAN→FW→PWMへの反映を確認した。物理的なモーター駆動は行っていない。AI試験モードを使い、初回と試験間の30秒冷却・最大3秒枠を適用した。
- 探索10%は840 counts。中立移動上限5%は420 counts、移動中に3%へ変更すると252 countsになった。探索Dutyは変えていない。
- 角度制御も同じ3%で252 counts。保持中に7%へ変更すると588 countsになり、駆動枠の開始時刻は変わらなかった。
- 中立移動段階と完了後の角度基準をRAM上で模擬した。終了時に両軸停止、GPIO復元、MCUリセットによる検証状態の破棄を確認した。機械的な端探索完了・角度追従の検証ではない。

ログ: `build/angle_limit_tests.log`、`build/angle_limit_release.log`、`build/angle_limit_flash.log`、`build/angle_limit_hardware.log`、`Tool/log/angle_limit_20261114/results.json`。
