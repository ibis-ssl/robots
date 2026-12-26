# Atlas CANへの移行とステアFWの対応範囲

更新日：2026-11-17。**FW実装・ホスト検証済み、PC/Main未対応・実機結合未確認**。CAN ID・周期・payload等のMain―周辺基板間の接続仕様案は[MainFWのCAN詳細](https://github.com/ibis-ssl/4WS_MainFW/blob/main/doc/design/atlas_can.md)へ移した。
[ID一覧CSV](https://github.com/ibis-ssl/4WS_MainFW/blob/main/doc/design/atlas_can_ids.csv)、[Orion CAN](../../../../specs/common/orion_can.md)、[電源を含む更新契約](../../../../specs/common/firmware_update.md)を参照する。
本書は本FWの移行方法・対応差だけを管理し、共通割当表を再定義しない。

## 現行実装との差

- 現行は`base + can_offset + axis × 0x20`、新設計はFlash保存のboard_idと全体軸番号を使用する。旧can_offsetを名前だけ変えて使用しない。
- 軸異常は共通エラーIDへ移行し、専用軸状態IDの追加案は撤回。値の体系は既存電源と互換にする。
- キャリブレーション通知はSPI初期角度・追加構成有無の2軸8 byte案を約5 Hzで無要求送信する。LUT等の全量周期送信は行わない。
- キャリブレーション通知を更新IDから外すMain側候補は0x510/0x512。既存更新IDは維持する。V4独自更新とOrion更新の既存の方式差は別途確認する。
- 駆動はMainまたはその代役のPC-CANアダプターから同じ通常CANを使う。両者は同時接続しない。RTTはLUT等の限定読出しへ縮小する方針で、現行CAN/RTT共通駆動RPCは移行対象。

現行実装の正本は[CAN仕様](../can_protocol.md)・[共通RPC](../dual_v4_debug_rpc.md)であり、新しいロボット設計へ適合済みではない。
進捗と完了条件は[CAN-02](../implementation_plan.md)で管理する。

## Flash設定の移行

設定形式V4にboard_idを明示的に持たせる方法を推奨する。V3のcan_offset=0/16と混在解釈しない。
UID・hardware・CRC・世代・A/B確定マーカーを維持し、移行でCPR・極性・LUT等の他軸情報を失わない。
旧offsetからID候補を作ることは可能だが、2台の実配置とUIDを照合して明示確定する。未設定をID0として通常CANへ送信しない。
停止中に保存し、再起動でアプリとブートへ同じIDを反映する。

## Mainとの照合情報

照合時のMainは `4WS_MainFW`。現在は [Atlas Main](../../../main/) とステアで [共通仕様](../../../../specs/) を共有している。
以下は統合前の記録。本整理では両repoのspecs参照版を揃え、Mainの接続仕様と管理境界文書を更新する。Main側に既にあった参照更新を含む後続版へ進め、FWコードは変更しない。

`Application/Protocol/power_packet.c`と`orion_telemetry.c`を読取り確認した。
電源のpayloadは既存形式を維持し、Mainデコーダーの8 byte限定・NaN拒否とステア新形式の差はMain側で解消する必要がある。
CANのバス割当・wire単位・周期・キャリブレーション項目等の未決事項はMainFWのCAN詳細に一元化する。上位の角度意味・停止責務・互換性はspecsを参照し、本repoには重複定義しない。

## 実装時に変更する箇所

`dual_settings.*`、`dual_main.c`、`dual_board.c`のフィルター、通常制御入口、`Boot/`、ホスト通信・更新ツール、ログ識別、現行CAN/RPC仕様・HTML・テストを連動させる。
Main側の送受信とspecsの参照版も揃える。旧CANと新CANを自動判別して同時実行する方式は取らない。
ホスト検証→無出力実機→許可された軸の短時間駆動の順で、ID保存・再起動・受信フィルター・停止・周期送信を確認する。

旧入力の[Atlas CSV](../../Core/Src/can_protocol_atlas.csv)は比較参考として保持する。共通エラーの項目名や電源float配置等が共有仕様と一致しない箇所があり、今後の定義の正本にはしない。

## 実装した保存形式

設定V4はboard_idを追加し、旧V3の軸情報と更新offsetを維持する。V3からのID推定は行わない。A/Bページ内に旧ブート互換V3とV4追加レコードを対応付けて保存する。実体は[保存構造](../architecture.md#保存領域)と[検証記録](../records/2026-11/atlas_can_fw_20261118.md)を参照。CAN保守設定は[現行RPC](../dual_v4_debug_rpc.md)に一元化し、RTT書込みは受け付けない。
