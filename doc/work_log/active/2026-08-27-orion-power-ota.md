# Orion電源基板の昇圧中のOTAと復帰

- 作業日　2026-08-27
- セットアップ　F303、ST-Link、CM4、Main、Power、UART

[作業ログ一覧](../../work_log.md)

## 作業記録

両機種の電源文書に含まれる同一の記録。Atlasでの試験結果は含まない。

- 2026-08-27、ST-Linkでbootloaderを書込み後、reset直後にUART起動ログと全自己診断を確認した。昇圧動作中からCM4→Main→Power OTAを実行し、`power_safe_state=confirmed`後に65,244 byteを13.848秒で更新した。更新前にUARTで`PW 0 / BV 0 / Ch 0`を確認し、更新後は待機せずアプリ起動ログへ復帰した。build IDとCRC32Cも期待バイナリと`SAME`である。
