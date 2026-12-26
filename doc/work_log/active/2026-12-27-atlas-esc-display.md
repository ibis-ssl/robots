# Atlas SubからMainへESC温度と入力電圧を送信しOLEDに表示

- 作業日　2026-12-27
- セットアップ　Windows開発PC、robots 7c329e9に変更を追加。Atlas 0番機、通常給電、静止、SW5解放。A7Z（ibis、192.168.20.100）からJ15 SPI2、Main CAN1経由。ST-Link VCP COM167、2 Mbps。Main A世代45（1798297813、036061D7）とSub 1798303769（157F6ACC）から更新。

[作業ログ一覧](../../work_log.md)・[CAN配置](../../../atlas/main/doc/design/atlas_can.md#atlas-subの周期通知)・[表示](../../../atlas/main/doc/design/local_modes_oled.md)

## 変更内容

CAN1 0x204の先頭速度とDLC8を維持し、末尾にESC電圧、温度、状態を追加。KISSのCRC正常な同一フレームを使用する。MainはCAN2の同一IDをC610として扱う。旧Subは速度のみ有効。以前の電圧0x214、周期・再試行・制御の受信期限は維持。Orionでは末尾が角度のためAtlasだけを拡張した。craneやJ15の通信に変更なし。

## 試験と終了状態

Sub通常版と診断4種、MainのA/B両スロットをビルド。ZigによるSubホスト試験とMain Script/test_drivers.pyを実行。負温度、正常、旧形式、タイムアウト、長さ・状態不正、再送時の最新値、CAN2との分離を確認。OLEDモックで6.1の42 ℃・24.81 V、2.6の−5 ℃・24.81 V、M4の43 ℃・24.80 V、途絶と表示期限切れの処理を確認した。

0番機は中継を一時停止し、infoとplan、転送物のSHA-256照合後にMain、Subの順で更新。MainのスロットB（世代46、1798304337、964B9543、117724 B）を仮起動後に確定。Sub通常版（1798304289、6D3B9E97、21556 B）を照合。ステア・電源・ブートは変更なし。更新後の再照会でMainのconfirmedとready、SubのASB1APP1、atlas-spiの復帰、停止指令の応答番号10件を確認。実駆動なし。ログは開発PCの tmp/esc-8f1d1cc0c0.log と tmp/esc-460ae3d3d3.log。

02:01:35から8秒の tmp/ir-020135.txt でESCの報告は43 ℃、24.41～24.81 V、0 eRPM。PWM表示1500 µs。0x204の送信完了累計405→655、再試行17→32。TEC、REC、Bus-Off、ESC CRC異常は0、UART errは1で変化なし。txdropは7→13、再送なしの電圧0x214は80枠中74件完了。Main実機の受信バイト列とOLED実画面は未確認。12月25日の接続記録と12月27日の帯域・再試行ログは同一ID・DLC、当時の試験条件を参照できるため維持した。
