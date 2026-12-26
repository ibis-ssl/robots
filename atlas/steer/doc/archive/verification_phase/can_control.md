> **旧1ステアの参考記録・現行手順として使用しない。** 現在の正は[2ステア仕様](../../overview.md)。

# CAN duty・角度制御の実装仕様

> 動作確認フェーズの保存記録。旧仕様を含むため、今後の設計基準は[FW目標仕様](../single_axis/fw_spec.md)を参照する。整理日: 2026-09-11。

> 以下は動作確認フェーズの現行wire仕様。2026-09-11から定義する[FW目標仕様](../single_axis/fw_spec.md)の送信周期・エラー通知・FW更新を実装したものではない。新しいID・形式・優先順位の時間条件は今後決定する。

Classic CAN、1 Mbps、標準11 bit ID、DLC=8、little-endianを使用する。`node_id`は`Core/Inc/can_control.h`の`CAN_CONTROL_NODE_ID`で設定し、初期値は0。`base=0x400+node_id*0x10`、node_idは0～15とする。

## 指令

受信IDはbase、base+6、base+8、base+9。拡張ID、remote、FD、DLC不一致、不正値は拒否する。動作指令は1～10 ms周期で繰り返し、最後に適用した指令から100 msでPWM=0、VREF=0、COMM_LOSTとする。

### duty指令（base）

| byte | 型 | 内容 |
|---|---|---|
| 0～3 | float32 | 符号付き物理PWM duty。0.2は20%、-0.2は逆方向20% |
| 4～5 | uint16 | sequence。適用順序の判定には使用しない |
| 6 | uint8 | 予約。受信値は無視 |
| 7 | uint8 | version=1 |

dutyは-1～+1の有限値のみ有効で、実適用は±0.8で飽和する。0はPWMをゼロにする。起動直後、角度未初期化、初期化中、角度制御中のいずれでも受け付け、直ちにdutyモードへ切り替える。事前許可や初期化完了は必要ない。

### 電流リミット指令（base+6）

| byte | 型 | 内容 |
|---|---|---|
| 0～1 | uint16 | DRV8231A VREF[mV]、0～3300 |
| 2～3 | uint16 | sequence |
| 4～6 | uint8×3 | 予約、送信時は0 |
| 7 | uint8 | version=1 |

RIPROPI=1 kΩ、IPROPI係数=1500 µA/Aのため、`電流上限[A] = VREF[mV] / 1500`。保持値を更新するだけでモーターを始動せず、動作指令の100 ms監視も更新しない。

### 角度初期化指令（base+8）

| byte | 型 | 内容 |
|---|---|---|
| 0 | uint8 | 開始指令=1 |
| 1 | uint8 | 予約、送信時は0 |
| 2～3 | uint16 | sequence |
| 4～6 | uint8×3 | 予約、送信時は0 |
| 7 | uint8 | version=1 |

初期化中は同一sequenceをheartbeatとして扱い、探索を再開始しない。完了済みの同一sequenceは遅延フレームとして無視する。再初期化には直前と異なるsequenceを使用する。

FWは100 ms停止後、+20% dutyで機構端を探索する。開始500 ms後から100 ms当たり500 count以下を3回連続で機構端と判定する。探索上限は3回転（1,161,858 count）。端でencoderを0にし、-20% dutyで380°相当の408,802 count戻した位置を中立点0°とする。戻りの上限は10秒。失敗時はFAULT停止する。

### 角度指令（base+9）

| byte | 型 | 内容 |
|---|---|---|
| 0～3 | float32 | 中立点基準の目標角度[rad]、±6.632251（±380°） |
| 4～5 | uint16 | sequence |
| 6 | uint8 | 予約、送信時は0 |
| 7 | uint8 | version=1 |

角度初期化完了後だけ受け付ける。FWの1 kHz PD制御はKp=10、Kd=0.05。正規化出力の物理duty上限は±40%、不感帯を超えた始動出力は16%。duty指令が来れば角度制御を停止してduty動作に切り替えるが、初期化完了状態は保持する。

## フィードバック

| ID | byte 0～3 | byte 4～7 | 周期 |
|---|---|---|---|
| base+1 | float32 出力軸角度[rad] | float32 出力軸角速度[rad/s] | 2 ms |
| base+2 | float32 電源電圧[V] | float32 検出電流[A] | 10 ms |
| base+3 | float32 モータ温度[℃] | float32 MA732単回転角[rad] | 20 ms |
| base+4 | u8 state、u8 status、u16 applied_sequence | float32 実適用duty | 10 ms+状態変化時 |
| base+5 | u16 電圧raw、u16 電流raw | u16 温度raw、u16 MA732 raw | 100 ms |
| base+7 | u16 VREF[mV]、u16 limit sequence | float32 電流上限[A] | 20 ms |
| base+10 | u8 control_mode、u8 homed、u16 control_sequence | float32 目標角度[rad] | 10 ms |

`state`: 0=BOOT、1=HOMING、2=READY、3=RUN、4=COMM_LOST、5=FAULT、6=CALIBRATION。`control_mode`: 0=IDLE、1=DUTY、2=HOMING、3=ANGLE。`homed=1`は角度初期化完了を示す。

statusはbit 0=連続角度有効、bit 1/2/3=電圧/電流/温度有効、bit 4=MA732有効、bit 5=duty飽和、bit 6=通信異常履歴、bit 7=指令適用履歴。初期化前のbase+1は起動位置基準、初期化完了後は中立点基準の連続角度となる。角度は`count * -2π / 387286`で算出する。

## 安全・実行周期

- FDCAN RX FIFO0→ISR→32件のソフトウェアFIFO→1 kHz制御の順で処理する。FIFOあふれ、bus-off、SysTick長期停止で停止する。
- PWM書き込みはRUNまたはHOMINGだけ許可する。初期化と角度制御の高速処理はSysTick 1 kHzで行う。
- 通信異常では角度制御・初期化・PWMを停止し、モータードライバーをDisableする。次の有効duty指令で直接復帰できる。角度指令は`homed=1`の間だけ復帰できる。
- dutyモードには角度ソフトリミットを追加していない。初期化時は可動域と物理的な非常停止手段を確保する。

## ADC換算

電源電圧は10 kΩ:1 kΩ分圧のためADC電圧の11倍。電流は1 kΩのIPROPI抵抗と1500 µA/Aから換算する。温度は3.3 V—10 kΩ NTC（B=3380 K）—ADC—10 kΩ—GNDとする。

PA1電流はADC2に分離し、TIM8 TRGO2でPWM同期取得する。通常はslow-decay区間中央、inactive区間が336 count未満の場合はactive区間中央に切り替える。電流validにRUN状態やduty下限は使用せず、ADC/DMA更新の成否だけで判定する。

## 検証

`Script/test_can_control.ps1`で実際の`can_control.c`と`can_protocol.c`をホスト上で実行する。dutyの無条件適用、初期化開始/完了/失敗、角度未初期化時の拒否、±380°範囲、dutyによるモード上書き、100 ms停止、FIFO、bus-off、ADC、UART診断を確認する。非ゼロdutyと機構端探索の実機試験は別途行う。
