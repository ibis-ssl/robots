# 2基板・4軸デバッグGUI / CLI

対象はDualDCMotorDriver_V4。Mainの代わりにPC-CANアダプターを接続して操作する。Mainとの同時接続は行わない。駆動・初期化・停止はAtlas通常CAN、RTTは識別・状態・設定/LUT読出しに限定する。
仕様は[FW仕様](../fw_spec.md)、形式は[CAN](../can_protocol.md)・[保守/RTT](../dual_v4_debug_rpc.md)、実測は[実機記録](../records/2026-11/atlas_pc_live_20261118.md)を参照。

## 起動と接続

リポジトリルートで実行する。

```powershell
uv run dual-debug-gui
uv run dual-debug-gui --transport mock
uv run dual-debug --transport can --channel COM12 status
```

GUIは2基板4ステア構成で起動し、「4軸共通」タブを開く。引数なしでは、起動時に検出した各CANRushで保守offset 0/16を照会し、Flashの基板IDに対応するタブへUSB-CANを割り当てる。別ポートの保守照会は並行する。USBの接続順やCOM番号に依存しない。CANRush 1台にステア基板1～2枚をつなぐ構成と、CANRush 2台にステア基板を1枚ずつつなぐ構成に対応する。別バス構成ではC610が同居していてもステア基板を識別できる。
**基板のS2・S3を押している間は、GUIの停止指令より[ボタン駆動](../fw_spec.md#s2s3の手動駆動)が優先される。** ボタン駆動を止めるには両方を離す。GUIの周期指令で運転を再開させたくない場合は、先にGUIの指令送信を停止する。

各基板タブの軸見出しにモーター温度が表示される。基板ごとの電源欄には末尾2 byteの電圧がV単位で表示される。旧DLC 4、0xFFFF、2.5秒以上未受信では電圧欄は「—」になる。温度・電圧フレームは1 Hzで、無効値または2.5秒以上未受信の場合は「— ℃」と表示される。

基板が1枚だけの場合は該当する個別タブを使用する。未検出や同じ基板IDの重複があるタブは接続不可となり、タブのツールチップに理由を表示する。USB-CANや基板の構成を変更した場合はGUIを再起動して照会し直す。
接続時にhardware・UID・Flash board_id・極性を読み戻す。接続・画面更新・タブ切替・再接続で初期化や過去指令を開始しない。
接続経路の変更は終了して起動し直す。RTT表示では駆動・初期化・MCUリセットを無効にする。RTT接続/切断でCAN駆動へ停止要求を送らない。
FW書込み要求時はCANをcoast・指令破棄・解放し、書込み終了後に接続だけを復帰する。RTTは解放後、明示操作で再接続する。

## 2基板4軸

```powershell
# CANRushを手動指定する場合。既定の保守offsetはID 0が16、ID 1が0
uv run dual-debug-gui --channel COM12
# ロボットの別バスに各1台。保守offsetも両方0の場合
uv run dual-debug-gui --channel COM12 --channel2 COM13 --offset 0 --offset2 0
uv run dual-debug --boards 2 --transport can --channel COM12 --offset 16 --offset2 0 shell
# RTT読出しのみ。異なるST-Linkが必要
uv run dual-debug-gui --transport rtt --serial SERIALA --serial2 SERIALB
```

タブ0/1はFlash board_id 0/1を照合する。M0/M1はローカル軸、g0/g1・g2/g3はロボット内の表示番号。1台のCANRushを共有する場合は通常帰還と保守応答をIDで分配し、0x000は両タブへ通知する。別バスの0x000は受信した側のタブに通知する。片側切断で他方の接続を閉じない。別プロセスによる同じCOMの共有は対象外。
保守offsetは通常CANのboard_idとは別で、同一バスでは重複不可。Flash IDは[起動時にシルク0または1を押して選択](../fw_spec.md#起動時の基板id選択)できる。CLIの`provision`で設定するときは1台ずつUIDを確認する。変更後はGUIを再起動して再検出する。RTTは異なるserialと、重複しない3ポート範囲（既定19021〜19023 / 19031〜19033）が必要。
各タブの停止・初期化・リセット・ログは選択基板へ作用する。「4軸停止」・Esc・終了は両基板へcoast要求する。CLIは個別操作に`--board 0/1`、shellでは`board`を付ける。boardを省略したconnect/status/info/disconnect/stopは両基板へ作用する。

「4軸共通」では個別の角度モードと同じように、数値欄・スライダー・−90°／中立／+90°ボタンで目標角度を指定する。全軸の初期化後、目標角度や電流制限の変更を約100 ms単位でまとめて両基板へ反映する。角度入力は4軸に共通する可動範囲、電流入力は2 Aまで。停止・タブ切替で未送信の編集を取り消す。
各軸の現在角度・出力Duty・平均電流・角度範囲・ABカウント・SPI角を表示する。「4軸初期化」で両基板に指令を出し、軸ごとに探索段階を表示する。送信が途中で拒否された場合や共通操作中に片側の通信が途絶した場合は、両基板へ停止を要求する。

対応FWの両基板へ接続すると、停止中と通常角度制御中にP・D・不感帯・最低Dutyを編集できる。PとDは指数表記も使える。Iは0固定で表示する。入力確定から約100 msで両基板へ反映し、4軸を読み戻す。各基板は停止後かつ最後の変更から800 ms以上経過した時点でFlashに保存する。GUIの「保存済み」を確認してから電源を切る。軸間で値が異なる場合、欄にはID 0 M0を表示し、編集した設定を全軸へ適用する。

### C610/M2006の速度操作

「4軸共通」の駆動速度欄に、各バスで受信したC610 ID候補を表示する。既定の割り当てはステア基板ID 0側のg0/g1にC610 ID 1/2、基板ID 1側のg2/g3にC610 ID 3/4。車輪ごとのC610 IDと正回転の符号はPC側に保存する。速度はモーター軸のrpsを表示し、速度指令は起動時に0 rpsになる。

「4輪共通」または1輪を選び、目標速度と電流上限を設定して「駆動開始」を押す。速度の設定範囲はモーター軸±300 rps（±18,000 rpm）。標準P36出力の公称無負荷500 rpmと減速比36:1から換算した設定上限。電流指令上限の範囲は0.05～10 Aで、起動時は0.5 A。10 AはC610の指令上限で、M2006の連続運転条件は[公式製品仕様](https://www.robomaster.com/en-US/products/components/detail/1277)と[モーター取扱説明書](https://cdn-hz.robomaster.com/tem/RM%20M2006%20P36%E7%9B%B4%E6%B5%81%E6%97%A0%E5%88%B7%E5%87%8F%E9%80%9F%E7%94%B5%E6%9C%BA%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E%20%E5%8F%91%E5%B8%83%E7%89%88.pdf)を参照。

速度P・I、積分上限、静摩擦・速度フィードフォワード、加減速ランプを編集できる。速度制御パラメーターは全輪共通で、PCに保存する。運転中は入力確定後に次の制御周期から反映する。加減速ランプの既定は5 rps/s。積分上限は電流指令上限以内に収める。全輪駆動は両基板を別バスに接続し、全軸を初期化してから開始する。1輪の確認は対象の基板を接続して行う。開始前に有効な速度帰還と停止状態を確認する。

速度PIはPCで100 Hzを目標に実行し、バスごとに0x200を1フレーム送信する。「駆動停止」はC610だけを0 Aにし、「全停止」・Esc・GUI終了はC610とステアを停止する。ステアFAULT、接続変更、帰還が50 msまたはPC制御周期が100 ms途絶した場合、過速度、送信失敗でもC610の駆動を解除し、送信可能な対象バスに0 Aを送る。停止理由は駆動速度欄に表示する。停止後のスライダーは設定値を保持し、再開には「駆動開始」が必要になる。USB切断時はそのバスに0 Aを送れないため、試験時は手元でモーター電源を遮断できる状態にする。[C610通信仕様と試験記録](../reference/c610_can_control.md)

```json
{"op":"connect"}
{"op":"status"}
{"op":"stop","board":1,"axis":0}
{"op":"stop"}
```

同じCANRushで2基板の同時接続、4軸のDuty駆動、片側切断を実機確認した。2基板CLIのmonitor/demoは未対応。[実機記録](../records/2026-11/atlas_two_boards_20261118.md)

## 駆動と表示

- CAN送信はGUI描画とは独立したワーカー。出力指令は500 Hz、基板制御は10 Hzと変更時。帰還500 Hz、キャリブレーション約5 Hz、温度・電圧1 Hzを受信する。診断のABカウント・生SPI・実Duty等は低速の保守照会で補う。
- 「Duty」は初期化不要。角度指令には初期化完了が必要。同じ基板で同時駆動する軸は同じモードにそろえる。モード変更前に停止する。
- 初期化には[FW固定の探索・中立・電流の条件](../fw_spec.md#標準の初期校正)を使う。GUIは[PC側の定数](../../Tool/dual_debug/atlas_protocol.py)を表示する。実機の版と対応するか操作前に確認する。通常角度制御は追加Duty上限なし（100%）、電流最大2 A・既定1 A。GUIでは角度Duty上限を編集しない。CLI/CANで低いDuty上限を明示した診断操作は引き続き可能。
- 初期化コマンド1回でFWが各区間を進め、PCは操作全体を最大30秒で停止する。中断後の明示再要求は可能。通常停止・切断後もFWの完了済み初期角度は保持され、再接続では通知を受け直す。MCUリセット後は再初期化が必要。
- 位置制御は従来どおりABを使用。CAN角度帰還はSPIに基づく実操舵角。診断の生SPIとABカウントを区別する。
- 電流上限は10 mA、Duty上限は0.5%単位で下側へ丸め、指令に同送する。2 Aを超える要求を拒否する。上限0はcoast。
- GUIの電流値はCANの0.5 ms平均IPROPI推定値。未取得はNA。巻線電流のRMS/ピークや電源電流とは異なる。電流制限精度の外部測定照合は未検証。
- 通常GUIの連続操作は明示停止まで。単発Duty/角度は0.1〜3秒。0%・停止・Esc・切断・終了で停止する。保留指令は再接続後に再生しない。

出力指令100 ms / 基板制御500 msの途絶はFWがcoastとし、有効な通信が復帰すれば自動再開する。エラーではない。PC自身の送信100 ms停止や帰還150 ms停止を検知した場合は指令を破棄し、明示操作を待つ。
検出エラーは基板全体FAULTとして保持する。MCUリセットだけで解除する。GUIの現在値は初回Fault退避値ではない。再現時はリセット前に[ログ採取](logging.md)を行う。

## CLI・個体設定・LUT

```powershell
uv run dual-debug --transport can --channel COM12 shell
uv run dual-debug --transport rtt --serial 002D00373033510635393935 lut --axis 0
uv run dual-debug --transport rtt read_settings
# 受信専用。駆動・保守照会は送らない
uv run dual-debug --transport can --channel COM12 monitor --seconds 2
```

shell入力は1行1 JSON。EOF/Ctrl+Cでcoast要求し終了する。単発CLIも終了時に停止する。RTTのLUTは256要素、V6の設定payloadは1192 byteを取得し、セッション内JSONへ保存する。CAN GUIの「LUT読出」は限定RTTを一時接続して取得する。
CAN接続先とRTTのUIDが異なる場合は読出しを拒否する。CAN経路でも`--serial`/`--serial2`に対応するST-Linkを指定できる。

```json
{"op":"connect"}
{"op":"initialize","axis":0,"timeout":30}
{"op":"status"}
{"op":"angle","axis":0,"value":5,"current":0.25,"duty_limit":10,"seconds":0.5}
{"op":"stop"}
```

角度指令は初期化完了後に送る。`provision`は停止後に保存・再起動・読戻しする。opcode33=board_id、36=極性。意味と許可範囲は[保守RPC](../dual_v4_debug_rpc.md)。1台ずつ接続しinfoのUIDを確認する。GUIのID保存は他の個体設定を自動変更しない。

## AI試験と検証

AIの実駆動は必ず次のオプション、または`LiveBackend(..., automatic_test=True)`を使用する。

```powershell
uv run dual-debug --transport can --channel COM12 --automatic-test shell
uv run python Tool/diagnostics/atlas_motion_check.py observe --automatic-test
```

初回・駆動後30秒待機をPC側だけで保持し、再起動後も適用する。AIのDuty/角度連続更新は最大3秒の期限を延長しない。初期化は操作全体最大30秒。通常ユーザーGUI/CLIとFWには冷却待機を適用しない。冷却記録はローカル軸0/1で共有するため、2基板の同番号軸にも保守的に適用する。

```powershell
uv run powershell -NoProfile -ExecutionPolicy Bypass -File Script/test_dual.ps1
uv run dual-debug-gui --snapshot build/gui-preview.png
```

snapshotは実機へ接続しないモック描画。実機1基板と2基板ホスト試験の成立範囲は[記録](../records/2026-11/atlas_pc_live_20261118.md)、未解決事項は[計画](../implementation_plan.md)に記す。
