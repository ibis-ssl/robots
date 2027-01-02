# Atlas 0番でUSB 2.0のD+・D−を実測し、起動時の役割選択をMainから独立

- 後続試験　USB役割の判定条件と実測結果は引き続き有効。0番の無線ドライバーは後に[DKMSへ登録](2027-01-02-atlas00-tx20u-dkms.md)した。
- 作業日　2027-01-02（開発PCの日付。SBCとは暦が異なるため起動後秒数で照合）
- セットアップ　robots `5905a49` を基に変更、specs `8a43e00`。Atlas 0番、Radxa Cubie A7Z、Linux `6.6.98-8-aw2511`、USB 2.0端子①、変換アダプター、TX20U Nano/A。内蔵Wi-FiでSSH接続。機体給電とPCのUSB給電を電源断で切り替えた。走行・キック・GUI・FW更新は停止。

[作業ログ一覧](../../work_log.md)・[運用と解除手順](../../atlas_wifi.md)・[回路図とカーネルの調査](2027-01-02-atlas00-usb-power-path.md)

## 実測

USB0をDevice待機にし、クロックとUDCの未使用を確認してISCRを約5 ms間隔で読み取った。D+・D−の順にデジタル入力を記載する。電圧や抵抗値は測定していない。初回はHostから `usb_device` へ手動で戻し、以後は標準のDevice起動を使用した。`usb_otg` とレジスターへの書き込みは使用していない。

| 給電 | 端子①と履歴 | D+・D− | ISCR | 同じ値だった件数 |
| --- | --- | --- | --- | --- |
| 機体 | TX20U、HostからDeviceへ戻した後 | High・Low | `4703f000` | 200/200 |
| 機体 | TX20Uを外し変換アダプターのみ | Low・Low | `4303f000` | 600/600（200＋400） |
| PC | PCからUSB給電 | Low・Low | `4303f000` | 600/600 |
| 機体 | Device起動のままTX20Uを挿し直した後 | High・Low | `4703f000` | 400/400 |

## 配備と起動結果

[選択処理](../../../atlas/sbc/usb2_role.py)と[サービス](../../../atlas/sbc/atlas-usb2-role.service)を0番の `/usr/local/libexec/atlas-usb2-role.py` と `/etc/systemd/system/atlas-usb2-role.service` に配備した。旧版は0番の `/var/backups/atlas-usb2-main-5905a49/` に保存。配備前後のSHA256は処理が `50c5ffbd90853a3a477c149e2d7182022e15caf35ac750d24a8a397a89a186a4`、サービスが `157e5234069c03130edee7444e578c7e4e6acbd0e4247babe41fe7be10872698` で一致。

- PC給電でサービス単体を確認後に再起動。起動後8.39秒に64件すべて両線LowでDeviceを維持した。Mainの有効な帰還は不要。
- 機体給電に戻した初回は64件すべて両線LowでDeviceを維持。利用者から未接続または接触不十分の報告があり、接続済みの成功例には数えていない。挿し直しても自動で役割は変わらず、確認専用の実行で64件すべてHigh・Lowとなった。
- TX20Uを挿したままA7Zを再起動。64件すべてHigh・Low。8.58秒にHostへ移行し、9.02秒にUSB0の `5-1` で `0bda:1a2b`（DISK）、11.13秒に同じポートで `35bc:0108`（WLAN）を確認。480 Mbit/sで列挙し、内蔵 `wlan0`、SSH、`atlas-spi` は稼働。TX20Uの無線ドライバーは未ロード。FWとWi-Fi設定は変更なし。
- 生の起動履歴は0番の各起動のjournalを参照した。保持期間に依存するため、主要値を上記に記録した。単発の読取結果は表に集計した。[模擬試験](../../../atlas/sbc/test_usb2_role.py)14件をWindowsとWSLで実行し合格。列挙失敗時の復帰は模擬のみ。

同じD+・D−を示す別の機器や電源とは識別できない。対象は今回のPC給電とTX20Uで、ほかの充電器、Low Speed機器、他個体、電源投入の繰り返し耐久は未確認。AtlasのUSB0固有の処理で、OrionのCM4や機体とcraneの契約に変更はない。

## 記録の整理

[旧判定と再起動の調査](2027-01-02-atlas00-usb-role.md)と[給電経路](2027-01-02-atlas00-usb-power-path.md)は障害の経緯と配線調査を再利用できるため、冒頭に現行方式への案内を追記した。[初回の列挙](2027-01-02-atlas00-tx20u.md)と[無線比較](2027-01-02-atlas00-wifi-compare.md)の試験結果も引き続き有効で、保管への移動はない。
