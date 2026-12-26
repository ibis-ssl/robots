# Orion BLDCのブート書き込みと更新照合

- 作業日　2026-08-27
- セットアップ　CM4、Main、CAN、ST-Link、BLDC

[作業ログ一覧](../../work_log.md)

## 作業記録

2026-08-27に左右2台を並列更新し、CM4上で両方が期待バイナリと`SAME`になることを確認した。

- 2026-08-27にbootloaderを`-Werror`で再ビルドし、board ID 0/1の両実機へST-Linkで先頭領域を書込み・verifyした。周期CAN通信中のresetでも各board IDを保持して`start main loop!`へ復帰した。続いてCM4→Main経由で64,360 byteをCAN1 node 16へ17.157秒、CAN2 node 17へ14.300秒で更新した。両基板ともCAN受信、両モーター出力`+0.0 V`、期待CRC32C `0x53456172`との`SAME`を確認した。
