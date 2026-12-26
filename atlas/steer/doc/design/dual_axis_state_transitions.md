> **2ステア化の設計検討記録（参考）**
> 図は移行時の設計案で、現行enum・同時操作・通信契約の規定ではない。[現行2ステアFW仕様](../fw_spec.md)を優先する。

> 2026-11-11: 本設計を基に2軸実装を追加した。状態・保護・現行契約は現行実装仕様を参照。本文は設計時点の記録。 [現行2軸仕様](../records/2026-11/dual_v4_implementation.md)。

# 2軸ステアリングFWの階層状態設計

更新日: 2026-10-24。[2軸FW設計方針](dual_axis_fw_policy.md)を具体化した次期FWの設計案。M0/M1は両方ステアリング軸である。状態名・イベント名は設計上の名称であり、現行CのenumやCAN数値を変更したものではない。コード・実機は変更しない。

## 1. 階層と状態の所有者

**親はモード間の遷移と出力許可、子はそのモード内の工程だけを管理する。** 下記は包含関係であり、遷移順序ではない。同じ親の子状態は1つだけ有効になる。ただしNORMALのM0/M1は並行領域であり、両方が独立した状態機械を実行する。

```text
FW                                  L0: 実行領域
├─ BOOT                             L1: ブート処理
│  ├─ SAFE_GPIO                     停止GPIO確立
│  ├─ CHECK                         アプリ・更新要求判定
│  └─ UPDATE                        L2: ブート内FW更新
│     └─ WAIT / ERASE / RECEIVE / VERIFY / READY / FAILED
└─ APP                              L1: アプリ実行管理
   ├─ INIT                          周辺機能・設定初期化
   ├─ MODES                         L2: 基板の運用モード管理
   │  ├─ NORMAL                     L3: 2軸の並行制御
   │  │  ├─ M0: AXIS_STATE          M0専用の状態データ
   │  │  └─ M1: AXIS_STATE          M1専用の状態データ
   │  ├─ SERVICE_REQUIRED           基本設定・形式移行待ち
   │  ├─ MAINTENANCE                L3: 保守処理
   │  │  ├─ STOPPING                両軸停止・基準無効化
   │  │  ├─ WAIT                    保守待機・PC候補算出待ち
   │  │  ├─ CALIBRATION             L4: 選択1軸のキャリブレーション
   │  │  │  ├─ RANGE                L5: 第1端→第2端→中立取得
   │  │  │  ├─ RANGE_READY          範囲・中立取得済み
   │  │  │  └─ LUT                  L5: 開始位置→往路→復路
   │  │  └─ SETTINGS                L4: 設定・キャリブレーション候補反映
   │  │     └─ RECEIVE / VALIDATE / RAM_READY / SAVE / SAVED
   │  └─ FAULT                      ラッチ異常・両軸停止
   ├─ UPDATE_PREPARE                両軸停止・ブート要求・リセット
   └─ FATAL                         実行継続不能・停止
```

AXIS_STATEは以下の共通構造を指す。M0/M1で同じ実装を使うが、状態・指令・タイマー・基準を共有しない。

```text
AXIS_STATE                          L3: 1軸分の状態
├─ DISABLED                         無効軸
├─ IDLE                             待機
├─ DUTY                             duty直接制御
├─ ANGLE                            角度PID
└─ HOMING                           L4: 通常原点探索
   └─ SETTLE / SEARCH / REFERENCE / RETURN / FINAL_WAIT
```

MODESはNORMAL/MAINTENANCE/FAULT等に共通する更新要求を、1か所で受けるための親である。実転送はBOOT.UPDATEにだけ存在し、APP.UPDATE_PREPAREは書換えを行わない。

| 状態とは別に保持する情報 | 理由 |
|---|---|
| 基板の異常ラッチ、原因軸、関連値 | 診断保守へ移っても故障は消えない |
| 基本設定有効、移行完了 | SERVICE_REQUIREDからの復帰条件 |
| 各軸のキャリブレーション有効 | 未キャリブレーションなら通常原点探索を開始できない |
| 各軸の角度基準有効 | IDLEでも有効な場合があり、HOMINGの途中で有効になる |
| 各軸の指令と受信時刻 | duty/角度の期限と優先順位を独立判定 |
| 未保存設定、結果のUID/軸/世代 | 子の終了後も、正しい対象の候補だけを明示保存する |

停止確認は、要求duty消去・PWM禁止・物理IN1/IN2 Lowの確立を指す。coast後の機械的な完全静止や角度保持とは区別する。

## 2. 階層間の遷移規則

各図は見出しで指定した**親の直下**だけを描く。複合状態は名前だけを置き、内部は別図に展開する。子図から別階層の状態へ直接矢印を引かない。

1. 子の正常完了は親へイベントを通知し、親が次状態を決める。図中の終了記号`[*]`はFW停止ではなく、その子の処理完了を表す。
2. 子の異常は親へ通知する。子自身が基板モードを変更したり、他軸を直接操作したりしない。
3. 更新要求・MCUリセット・致命的例外は担当する親で受け、各工程に同じ矢印を繰り返さない。
4. 親から退出すると子の駆動・タイマー・保留要求を終了する。再入場は初期状態からで、途中工程を自動復元しない。
5. 親の停止処理は子の完了を待たず出力を遮断できるようにする。実行中のFlash処理は別扱いとし、消去/書込みを重ねない。

| イベント | 受け取る親 | 親の処理 |
|---|---|---|
| APP_START | FW | BOOTからAPPへ移行 |
| MCU_RESET / 外部リセット | FW | 実際のMCU再起動後、BOOTへ再入場 |
| UPDATE_REQUEST | APP | MODESを終了してUPDATE_PREPAREへ |
| FATAL_RAISED | APP | 可能な最短経路で全軸停止してFATALへ |
| FAULT_RAISED | APP.MODES | 両軸停止・原因ラッチ・基準無効化後、FAULTへ |
| SERVICE_END | APP.MODES | 異常ラッチ、基本設定の順に復帰先を判定 |
| HOME_DONE / ANGLE_TAKEOVER | 対象軸 | HOMINGを終了し、IDLEまたはANGLEへ |
| CAL_DONE / CAL_ABORTED | MAINTENANCE | キャリブレーション駆動を止めてWAITへ。自動再開しない |

更新要求はMODES全体に共通とし、NORMALだけでなくSERVICE_REQUIRED・MAINTENANCE・FAULTからも利用できる。異常ラッチがあっても、停止・診断処理が実行可能なら受け付ける。FATALでは通信応答を保証しない。

## 3. L0：FWの実行領域

```mermaid
stateDiagram-v2
    direction LR
    state "BOOT：ブート" as BOOT
    state "APP：アプリ" as APP
    [*] --> BOOT
    BOOT --> APP : APP_START
    APP --> BOOT : MCUリセット
    BOOT --> BOOT : MCUリセット
```

更新準備でのリセットはブート要求付き、通常リセットは要求なしとする。起動先はBOOT.CHECKで判定する。APPへはベクタ・スタック等を切り替えて移行し、APPからBOOTへは直接関数呼出しで戻らない。

## 4. L1：BOOTの直下

```mermaid
stateDiagram-v2
    direction LR
    state "SAFE_GPIO：停止GPIO確立" as SAFE_GPIO
    state "CHECK：起動判定" as CHECK
    state "UPDATE：FW更新処理" as UPDATE
    [*] --> SAFE_GPIO
    SAFE_GPIO --> CHECK
    CHECK --> [*] : 有効アプリ・更新要求なし / APP_START
    CHECK --> UPDATE : 更新要求あり または アプリ無効
```

SAFE_GPIOで4本のINをLow、2本の磁気ENC CSをHighにする。CHECKではアプリ形式・対象ハード・全体CRC・ベクタを確認する。設定やキャリブレーションの未成立はAPP側で扱い、アプリ自体の破損と混同しない。

### L2：BOOT.UPDATEの直下

```mermaid
stateDiagram-v2
    direction TB
    state "WAIT：更新待機" as WAIT
    state "ERASE：起動許可無効化・消去" as ERASE
    state "RECEIVE：ブロック受信・書込" as RECEIVE
    state "VERIFY：全体検証" as VERIFY
    state "READY：確定済み・再起動待ち" as READY
    state "FAILED：再更新待ち" as FAILED
    [*] --> WAIT
    WAIT --> ERASE : 正しいBEGIN
    ERASE --> RECEIVE : 無効化と消去に成功
    ERASE --> FAILED : Flash処理失敗
    RECEIVE --> RECEIVE : 正常ブロック または 一致する再送
    RECEIVE --> VERIFY : 全データ受信後のFINISH
    RECEIVE --> FAILED : 継続不能な書込失敗
    VERIFY --> READY : 検証・確定・読戻し成功
    VERIFY --> FAILED : 検証 または 確定に失敗
    FAILED --> ERASE : BEGINで最初から再実行
    READY --> ERASE : 明示BEGINで再更新
```

MCUリセットはL0が受けるため、この図に描かない。更新用REBOOTは有効アプリがある場合だけ受理し、L0へMCU_RESETを通知する。READYでは受理でき、WAITでもBEGIN前の旧アプリが有効なら受理できる。

書込み前に拒否できる不正フレーム・範囲外・ブロックCRC不一致は、現在状態を維持してエラー応答する。FAILEDはAPPのFAULTとは別であり、ブート内で再更新できる。通信断だけではアプリへ自動復帰しない。

アプリ消去より先に起動許可を無効化する。無効化に失敗して旧アプリが有効なままなら、消去へ進めない。BEGIN後の不完全イメージは再起動時もCHECKで拒否する。設定A/B・キャリブレーション領域は更新対象に含めない。

## 5. L1：APPの直下

```mermaid
stateDiagram-v2
    direction TB
    state "INIT：初期化・出力禁止" as INIT
    state "MODES：運用モード管理" as MODES
    state "UPDATE_PREPARE：両軸停止・更新準備" as UPDATE_PREPARE
    state "FATAL：実行継続不能" as FATAL
    [*] --> INIT
    INIT --> MODES : 初期判定完了・診断処理を継続可能
    INIT --> FATAL : 初期化を継続不能
    MODES --> UPDATE_PREPARE : UPDATE_REQUEST
    MODES --> FATAL : FATAL_RAISED
    UPDATE_PREPARE --> MODES : 停止確認失敗 / 故障をラッチして再入場
    UPDATE_PREPARE --> FATAL : 処理継続不能
```

INITの結果は基本設定状態と異常ラッチとしてMODESへ渡す。MODESに入るだけで運転を許可しない。UPDATE_PREPAREでは通常制御とキャリブレーションを終了し、両軸停止確認後にブート要求を記録してL0へMCU_RESETを通知する。成功経路はAPP内の別状態ではないため、この子図にリセット箱を置かない。

FATALは処理継続不能な例外用であり、通信・保守復帰を保証しない。外部リセットはL0で扱う。更新準備中は通常指令・保守開始を受け付けず、運転へ戻らない。

## 6. L2：APP.MODESの直下

```mermaid
stateDiagram-v2
    direction TB
    state SELECT <<choice>>
    state "NORMAL：通常の2軸制御" as NORMAL
    state "SERVICE_REQUIRED：基本設定・移行待ち" as SERVICE_REQUIRED
    state "MAINTENANCE：保守・キャリブレーション・設定" as MAINTENANCE
    state "FAULT：異常ラッチ・両軸停止" as FAULT
    [*] --> SELECT
    SELECT --> FAULT : 解除できない異常あり
    SELECT --> SERVICE_REQUIRED : 異常なし・基本設定未成立
    SELECT --> NORMAL : 異常なし・基本設定有効
    NORMAL --> MAINTENANCE : 明示した保守開始
    SERVICE_REQUIRED --> MAINTENANCE : 明示した設定復旧開始
    FAULT --> MAINTENANCE : 診断保守要求・ラッチ保持
    MAINTENANCE --> SELECT : SERVICE_END
    NORMAL --> FAULT : FAULT_RAISED
    MAINTENANCE --> FAULT : FAULT_RAISED
    SERVICE_REQUIRED --> FAULT : FAULT_RAISED
```

SELECTは安定した運転状態ではなく、入場・保守終了時の判定点である。キャリブレーション不備だけの例外解除を先に処理し、異常ラッチ→基本設定の順で判定する。

| 状態 | 通常指令 | 保守操作 | 出力 |
|---|---|---|---|
| NORMAL | 軸ごとに受付 | 明示した保守開始のみ | 軸状態と許可条件で決定 |
| SERVICE_REQUIRED | 不許可 | 復旧開始・情報読出し | 両軸停止 |
| MAINTENANCE | 不許可・指令を持ち越さない | 子状態に従う | 明示キャリブレーションの選択1軸だけ例外許可 |
| FAULT | 不許可 | 情報読出し・診断保守開始 | 両軸停止 |

未キャリブレーションLUTだけではSERVICE_REQUIREDへ遷移しない。基本形式・機構設定・移行が成立すればNORMALに入れるが、未キャリブレーション軸の通常原点探索は拒否する。未キャリブレーションで探索を要求した場合はキャリブレーション不備を通知・ラッチする。無効軸のセンサー未接続は故障にしない。

更新要求・致命的例外はL1のAPPが処理する。各モードから同じUPDATE_PREPARE/FATALへの矢印を繰り返さない。

## 7. L3：NORMALの並行軸管理

NORMALにはM0/M1の軸管理を2組並行して置く。片軸のIDLE→ANGLEで他軸の状態を変更しない。下図を各軸が独立した状態データで実行する。

ANGLE/DUTY/HOMINGの開始・継続には、電流制限が正であることを共通の必須条件とする。

```mermaid
stateDiagram-v2
    direction TB
    state ENTRY <<choice>>
    state "DISABLED：無効軸" as DISABLED
    state "IDLE：待機・coast" as IDLE
    state "DUTY：直接制御・0指令を含む" as DUTY
    state "ANGLE：角度PID" as ANGLE
    state "HOMING：自律原点探索" as HOMING
    [*] --> ENTRY
    ENTRY --> DISABLED : 軸無効
    ENTRY --> IDLE : 軸有効
    IDLE --> DUTY : 有効duty・電流制限が正
    IDLE --> ANGLE : 有効角度・基準有効・duty優先なし
    IDLE --> HOMING : 初期化要求・開始条件成立
    DUTY --> ANGLE : duty失効・角度有効・基準有効
    DUTY --> IDLE : duty失効・適用可能な角度なし
    ANGLE --> DUTY : 有効duty
    ANGLE --> IDLE : 角度失効
    ANGLE --> HOMING : 再初期化要求・開始条件成立
    HOMING --> IDLE : HOME_DONE
    HOMING --> ANGLE : ANGLE_TAKEOVER
    HOMING --> DUTY : 有効dutyで中断
```

| 条件/操作 | 対象軸での処理 |
|---|---|
| 新規duty/角度 | 受信値・時刻を更新。各々100 ms未満で有効。他軸の期限を延ばさない |
| duty優先中の角度 | 保持のみ。duty期限は延長しない |
| duty=0 | 出力は0、DUTYの100 ms優先は維持 |
| 電流制限0 | DUTY/ANGLE/HOMINGからIDLEへ。要求を破棄し、制限を戻した後の新規指令でのみ再開 |
| 初期化開始条件 | キャリブレーション有効・電流制限が正・duty優先なし・異常なし。旧基準を無効化 |
| 指令失効/dutyによる探索中断 | 非ラッチ停止。確立済み角度基準は保持 |
| FAULT_RAISED | 原因・軸IDをMODESへ通知。MODESがFAULTに移りM0/M1を両方終了・停止 |
| NORMALから退出 | 全軸の子処理・指令を終了。制御用基準を無効化 |

DISABLEDからの有効化を通常指令で行わない。軸設定変更は保守中のみとし、NORMAL再入場時にENTRYで再判定する。

### L4：各軸HOMINGの直下

```mermaid
stateDiagram-v2
    direction LR
    state "SETTLE：静止待ち" as SETTLE
    state "SEARCH：機械端探索" as SEARCH
    state "REFERENCE：端停止・基準確立" as REFERENCE
    state "RETURN：中立戻し" as RETURN
    state "FINAL_WAIT：最終静止待ち" as FINAL_WAIT
    [*] --> SETTLE
    SETTLE --> SEARCH : 静止待ち完了
    SEARCH --> REFERENCE : 端判定成立
    REFERENCE --> RETURN : 基準確立・待機後・有効角度なし
    RETURN --> FINAL_WAIT : 中立到達
    FINAL_WAIT --> [*] : 静止待ち完了 / HOME_DONE
```

| 子が検出する条件 | 親へのイベント/結果 |
|---|---|
| 基準確立後のREFERENCE/RETURN/FINAL_WAITで有効角度あり | ANGLE_TAKEOVER。対象軸の親がHOMING→ANGLEを実施 |
| いずれかの工程で有効duty受信 | 対象軸の親がHOMINGを中断してDUTYへ。duty=0も含む |
| 探索距離上限、探索5秒、戻し10秒、基準不成立、保護異常 | FAULT_RAISED。MODESが基板全体を停止 |

距離上限は保存済み可動幅＋20°、未測定なら760°。端判定と上限が同時なら上限優先。REFERENCEで基準を有効化し、戻し完了や10 Hz通知を待たない。ANGLEへ引継ぎ後、指令失効でも自律戻しを再開しない。

## 8. L3：MAINTENANCEの直下

```mermaid
stateDiagram-v2
    direction LR
    state "STOPPING：両軸停止" as STOPPING
    state "WAIT：保守待機" as WAIT
    state "CALIBRATION：選択軸のキャリブレーション" as CALIBRATION
    state "SETTINGS：候補反映・保存" as SETTINGS
    [*] --> STOPPING
    STOPPING --> WAIT : 停止確認・基準無効化・指令破棄
    WAIT --> CALIBRATION : 軸選択・明示開始・駆動条件成立
    CALIBRATION --> WAIT : CAL_DONE または CAL_ABORTED
    WAIT --> SETTINGS : 明示した設定編集・候補反映
    SETTINGS --> WAIT : 操作完了 または 取消
```

| MAINTENANCE全体で受けるイベント | 親と処理 |
|---|---|
| 明示保守終了、専用STOP、500 ms lease失効 | MODESへSERVICE_END。全工程の出力・要求を破棄して復帰先判定 |
| 停止確認失敗、停止を要するセンサー/温度等の故障 | MODESへFAULT_RAISED。キャリブレーション中も保護を迂回しない |
| 更新要求 | APPへUPDATE_REQUEST。キャリブレーション/候補転送を中断し、Flash操作は重ねない |
| GUI切断/終了 | STOPまたはlease失効で停止。再接続だけでは再開しない |

キャリブレーション対象以外の軸は停止を維持する。駆動中に軸を切り替えず、終了・取消後にWAITで選択し直す。通常の故障がラッチ中なら診断・設定読出しに限定し、キャリブレーション駆動は許可しない。キャリブレーション不備だけなら基本機構設定・センサー・出力制限を確認して再キャリブレーションできる。

CAL_DONE後のLUT算出・レビューはPC側で行う。その間FWはWAITで停止し、明示候補反映でSETTINGSへ入る。WAITへ戻っただけではFlash保存しない。

### L4/L5：CALIBRATIONと測定工程

この図だけはRANGE/LUTを枠で展開する。枠内の矢印はL5、枠間はL4であり、他の親モードへの遷移は含めない。

```mermaid
stateDiagram-v2
    direction TB
    state "RANGE：範囲・中立測定" as RANGE {
        state "第1端探索" as FIRST_END
        state "第2端探索" as SECOND_END
        state "中立移動・静止・raw取得" as NEUTRAL
        [*] --> FIRST_END
        FIRST_END --> SECOND_END : 端検出・停止・反転
        SECOND_END --> NEUTRAL : 反対端検出・可動幅成立
        NEUTRAL --> [*] : 中立対応取得
    }
    state "RANGE_READY：停止・LUT開始待ち" as RANGE_READY
    state "LUT：端余裕内の一往復" as LUT {
        state "開始位置へ移動" as LUT_START
        state "往路・同期サンプル" as LUT_FORWARD
        state "復路・同期サンプル" as LUT_RETURN
        [*] --> LUT_START
        LUT_START --> LUT_FORWARD : 到達・静止待ち
        LUT_FORWARD --> LUT_RETURN : 測定端に到達
        LUT_RETURN --> [*] : 復路完了・停止
    }
    [*] --> RANGE
    RANGE --> RANGE_READY : 範囲・中立取得完了
    RANGE_READY --> LUT : 同じ軸のLUT測定を明示開始
    LUT --> [*] : 結果を保持 / CAL_DONE
```

手動中断・キャリブレーション専用の距離/時間上限はCAL_ABORTEDとしてMAINTENANCEへ通知してWAITに戻す。通常探索の760°/5秒とは別管理とし、ハード故障はFAULT_RAISEDを優先する。測定結果・候補はUID＋軸＋測定世代で照合し、別軸へ流用しない。

### L4：SETTINGSの直下

```mermaid
stateDiagram-v2
    direction LR
    state ENTRY <<choice>>
    state "RECEIVE：候補部分受信" as RECEIVE
    state "VALIDATE：全体検証" as VALIDATE
    state "RAM_READY：反映済み・未保存" as RAM_READY
    state "SAVE：A/B書込・読戻し" as SAVE
    state "SAVED：保存完了" as SAVED
    [*] --> ENTRY
    ENTRY --> RECEIVE : 新規候補の受信
    ENTRY --> SAVE : 有効な未保存候補の明示保存
    RECEIVE --> VALIDATE : 全候補受信・明示反映
    VALIDATE --> RECEIVE : 不正候補拒否・再入力
    VALIDATE --> RAM_READY : 検証成功・RAM一括反映
    RAM_READY --> SAVE : 明示保存
    RAM_READY --> [*] : 保存せず操作終了
    SAVE --> SAVED : 確定語・読戻し成功
    SAVE --> RAM_READY : 保存失敗・未保存のまま
    SAVED --> [*] : 操作終了
```

再入場時もENTRYから判定する。有効な未保存候補への明示保存要求ならSAVEへ進み、それ以外の新規候補はRECEIVEから開始する。これは保持済み候補に対する新しい操作であり、以前の書込み工程の自動再開ではない。部分受信は200 msで破棄し、不正候補を稼働設定へ適用しない。

保存失敗は成功と表示せず、RAM候補を未保存で保持する。有効な旧A/Bコピーがある場合だけ旧コピーで復帰できる。初回保存失敗で有効コピーがなければ再起動後も設定復旧が必要。保存成功でも通常運転・原点探索は開始しない。未保存値は再起動で失われるためGUIで明示する。

## 9. 親の入退場処理と復帰条件

| 親状態 | 入場時 | 退出時/親への結果 |
|---|---|---|
| BOOT | 全軸停止・CS High | APP_START時も停止GPIO維持 |
| APP.INIT | 出力許可を閉じ、設定・周辺機能初期化 | 基本設定状態・異常ラッチをMODESへ |
| NORMAL | M0/M1をDISABLEDまたはIDLEから開始 | 両軸の子処理・指令を終了、制御用基準無効化 |
| MAINTENANCE | STOPPINGから開始、通常CAN拒否 | 全軸停止、キャリブレーション工程・候補転送・lease終了 |
| FAULT | 両軸停止、最初の原因・原因軸を保持 | 診断保守・更新でも異常ラッチを消さない |
| UPDATE_PREPARE | 全駆動要求を破棄 | 停止確認後にブート要求記録・実MCUリセット |
| FATAL | 通信/HAL待ちに依存せず可能な最短経路で全軸停止 | 外部リセット等はL0で扱う |

キャリブレーション不備だけのラッチは有効キャリブレーションを反映した後の明示保守終了で例外解除できる。それ以外は原則、原因除去後のMCUリセットで解除する。bus-off解消、センサー再取得、温度低下、GUI再接続では自動復帰しない。

FAULTや保守で制御用基準を無効にしても、診断用の最後の座標系・ログは可能な範囲で保持する。巻き添え停止した他軸に、自身の故障を捏造しない。

同周期のイベントは、リセット/致命的例外→保護停止/専用STOP/lease失効→受理済み更新要求→保守操作→通常指令の順。保護停止を先に実施し、処理継続可能なら異常状態から更新へ進める。

親への再入場で子の工程は復元しない。保守・FAULT・更新中の通常指令は破棄し、復帰後の新規指令だけを通常条件で扱う。GUIも周期送信を止める。現行形式には独立した再アーム操作・指令世代番号がなく、FWだけで操作元の人間の意図までは判定できない。

## 10. 実装・検証の対応

- 親状態の所有者を1か所に定め、子から別の親の状態変数を書き換えない。イベントは固定長の型・フラグ/有限キューで渡し、動的確保しない。
- 更新・保護停止は低優先度処理の待ち行列に依存させず、出力ゲートで直ちに遮断する。
- 各軸の期限・PID・基準は独立、FAULT/保守/更新は共通停止となることを確認する。
- 基準確立前/後の角度・duty到着、100 ms境界、電流制限0からの復帰を確認する。
- キャリブレーション中断・lease失効・候補不正・保存失敗・ハード故障を別イベントで確認する。
- 更新前/転送中/確定前/確定後のリセット・通信断・電源断で、L0→BOOT.CHECKから再判定することを確認する。
- 親の入退場時の物理4本IN Low、要求破棄、古い子処理の再開防止を確認する。

本書は状態の所有権と図を階層化したもので、制御方式・通常CANの数値形式を追加変更するものではない。現行コードには運転中の保守開始拒否、キャリブレーション不備以外のFAULTからの保守開始拒否、更新時の保守API依存があるため、新FW実装時は親の停止・モード管理を先に分離する。
