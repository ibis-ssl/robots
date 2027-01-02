# Atlas 0番のUSB 2.0再起動原因を調べ、機体給電時のHost自動選択を導入

- 後続試験　再起動原因の調査と旧方式での起動結果を参照できる。現行の[起動時の判定](2027-01-02-atlas00-usb-dpdm.md)はMainの帰還を使わない。
- 作業日　2027-01-02（開発PCの日付。A7Zの暦と一致しないため起動後秒数で照合）
- セットアップ　robots `0d9721f`、specs `8a43e00`、Atlas 0番、A7Z、Linux `6.6.98-8-aw2511`、J15 SPI2、機体給電、USB 2.0端子にTX20U Nano/Aのみ、内蔵Wi-Fi。走行・FW更新・操作停止。機体給電時だけMain・電源基板が動作し、USB給電時はA7Z単体という運用を利用者に確認。

[作業ログ一覧](../../work_log.md)・[起動判定と解除手順](../../atlas_wifi.md)・[直前の試験](2027-01-02-atlas00-wifi-compare.md#otg試験と終了状態)

## 再起動の調査

利用者の電源操作やリセットはなかった。直前の記録では手動HostからDeviceへ戻した後は正常で、実行時OTGの切り替えを試みた直後に通信が途絶えた。直前の起動のjournalはDevice復帰後で途切れた。PSTORE無効、カーネルの `panic_on_oops=1`、`panic=10`。異常が起きれば自動再起動し得るが、当時の障害ログがなく、直接原因の確定には至らない。

稼働版の `sunxi_usbc.ko.xz`（SHA256 `bd8b3d023b6614558093174de32ab246d186ba5b71b484fa48970384dd21d2c9`）を読み出し、初期化と切り替えの経路を比較した。

- 0番のDevice Treeは `usb_port_type=0`、`usb_detect_type=2`、`usb_detect_mode=2`。[Allwinnerの設定表](https://docs.allwinnertech.com/docs/soc/a733-aiot-linux/software-development/linux-driver-development/allwinner-developer-guide-linux-usb2-zh/)ではDevice固定、PMU状態、PMU通知の組合せ。USB電源検出用のAXP515ノードはdisabled。OS上のType-C電源デバイスはUSB 3側のET7304に属する。
- モジュールの初期化でDevice固定時はDevice用スレッドに進み、OTG起動時の `usb_hw_scan_init` を経ない。実行時の `otg_enable` には、検出モード2で初期化を行わずに `usb_hw_scan` に進む経路がある。そこで使う検出処理の登録は初期化側にある。未初期化の検出処理の呼び出しを再起動原因の最有力候補とした。危険な経路の再現試験は行っていない。
- Radxaの[回路図V1.11](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_cubie_a7z_schematic_v1.11.pdf#page=13)と[V2.00](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_cubie_a7z_schematic_v2.00.pdf#page=13)のJ16、FB2、CC配線を比較した。機体側からもUSB側からも同じ5 V系に電圧が出る。ソフトウェアによる給電方向の直接検出や逆流防止はできない。

## 対策・実機確認

標準のDevice設定を維持し、[判定処理](../../../atlas/sbc/usb2_role.py)と[systemdサービス](../../../atlas/sbc/atlas-usb2-role.service)だけを0番へ導入した。OTGの自動検出機能は使わず、別経路のHost選択を起動時だけ実行する。中継・カーネル・ブート設定・外部無線ドライバー・FWの変更はない。

- 事前に帰還375件のCRCと送信連番を確認。判定のみの試験で64件・24.70 Vを取得。手動でサービスを開始し、Host化とUSB ID `35bc:0108` の列挙を確認した後に有効化した。
- 利用者の許可で機体給電のままA7Zを1回再起動。起動後4.23秒にDevice、10.76秒にサービス開始、11.63秒にHost、11.74秒に64件・24.70 Vの判定成功ログ、12.07秒にTX20Uを列挙。内蔵Wi-Fiの192.168.20.100、SSH、`atlas-spi` の稼働・待受・送信を確認。USBでの列挙のみでTX20Uの無線ドライバーは未ロード。
- USB給電への配線変更は利用者の指定で行わなかった。0番の導入済みコードに仮のsysfsと空の中継プロセス一覧を渡し、帰還なしで15.07秒後もDeviceのまま、USB構成済みなら即座に変更なしとなることを確認。USB給電での実起動、電源の電気的な検証は未実施。
- [単体試験](../../../atlas/sbc/test_usb2_role.py)10件。転送連番の周回、重複、破損、値域外、途絶、給電判定の失効、UDC使用中、誤送信元、切り替え失敗などを確認。Linuxの配備試験はWSLで実行した。

## 記録の整理

[前回のHost試験](2027-01-02-atlas00-tx20u.md)と[無線比較](2027-01-02-atlas00-wifi-compare.md)は当時の役割と条件、再起動の時系列を再利用するため残した。比較記録から本記録を参照し、[SBCの案内](../../sbc_operations.md)から現行の手順へ誘導した。
