# Orion_CM4の処理と分割案

[図解資料をPDFで開く（全3ページ）](sbc_layers.pdf)

[Orion_CM4 の実装](https://github.com/ibis-ssl/Orion_CM4/tree/115828478fc930b9025a8b14ae7956dcb7553f59)を、指令がMainに届き、帰還がPCと次の制御周期に届くまでの順に整理します。[配置案](#robotsでの配置案)は検討中です。

**両機種で共用できるのは、UDPの受信と配信、パケットの読み書き、Mainに渡す指令の組み立てです。** どの指令をいつ送るか、帰還から何を計算するか、Mainとどう通信するかは機種ごとに決まります。

## 実機のデータの流れ

![指令はUDP受信、パケット処理、制御を経てMainに届く。帰還はPCとSBC内の指令側に配信される。](figures/sbc-flow.svg)

現行の実機用プログラムは指令側の `ai_cmd_v2.out` と帰還側の `robot_feedback.out` です。下表はこの2プロセスの中の処理を分けたものです。

| 層 | 共通部分 | Orion | Atlas |
| --- | --- | --- | --- |
| 1. ネットワーク入力 | 自機宛てのUDPを受け、長さとカウンタを検査する。連番の欠落を数え、有効な最新指令を残す | 位置制御設定を制御器に適用する | 位置制御設定を操舵計算には使わない |
| 2. パケット処理 | 指令を読み、Mainへ渡さない拡張情報を消す。送信前にヘッダとチェックサムを付ける | 位置目標、終端速度、経路を読み取る | 手動許可と走行方式を解釈し、操舵初期化要求はMainに渡す |
| 3. 制御と送信判断 | 機種の不一致を検出する。停止指令への書き換え処理を共用する | Mode 4ではMainの位置帰還からMode 3の速度を計算する。経路追従は任意 | 手動許可付きのMode 5では方位、実舵角、回転数、操舵範囲から操舵候補を選び、巻き戻しを判断する。Mode 4は停止に変換する |
| 4. Mainとの通信 | 同じ形式のMain向け指令を渡し、受け取った共通帰還の同期値とCRCを検査する | UARTへ書き込み、帰還側でストリームを読み続ける | Cubie A7Zでは帰還側がSPIを占有し、指令と帰還を全二重で交換する |
| 5. 帰還の利用 | 共通帰還から機種と受理番号を読み取る | Mainの帰還をそのまま転送し、指令側で現在位置を使う | 車輪積算、舵角、Mainの姿勢、Visionから移動を推定し、外部用と内部用の帰還を作り分ける |
| 6. 配信と診断 | 購読の登録と期限を管理する。外部にはUDPユニキャスト、指令側にはループバックで帰還を送る | 位置制御の状態、設定、経路追従結果を診断に含める | 駆動状態、操舵範囲、移動推定の診断を配信する。操舵範囲は指令側にも渡す |

### 同じ指令形式でも送信条件が分かれる

- Orionの位置制御中はSBC側でカウンタを付け、既定100 Hzで速度を出力します。停止理由などが変化したときは次の送信周期を待ちません。
- Mode 3の直接転送やAtlasの手動指令は、受信カウンタの変化を条件に送ります。SPIの空読みが続いても、古い指令を新規指令として再送しません。
- 停止を判断する条件は機種とモードに依存します。停止フラグの設定、キック・ドリブルの解除、チップ指定の解除は共通化できます。Atlasの充電許可など、専用領域の処理も同時に確認します。

### SBCとMainの組み合わせ

![Orionの指令側はMainに直接書き込む。AtlasのCubie A7Zでは帰還側に指令を渡し、SPIで全二重転送する。](figures/sbc-links.svg)

| SBC | 起動経路 | 通信と制約 |
| --- | --- | --- |
| Orion / Raspberry Pi CM4 | `control_server.service` → `lancher.py` の起動API | UARTを使う。指令・帰還とカメラが起動される。カメラのローカル受信値はMain向け指令にコピーされない |
| Atlas / Radxa ZERO | `orion-bridge.target` から2プロセスを直接起動 | SBC側にはUART構成がある。下記の4WS MainではJ13は保守専用で、この組み合わせでは走行指令が届かない |
| Atlas / Cubie A7Z | 0番機専用の `atlas-spi.service` → `atlas_spi.py` | J15 SPI2を使う。通常配備の対象外。2プロセス間は専用ソケットで接続される |

[4WS Mainの受信処理](https://github.com/ibis-ssl/4WS_MainFW/blob/a86059baa571549869832985897349b815434cd7/Application/App/app_cm4_uart.c#L85-L115)では、走行指令の入力はJ15です。SBC側の起動設定だけで接続可否を判断できません。[SPIの転送仕様](https://github.com/ibis-ssl/specs/blob/148511c932e7ef7babea718a9177155d6bb24f22/common/atlas_spi.md)に従い、Mainでは8 ms周期（125 Hz）で帰還が生成されます。SBC側では転送後に2 ms以上待ってから次の転送に進みます。

## 実装を分けるときに確認するファイル

以下のファイル名は `Orion_CM4` 内のものです。ブリッジの実装は `cm4/bridge/`、Orionの制御器は `cm4/control/` にあります。

| 現在の実装 | 切り分ける処理 |
| --- | --- |
| [forward_ai_cmd_v2.cpp](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/forward_ai_cmd_v2.cpp#L659-L954) | UDP受信、機種別計算、停止処理、送信判断、デバイスへの出力が同じループにある。計算結果と送信要否を機種側で決める |
| [forward_robot_feedback.cpp](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/forward_robot_feedback.cpp#L162-L236) | 購読と配信を共通にし、`AtlasOdometry` が作る外部用・内部用の帰還を別々に渡す |
| [robot_packet.h](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/robot_packet.h)、[robot_feedback_packet.h](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/robot_feedback_packet.h)、[packet_codec.py](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/packet_codec.py) | C++とPythonで照合するパケット処理。PCのGUI、診断、FW更新からもPython版が使われる |
| [robot_command_ops.h](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/robot_command_ops.h)、[config_packet.h](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/config_packet.h)、[diag_packet.h](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/diag_packet.h)、[path_packet.h](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/path_packet.h) | `fillCommandFields` や位置制御の設定・診断には制御器の型が必要。バイト列の操作だけを取り出すと、共通処理からOrionの制御器への依存を外せる |
| [feedback_stream.h](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/feedback_stream.h)、[feedback_subscribers.h](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/feedback_subscribers.h) | 共通帰還の検査と購読管理を共用する。Atlas固有の追加フレームは帰還周期と受理番号の照合を保つ |
| [位置制御](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/control/position_controller.cpp)・[経路追従](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/control/path_follower.cpp) と [操舵](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/atlas_strategy.h)・[移動設定](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/atlas_motion.h)・[移動推定](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/atlas_odometry.h) | 位置制御・経路追従はOrionに、操舵・移動設定・移動推定はAtlasに置く。Atlas側では `observe` と `bounds` で得た帰還情報が `plan` に使われる |
| [atlas_spi.h](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/atlas_spi.h)、[atlas_spi.py](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/atlas_spi.py) | SPIの排他、転送間隔、古い指令の破棄、起動時の空読み、片方が終了したときの再起動をA7Z側で扱う |

## PCツール・起動・保守・シミュレーション

- **PCツール**　[main_network.py](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/host/lib/main_network.py) では、共通パケットから機種に合わせて表示値が選ばれます。GUI、CLI、Web管理画面はPC側に置き、パケットの読み書きはSBCと共用します。
- **起動と配備**　[device.py](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/deploy/device.py) と [install.py](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/deploy/install.py) でSBC、機体番号、NIC、UARTを照合し、起動方法を選びます。A7Zの個別導入は別経路です。PCの [fleet](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/host/lib/fleet/deploy.py) からも機体設定の処理が参照されます。
- **FW更新**　[mcu_update.py](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/firmware/mcu_update.py) の版照合、差分選択、書き込み後の照合を共用します。対象基板と更新順序は機種ごとに決まります。Orionは周辺基板の後にMain、[AtlasのSPI更新](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/firmware/atlas_spi_update.py)はMainの確定後にSub、ステア、電源の順です。[PC側の更新ツール](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/host/apps/atlas_update.py)で通常中継を停止・復帰し、停止指令の応答を確認します。
- **シミュレーション**　[cm4_sim.cpp](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/cm4/bridge/cm4_sim.cpp) はOrionの位置制御・経路追従を実機と共用します。[host/atlas_sim](https://github.com/ibis-ssl/Orion_CM4/blob/115828478fc930b9025a8b14ae7956dcb7553f59/host/atlas_sim/strategy.cpp) はAtlasの操舵計算を使います。各制御器をUARTやSPIを開かずにテストできる状態に保ちます。

## robotsでの配置案

![OrionとAtlasのSBCはUDP中継とパケット処理を共用し、PCはパケット処理を直接参照する案。電源FWは各機種に置く。](figures/sbc-layout.svg)

PCでも使うパケット処理と、SBCで動くUDPの中継を分けます。PCのGUIからパケットを作るだけなら、Linuxのデバイスや制御器を組み込まずに済みます。下表のフォルダ名は未確定です。

| 配置案 | ここに置く処理 | 利用する側 |
| --- | --- | --- |
| `shared/protocol/` | 指令・帰還の読み書き、CRC、Main向け指令の組み立て、C++とPythonの一致検査 | 両機種のSBC、PCツール、シミュレータ |
| `shared/bridge/` | UDP受信、最新指令の保持、購読、ループバック、診断送信 | 両機種のSBC、購読管理はOrionのシミュレータ |
| `tools/` | 版照合と差分更新の共通処理 | 両機種のFW更新ツール |
| `orion/sbc/` | 位置制御、経路追従、UART、起動API、カメラ、Orionの更新手順 | Orion実機、制御部分はOrionのシミュレータ |
| `atlas/sbc/` | 操舵、移動推定、追加帰還、Main接続、A7Zの起動、Atlasの更新手順 | Atlas実機、操舵部分はAtlasのシミュレータ |

実機用の2プロセスを維持し、機種側の起動処理で必要な機能を組み合わせます。共通のパケット処理から機種別の制御器やデバイスへの依存は外します。たとえばcraneの指令形式を変更するときは `shared/protocol/`、操舵の巻き戻しを調整するときは `atlas/sbc/`、SPIの転送を変更するときは `atlas/sbc/` と `atlas/main/` を確認します。
