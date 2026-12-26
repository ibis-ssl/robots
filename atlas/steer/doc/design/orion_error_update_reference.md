> **他プロジェクト・旧構成の比較参考**
> 本文のG474比較・未決事項は調査当時の記録。現在の2ステアのID・形式・更新手順は[通信仕様](../can_protocol.md)と[開発手順](../guides/development.md)を参照。

# Orionのエラー通知・CAN FW更新 参照記録

確認日: 2026-09-11。当時の参照先は `Orion_F303_BLDC`（現在の [Orion BLDC](../../../../orion/bldc/)）。参照先のソースを読み取り確認し、変更・実機実行はしていない。

本書は参照元の実装事実とG474向け検討を分けて記録する。G474の目標仕様は[FW目標仕様](../fw_spec.md)を参照する。

追加参照先: 旧 `Orion_CM4`（現在の [robots](../../../../README.md)）。どちらも別ロボット用であり、プロトコル定義とシーケンスだけを参考にする。本プロジェクトにCM4、UARTゲートウェイ、Orionのノード群を追加する意味ではない。

## エラー通知の実装事実

`Core/Src/can.c`の`sendError()`は標準CAN ID `0x000`、DLC=8で送る。`Core/Inc/can.h`のunionのフィールドへ値を格納して送信する構成で、ペイロードは次のとおり。

| byte | 型 | 意味 |
|---|---|---|
| 0–1 | uint16 | `error.id`: 発生元の識別 |
| 2–3 | uint16 | `error.info`: 異常種別 |
| 4–7 | float32 | `error.value`: 異常に関連する値 |

`Core/Src/protect.c`ではモーター由来の発生元を`flash.board_id * 2 + motor_index`、基板電圧異常を`flash.board_id * 2`としている。これはOrionが2モーターを持つことに依存する。

`Core/Inc/main.h`の異常種別:

| 値 | 名前 | `protect.c`で設定する関連値 |
|---|---|---|
| 0x0000 | BLDC_NONE | 異常なし |
| 0x0001 | BLDC_UNDER_VOLTAGE | バッテリー電圧 |
| 0x0002 | BLDC_OVER_CURRENT | 対象モーター電流 |
| 0x0004 | BLDC_MOTOR_OVER_HEAT | モーター温度 |
| 0x0008 | BLDC_OVER_LOAD | PIDの`load_limit_cnt` |
| 0x0010 | BLDC_ENC_ERROR | MT6835の連続異常数 |
| 0x0020 | BLDC_OVER_VOLTAGE | バッテリー電圧 |
| 0x0040 | BLDC_FET_OVER_HEAT | FET温度 |

値はbit形式だが、確認した保護経路は1つの`error`へ種別と値を代入する。複数異常の同時保持・値の対応まで備えたエラーキューとは扱わない。

保護関数はPWM停止、エラー情報設定、fault移行、`waitPowerOnTimeout()`の順で処理する。`Core/Src/main.c`の同関数は`sys.power_enable_cnt`を減算しながら通常CAN情報とエラーを送信し、ループ内で2 ms待ち、最後にリセットする。永続的な周期エラー送信やラッチ解除APIを意味しない。

G474では「発生元・異常種別・関連値」の分離を参考案とする。CAN ID=0、2モーター用ID算式、異常後の待機・自動リセット、MT6835固有判定は採用未定。ステアリング用の原点探査・指令タイムアウト・2センサーの識別を追加検討する。

## CAN FW更新の実装事実

| ファイル | 確認した内容 |
|---|---|
| `Core/Src/comms.c` | ID=0x600、先頭文字列`OFWUP`とnode一致で更新へ移行。PWMとタイマーを止め、メタデータページを消去してリセット |
| `Bootloader/Src/boot_can_update.c` | ブロック転送、欠落bitmap、トークン、CRC、Flash書き込み、応答 |
| `Bootloader/Inc/boot_config.h` | ブートローダー、アプリ、メタデータ、設定のFlash配置 |
| `Bootloader/Src/boot_image.c` | 起動対象イメージの検証 |
| `Bootloader/Src/boot_crc32c.c` | CRC-32C処理 |

更新コマンドIDは`0x610`、データID範囲は`0x480..0x4FF`、応答IDは`0x650 + node_id`。版照会は`0x611`、版応答は`0x660 + node_id`。アプリ側の更新nodeはboard IDから16または17へ対応付ける。

コマンドはHELLO、BEGIN、SET_CRC、BLOCK_BEGIN、BLOCK_END、END、REBOOT。最大896 byteのブロックを、1フレームのトークン1 byte＋データ7 byteで受ける。ブロックの欠落確認、CRC確認、Flash書き込み後の照合を行い、全イメージ長とCRCを確認してメタデータを書き込む。

応答は`command | 0x80`、status、node、block token、32 bit関連値の8 byte。statusはOK、COMMAND、RANGE、SEQUENCE、CRC、FLASHである。モーター異常通知とは別のプロトコル。

参照元のFlash配置はブートローダー先頭領域16 KiB（末尾2 KiBにメタデータ）、アプリ`0x08004000`から108 KiB、設定`0x0801F000`から4 KiB。G474へはFlash操作・CANドライバ・リンカ・起動経路を含めて設計し直す。

G474の現行base方式はnode=8以上で`0x480..0x4FF`の更新データID領域と重なる。node=0だけを見て互換と判断せず、システム全体のID割当と更新中に動作するノードを確認する。

## G474で未決の事項

- エラー形式・番号の互換範囲、発生元ID、ステアリング固有異常、単位、再送と復帰。
- FW更新のプロトコル互換、ノード指定、更新モード移行と出力停止の確認。
- G474のブートローダーサイズ・Flash配置・設定とキャリブレーションの保持。
- 電源断・通信断・破損イメージに対する復旧と検証方法。参照ソースの存在だけでG474での成立を保証しない。

## Orion_CM4側の仕様と送信実装（2026-09-11追加確認）

| 参照ファイル | 確認した内容 |
|---|---|
| `doc/firmware_update.md` | 更新アーキテクチャ、対象識別、出力停止、設定保持、Flash配置の設計 |
| `doc/firmware_update_protocol.md` | CM4→Main→CANノードの転送・応答・再送・全対象完了の手順 |
| `doc/firmware_update_development.md` | 別ロボットでの導入・実機試験記録。本ボードの試験結果ではない |
| `cm4/firmware/sub_can_updater_v2.py` | 実際のUART更新フレーム、896 byte chunk、要求再送、commit位置確認 |
| `cm4/firmware/all_can_updater.py` | 対象群を更新状態へ移行し、全転送確定後に再起動する送信制御 |

仕様上は`bus + node_id`で対象・応答を識別し、機種・UID等で対象を確認する考え方がある。準備確認は固定時間待ちだけにせずpollする。ブロックの欠落・CRCを検査し、Flash書き込み完了位置を確認して次へ進む。Flash busy中へ次ブロックを流し続けず、送信側に待機を返す。全体CRC・vector検証を経て起動を許可し、必要な対象群が確定してから再起動する流れを参考にできる。

データは最大896 byteを128フレーム×7 byteで運び、CAN IDがブロック内位置、payload先頭がtokenを表す方式。受信bitmapで欠落と重複を判定し、順不同のデータを位置へ格納する。主な回復案は同じ要求の再送、状態・commit位置の確認、欠落ブロックの再配信、破損イメージの起動禁止。

### 仕様文書と実装の差を区別する

- `firmware_update_protocol.md`本文には最大payload 1024 byteやDISCOVER／BEGIN_SET等の設計が残る。一方、冒頭と`sub_can_updater_v2.py`は最大907 byte、magic=`OFW2`、version=2、ENTER／BEGIN／CHUNK／FINALIZE／REBOOT／STATUSを使用する。
- CM4→MainのUART messageとMain→CANノードのcommandは別階層。UARTのFINALIZEをBLDCのCAN command番号へそのまま対応させない。
- `firmware_update.md`のF303配置案はアプリ104 KiB・別journal・設定A/B。一方、確認したBLDCの`boot_config.h`はアプリ108 KiB、ブート先頭領域内メタデータ、末尾設定4 KiB。どちらもG474用配置ではない。
- CM4文書の全ノードpoll・冪等性・復旧の設計記述を、参照BLDCの全操作が実装済みである根拠にしない。BLDCコードではコマンドごとの直接応答を実装している。

本ボードは同一バス2台であるため、別バスにBLDCを1台ずつ置く例とは異なる。同じデータIDを共有する場合でも、対象選択と応答を混同しない手順が必要。同時配信を必須とせず、個別更新を含めて設計する。

### 本プロジェクトへの反映範囲

参考にするのは、更新準備の応答確認、ブロック受信とcommitの区別、欠落・重複・破損検査、設定保持、全体検証と再起動の分離、および失敗を成功と扱わないシーケンス。

CAN ID、更新node、Flashアドレス、CM4の存在、UART速度・形式、A/B構成、同時更新方針、署名の有無、5～10秒という速度目標は未採用。G474固有の要求は[CAN仕様](../can_protocol.md)と[アーキテクチャ](../architecture.md)で決める。
