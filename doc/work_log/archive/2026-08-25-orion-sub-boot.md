# Orion Subの初回導入と故障注入

- 作業日　2026-08-25
- セットアップ　STM32F303、ST-Link、COM167、CM4、Main、OFW-CAN v2
- 保管理由　初回導入時のFlash配置・消去試験を含むため

[保管一覧](README.md)

## 作業記録

- bootloader: 1,344 byte、vector `0x08000000`
- application Debug: 63,672 byte、vector `0x08004000`
- image CRC32C: `0x54A88A33`
- metadata CRC32C: `0x101D8A68`
- CRC32C既知ベクトル、metadata構造、PowerShell構文検査に合格
- G474接続中にsub書込みを試みた場合、Device ID guardが書込み前に拒否することを確認
- 2026-08-25、接続先スワップ後のsub側ST-Linkは`002D00373033510635393935`、Device IDは`0x422`
- 128 KB FlashとOption Bytesを退避後、bootloader、application、metadataを個別にprogram/verifyして初回導入に成功
- 導入後のPCはapplication内、VTORは`0x08004000`、例外maskはすべて0
- ST-Link VCPのCOM167からUSART1 2 Mbpsログを取得し、battery値、CAN受信カウンタ、センサ値の連続更新を確認
- 通常更新スクリプトでmetadata無効化、application page個別消去、application/metadataのprogram/verify/resetに成功
- v2 bootloader: Flash 3,248 byte、RAM 3,376 byte、`-Werror` build成功
- CM4→Main→Subで65,168 byte、CRC32C `0xF692FBA9`の更新に成功
- 正常更新8.287～10.437秒、UART/CAN複合故障注入更新14.186秒
- CAN欠落はchunk再送、重複はbitmapで無視、逆順はsequence位置へ格納、payload破損はchunk CRCで検出して回復
- ST-Link readback 65,168 byteのCRC32Cが`0xF692FBA9`で送信imageと一致
- 更新後VTOR=`0x08004000`、COM167で2秒間2,646 byteのログとCAN受信カウンタ更新を確認
