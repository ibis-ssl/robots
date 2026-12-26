# Atlas CANへPCツールを移行し、1基板M0/M1を実機確認

2026-11-18。対象はDualDCMotorDriver_V4の1基板2ステア。ユーザーからM0/M1とも駆動可能と回答を得て実施した。Mainは接続せず、PC-CANRushを代役とした。

## 構成と変更

- ST-Link `002D00373033510635393935`、CANRush COM12、UID `[4849698,1412452372,540030030]`。MCU STM32G474、128 KiB、3.27 V。Releaseはno-motor OFF、DebugはON。
- 旧RTT/共通駆動RPCから、通常CANの500 Hz指令・帰還、10 Hz基板制御、1 Hzキャリブレーション/温度通知へPC GUI/CLIを移行した。Flash board_idを照合し、2基板は0/1を期待する。旧更新offset 0/16とは別。
- 同じCANRushは単一受信スレッドで共有し、通常帰還・キャリブレーション通知・保守応答を分離する。0x000は全接続へ配送。GUI描画や保守照会と送信ワーカーを分離した。
- RTTは0/1/9の読出しだけ。GUIにLUT取得・ID保存を追加。RTTでは駆動とリセットを無効にし、接続/切断でもCANへ停止を送らない。
- PC側は切断・送信停止・帰還停止時に保留指令を破棄する。再接続で再生しない。同一基板の同時動作は同じモードにそろえる。
- AI試験はすべて公開`LiveBackend(..., automatic_test=True)`から実施した。初回/駆動後30秒待機をPCで保持し、Duty/角度は最大3秒、初期化は全体最大30秒。初期化の各区間はFWが進める。

## Flashと個体設定

最初にReleaseとBootを書き込み、設定保持を照合した。バックアップは`Script/log/flash_backup/20261118_195916_427456`。保持SHA256は`2a32d9a94209e87b46358ff2151efee07dea13d3171a3dfb4331dede6e060479`。
実機は旧V3設定で、有効軸0・commissioned 0・保存電流上限0・board_id未設定だった。UID確認後に保守RPCでboard_id=0、両軸保存上限0.5 A、有効軸mask=3、commissioned=1を明示保存・再起動・読戻しした。軸のCPRとLUTは維持した。

初回M0初期化はerror4で停止した。正DutyでAB count増加・生SPI角度減少となり、既存のモーター極性+1と探索方向が合っていなかった。幅の符号検査を緩和せず、停止中の極性設定op36と読戻しBOARD28/29を追加した。
追加FWを書込み、設定保持SHA256 `d7635d8aa74466a17abb288ad676caf48eec11463c88e955ba0edd58ecd9f0d0`を確認した（バックアップ`Script/log/flash_backup/20261118_200930_991063`）。
両軸をop36 value4（磁気+1、AB+1、モーター−1）へ保存・再起動した後、初期化は両軸とも正常に完了した。極性はこの実機の個体設定であり、全基板の既定値は変えていない。

## 実機結果

試験入口は`Tool/diagnostics/atlas_motion_check.py`。全JSONは`Tool/log/atlas_validation/`、生CANと状態ログは各JSONの`logging`が示す`%LOCALAPPDATA%/dual-debug/logs/20261118/`に保存した。

| 試験 | JSON名 | 結果 |
|---|---|---|
| 接続・無出力帰還 | `20261118T110507Z_observe_M0.json` | 約4.2秒で2134帰還、出力指令0件、エラーなし |
| M0 Duty 5%、0.25 A、0.5秒（修正前） | `20261118T110531Z_duty_M0.json` | 回転・停止確認。ただし送信約66 Hz。WindowsのEvent.wait分解能が原因で高分解能sleepへ修正 |
| M1 Duty 5%、0.25 A、0.5秒 | `20261118T110611Z_duty_M1.json` | 250指令、最大送信間隔6.94 ms。回転・停止、エラーなし |
| M0初期化（極性修正前） | `20261118T110630Z_initialize_M0.json` | error4、両軸FAULT。失敗結果も保存 |
| M0初期化（極性修正後） | `20261118T111226Z_initialize_M0.json` | 端探索・中立復帰完了、初期化有効、coast |
| M1初期化（極性修正後） | `20261118T111248Z_initialize_M1.json` | 端探索・中立復帰完了、初期化有効、coast |
| M0角度+5°、0.25 A、上限10%、0.5秒 | `20261118T111316Z_angle_M0.json` | 停止後SPI帰還+5.04°、241指令、最大間隔3.81 ms |
| M1角度+5°、同条件 | `20261118T111327Z_angle_M1.json` | 停止後SPI帰還+5.21°、250指令、最大間隔10.58 ms |
| M0/M1同時Duty +5/−5%、0.25 A、0.5秒 | `20261118T111412Z_pair_M0.json` | 両軸変位、両軸停止。247指令、最大間隔10.43 ms |
| 出力指令途絶・復帰、M0 | `20261118T111452Z_output_timeout_M0.json` | 基板制御継続のまま出力を止め、220 ms後Duty0。再送後4.9%、エラーなし |
| 基板制御途絶・復帰、M1 | `20261118T111502Z_control_timeout_M1.json` | 出力指令継続のまま基板制御を止め、650 ms後Duty0。再送後4.9%、エラーなし |

通信途絶試験は1回の3秒以内の有界試験で、対象の送信予約だけを抑止してFWの期限と自動復帰を確認した。上記220/650 msは確認時刻であり、100/500 ms境界の実測精度を主張しない。厳密な境界はホストC試験で確認する。
Windows上のPython送信は500 Hz目標であり、ハードリアルタイムではない。M1角度/同時Duty試験では10 ms超の間隔が各1回あったが、100 msのFW期限には達していない。

実機CAN接続のGUIをオフスクリーン描画し、両軸の角度・電流・AB・SPI・初期化済み表示を確認した（`build/atlas_gui_live.png`、`build/atlas_gui_read.log`）。この表示試験では出力指令0件、約8.7秒で4343帰還。限定RTTから両軸256要素のLUTを読み、CANの帰還取得が継続した。現行LUTは未キャリブレーションで、キャリブレーション通知の追加構成フラグはfalse。

![CAN実機接続・両軸停止中のGUI](../../assets/atlas_pc_live_20261118.png)

RTTの状態ポーリングも実機で確認し、読出し専用・エラー0・更新経過約21 msを確認した（`build/atlas_rtt_read.log`）。CANからLUTを開く場合もUID一致を要求し、別基板のST-Linkから取得しない。FW書込み要求でCANはcoast・指令破棄・接続解放し、終了後に駆動を再生せず接続する。RTTは要求時に解放し、再接続は明示操作とした。

## 成立範囲

最終検証は`Script/test_dual.ps1`のC試験群・Python 291件が成功（`build/atlas_tests_final.log`、終了コード0）。Debug/Releaseビルドも成功し、それぞれno-motor ON/OFFを確認した。書込み済みRelease BINのSHA256は`0db20084b7b45a23be5c8be56a258a65781dd22025394b9d4c077e79d6c36e00`。現行Markdownから生成したHTMLの一致とリンク検査も成功した。
最終PC版でもCAN GUI・両軸LUT読出しを再確認し、出力指令0件・4349帰還・エラー0だった（`build/atlas_gui_read_final.log`）。

PCの2基板構成・ID分離・片側切断・全停止・AI期限/冷却・RTT非駆動はホスト試験対象。実機は1基板のみで、2基板同時接続とMain/C610/電源混在時の帯域・最悪遅延は未検証。
小角動作は機能確認であり、角度精度・再現性・バックラッシュ・熱・耐久の合格判定ではない。NTCは未実装。0.25 A設定時のIPROPI受信は確認したが、電流プローブとの同時比較や電流制限精度は未検証。
終了時は両軸coast、エラー0。保存設定はboard_id0、有効両軸、commissioned、上限各0.5 A、極性各4。初期化値はRAMで、MCUリセット後は再初期化が必要。
