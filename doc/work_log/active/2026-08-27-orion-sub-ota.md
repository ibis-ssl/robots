# Orion Subのブート書き込みと更新照合

- 作業日　2026-08-27
- セットアップ　CM4、Main、CAN、ST-Link、Sub

[作業ログ一覧](../../work_log.md)

## 作業記録

2026-08-27にCM4→Main→CAN経由更新後、期待バイナリとの`SAME`一致を実機確認した。

- 2026-08-27にbootloaderを`-Werror`で再ビルドし、ST-Linkで先頭領域へ書込み・verifyした。周期CAN通信中のresetでも直ちにUARTの`start sub board`と通常ログへ復帰した。続いてCM4→Main→CAN1で65,912 byteを14.132秒で更新し、起動カウンタ0からの再開、CAN受信、dribbler/servo出力0、期待CRC32C `0x30F89047`との`SAME`を確認した。
