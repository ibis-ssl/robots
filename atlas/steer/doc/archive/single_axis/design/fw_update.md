> **参考資料・旧1ステア駆動仕様（現行仕様ではない）**
> 本文中の「現行」「確定」「通常」は作成当時の1ステア構成を指す。配線、設定形式、通信、出力条件、書込手順を現行2ステアへ適用しない。
> 現行の正は[2ステア仕様と文書一覧](../../../overview.md)。本文は経緯・比較のために保存する。

> 2026-11-11: 現行V4はハード識別子・メタデータV3・TARGET(op6)を必須とし、V4ブートの初回導入が必要。以下は旧1軸更新設計。 [現行2軸仕様](../../../records/2026-11/dual_v4_implementation.md)。

# CAN更新とST-Link書き込みの実装契約

2026-09-11。対象はSTM32G474CB、内蔵Flash 128 KiB。Orionのシーケンスを参考にした、本ボード固有のプロトコルである。通常制御の単発コマンドとは別に、更新中の受信位置・ブロックをRAMで管理する。

## メモリーと起動

| 領域 | 先頭 | サイズ | 通常更新での書込み |
|---|---|---:|---|
| ブート | 0x08000000 | 16 KiB | 禁止 |
| アプリ | 0x08004000 | 96 KiB | 許可 |
| メタデータ | 0x0801C000 | 4 KiB | 許可 |
| 設定A | 0x0801D000 | 4 KiB | 禁止 |
| 設定B | 0x0801E000 | 4 KiB | 禁止 |
| 旧キャリブレーション予約 | 0x0801F000 | 4 KiB | 禁止 |

独立した`G474_Boot.elf/bin`と`G474_SWCLDvier.elf/bin`を生成する。ブートはDebugでも`-Os`を使用する。アプリのVTORは0x08004000。通常ELFには設定を含むロードセグメントがないことを`fw_image.py --elf`で検査する。

ブートはPB8/PB9をLOWに保ち、PWM・キャリブレーション・原点探索を行わない。起動時にメタデータ、アプリ全体CRC、初期SPのRAM範囲・8 byte整列、Reset_HandlerのThumb bit・アプリ範囲を検証する。正常ならPLLを変更する前にアプリへ移る。アプリ未確定・破損ならCAN更新を無期限に待つ。書込み中の電源断後も、設定A/Bから起動時offsetを読み出して同じCAN IDで待機する。

アプリからの更新要求はISRで記録し、mainで保守排他・モーター停止を確認する。TAMP BKP0Rに`0x53574254`を記録してリセットする。ブートがこの一回限りの要求を消費した場合も、正常アプリを起動せず更新待機する。単一アプリ領域のため、途中中断時の旧アプリへのロールバックは行わない。

通常単発コマンドのMCUリセット（`0x408＋offset`、`02 00 00 00 00`）もブートで受け付け、受信処理時に無条件で即時リセットする。更新途中なら中断され、再起動後は通常のアプリ検証結果に従う。更新用REBOOTとは異なり応答を送らない。

## フレーム

Classic CAN、標準11 bit ID、1 Mbps、全更新フレーム8 byte、little-endian。offsetは設定から読んだ0または0x10。

| ID | 方向 | 内容 |
|---|---|---|
| 0x600＋offset | ホスト→ボード | 制御: opcode u8、argument u24、value u32 |
| 0x601＋offset | ホスト→ブート | データ: frame_index u16、データ6 byte |
| 0x602＋offset | ボード→ホスト | 応答: opcode u8、status u8、frame_index u16、result u32 |

拡張ID、RTR、CAN FD、DLC不一致は受理しない。他ノードのIDは受信フィルターで排除する。1ノードには1ホストからのみ更新する。複数ホストの更新排他・認証は本契約に含めない。

| opcode | 名前 | argument / value | 成功時result |
|---:|---|---|---|
| 0x01 | ENTER | 0 / 0 | ブート応答時の受信済み長 |
| 0x02 | INFO | 0 / 0 | アプリ容量98304 |
| 0x03 | IMAGE_SIZE | 0 / 0 | 確定済みアプリの長さ |
| 0x04 | IMAGE_CRC | 0 / 0 | 確定済みアプリのCRC32 |
| 0x10 | BEGIN | イメージ長 / イメージCRC32 | 0 |
| 0x11 | BLOCK | アプリ先頭からのbyte位置 / 0 | 受信済み長 |
| 0x12 | COMMIT | 当該ブロック位置 / 256 byte CRC32 | 確定した受信済み長 |
| 0x13 | FINISH | 0 / 0 | 全長 |
| 0x14 | REBOOT | 0 / 0 | 受信済み長 |
| 0x20 | DATA応答専用 | 制御要求には使用不可 | 受信済み長 |

IMAGE_SIZE/IMAGE_CRCはセマンティックなFWバージョン番号の代わりとなるイメージ識別情報。アプリでもINFO/IMAGE_SIZE/IMAGE_CRCを受け付け、mainから応答する。未確定イメージにはstatus=2を返す。通常コマンドには形式バージョンを追加しない。

status: 0成功、1形式不正、2状態不正、3範囲不正、4 CRC/ベクタ不正、5 Flash失敗、6ブロック未完了。制御応答のframe_indexは0。データ応答は対象frame_indexを返す。その他のresultは受信済みイメージ長であり、失敗応答の値だけで再開位置を変更してはならない。

## 転送シーケンスと再送

1. ENTERを送る。アプリは停止・リセットし、ブートがENTER再送へ応答する。ホストは2秒応答待ち、最大3回を初期値とする。
2. INFOで容量を確認する。BEGINで8～98304 byteの長さと全体CRCを指定する。メタデータを先に消去し、その後アプリ96 KiBを消去する。BEGIN待ちは10秒。設定・ブートを消去しない。
3. BLOCKで次の連続位置を指定する。先頭0、以後256 byte刻み。受信済み位置以外を拒否する。
4. 256 byteを6 byteずつ43フレームに分割する。frame_indexは0～42。最後のフレーム末尾2 byteは転送上のpaddingで無視する。イメージ末尾の不足byteは0xFFで埋める。各フレームの応答を待って次へ進む。
5. COMMITで256 byte全体のCRCを検証する。イメージ末尾のpaddingが0xFFであることを確認し、8 byte境界までFlashへ書き、読み戻し照合する。受信位置が応答値と一致することをホストで確認する。
6. 全ブロック後にFINISHを送る。全体CRC・ベクタ検証後にメタデータ本文、最後に独立した8 byteの確定マーカーを書き込む。IMAGE_SIZE/IMAGE_CRCの読戻しと元ファイルを照合する。
7. REBOOT。通常アプリの10 Hzステータスで起動を確認する。FINISH成功後に再起動応答だけを失った場合、転送のやり直しは必須ではない。

通常応答待ちは1秒、最大3送信。受信中BLOCKの重複はデータを破棄しない。同じframe_index・同じデータの再送は成功、内容が異なる重複は拒否する。COMMIT応答を失って再送した場合、直前の位置とCRCが一致すれば再書込みせず成功を返す。FINISHも確定後の再送を受け付ける。BEGINの再送は新規開始として受信内容を消去するので、BEGIN応答前にデータを送らない。

中断・電源断後はBEGINから再実行する。Flashプログラム失敗後は同じ64 bitワードの再書込みを避け、BEGINで消去してやり直す。通信が途絶してもブートは出力停止のまま待つ。

CRCはCRC-32/ISO-HDLC（反転多項式`0xEDB88320`、初期値`0xFFFFFFFF`、最終XOR`0xFFFFFFFF`）。Python `zlib.crc32`と一致する。CRC32Cではない。

## 起動メタデータ

0x0801C000から32 byte。各要素はu32: magic=`0x53574150`、magic反転、size、CRC32、size反転、CRC32反転、予約0、予約0。CAN更新では本文24 byteを書き終えてから先頭8 byteを確定する。起動時はマーカーだけでなく全体CRCを毎回確認する。

## ツールとST-Link更新

```powershell
python -m pip install -r Script/requirements-fw-update.txt
python Script/fw_image.py build/Release/G474_SWCLDvier.bin --elf build/Release/G474_SWCLDvier.elf
# 初回のみブートも導入する。実機を接続した書込み操作。
powershell -ExecutionPolicy Bypass -File Script/flash.ps1 -Configuration Release -Provision -Serial <ST-Link serial>
# 通常更新は設定A/B・旧キャリブレーション・ブートを保持する。
powershell -ExecutionPolicy Bypass -File Script/flash.ps1 -Configuration Release -Serial <ST-Link serial>
python Script/can_fw_update.py build/Release/G474_SWCLDvier.bin --interface slcan --channel COM5 --offset 0x10
```

ST-Link処理は接続対象の12 KiB設定・旧キャリブレーション領域と16 KiBブートを`Script/log/flash_backup/<日時>/`へ保存してから開始する。通常更新では実装と同じブートbinが導入されていなければ拒否する。初回導入は`-Provision`で明示し、ブートだけを追加書込みする。任意のELFや全チップ消去をCLIへ渡さない。

メタデータ本文を`+8`から通常書込みしてページを消去し、マーカー部分を未プログラムのまま残す。アプリ書込み・検証と設定の完全一致照合後、`--skipErase`で確定マーカーだけを書く。全CLI接続は`mode=UR`と`-halt`を使用し、途中にアプリを実行しない。最終メタデータの読戻し後にリセットする。`-NoVerify`は拒否する。設定照合に失敗した場合は起動許可を確定せず、バックアップを保持する。

初回ブート自体の導入中に電源断した場合はST-Linkから再導入する。任意の外部ツールでの全チップ消去による設定保持は保証できない。旧`ma732_calibration_flash.ps1`は旧領域専用であり、新設定の読書きにはRTT保守GUIを使う。

## 検証

`Script/test_fw_update.ps1`でCエンジンの範囲、CRC、重複フレーム、COMMIT再送、途中再起動、全メタデータdoublewordでの書込み失敗を検証する。PythonテストはELFロード範囲、ベクタ、ST-Linkの設定保持・最終確定順序・ブート不一致拒否、CAN応答のノード照合・再送を検証する。

実機への書込み・電源断試験はこの実装作業では行っていない。FlashのDBANK設定、CAN 2台同時接続、ブート待機からの復旧、設定保存と更新の電源断試験を実機受入試験に含める。

2026-09-12実機確認: 接続対象はFlash容量256 KiB。実容量検査は128／256 KiBに対応し、上表の下位128 KiB配置を維持する。ST-Link／CAN更新と上位128 KiBの保持を実機ログで確認した。
