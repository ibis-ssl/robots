# Orion BLDCの初回導入と並列更新

- 作業日　2026-08-26
- セットアップ　CM4、Main、CAN1・2、左右2台
- 保管理由　基板統合前の構成・手順の記録

[保管一覧](README.md)

## 作業記録

2026-08-26に左右2台へ初回導入し、CM4→Main→CAN1 node 16/CAN2 node 17の並列更新を確認した。63,592 byte、CRC32C `0xC22DAE9C`のDebug imageを通常13.965秒、UART/CAN複合故障注入時14.047秒で更新した。両台のapplication・metadata readbackは生成物とSHA-256一致、board ID 0/1保持、USART1 2 Mbps起動ログとCAN受信復帰を確認済みである。
