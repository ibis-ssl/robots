# AtlasのUSB給電と無線の選択

[機体SBCの概要](sbc_operations.md)・[起動判定の試験](work_log/active/2027-01-02-atlas00-usb-role.md)・[内蔵と外付けの比較結果](work_log/active/2027-01-02-atlas00-wifi-compare.md)

## 給電経路とデータ接続

**給電元を変えるときは、先にシャットダウンし、電源を切って元の給電を外す。機体とUSBから同時に給電しない。** 機体給電時に①へPC・充電器・給電するハブをつながない。Device表示中でも電源ラインは分離されない。

| 起動条件 | USB 2.0端子① | USB 3.1端子② |
| --- | --- | --- |
| 開発用USB給電、Main停止、A7Z給電基板は装着したまま | 給電入力に使用。Deviceのまま | 空きまたはTX20U |
| 機体給電、Mainから有効な帰還あり | 起動時にHost。TX20Uなどの周辺機器用 | カメラ、TX20Uまたは空き |
| Mainが応答しない、電圧不明、条件不一致 | 役割を操作しない。標準起動はDevice | 変更しない |

0番ではUSBの役割を起動時に一度だけ選ぶ。無線は内蔵を使う。外付け無線のドライバー、自動接続、無線の切り替えは別の作業で、今回のサービスは行わない。

### 給電の判定に使える条件

**現行の配線でA7Zが直接観測できる信号からは、端子①の給電方向を確定できない。** 0番では、USB給電でもA7Zの給電基板を外さず、機体給電時だけMainが動作する。そこで起動時にMainの帰還と機体電圧で機体給電を間接的に確認する。USB給電中もMainが動作し得る構成には導入しない。

| 判定候補 | 制約 |
| --- | --- |
| 端子①のVBUS、電源管理IC、ADC | [J16のVBUS](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_cubie_a7z_schematic_v2.00.pdf#page=13)はFB2を経て[40ピンヘッダーJ11](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_cubie_a7z_schematic_v2.00.pdf#page=14)の5 Vと合流する。合流前の電流方向や外部入力だけを測る信号がない。 |
| Type-C、Linuxの電源表示 | ①のCC1・CC2は各5.1 kΩで固定プルダウン。0番の `port1` の役割はソフトから変わる。`usb2-vbus` とET7304の電源情報は[端子②のJ4](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_cubie_a7z_schematic_v2.00.pdf#page=12)に対応する。 |
| [D+・D−の接続検出](work_log/active/2027-01-02-atlas00-usb-power-path.md#データ線による接続検出) | USBリセット前に相手のプルアップを識別できれば周辺機器の接続を推定できる。現行のDevice起動で自機の影響を除けるかは未検証。給電方向は確定できない。 |
| USB通信の有無 | PCと通信中ならHost化を見送れる。充電器や給電専用ケーブルでは通信がなくてもUSB給電される。TX20UのUSB IDが分かるのはHost化した後。 |
| [給電基板V1](../atlas/hardware/a7z/Pinout.md#保護と給電) | 降圧ICのPGは未配線。LEDドライバーはA7Zの3.3 Vで動くため、実装されていても応答から給電元を特定できない。 |

Mainから独立させる場合は、機体側の降圧前に6S電源が有効かどうかを検出し、絶縁またはレベル変換した信号をA7Zに追加する案がある。断線・判定不能時はDeviceを維持する。これは同時給電を避ける運用が前提で、USB入力そのものの検出や逆流防止には別途、合流前の電源経路を扱う回路が必要になる。[回路図と0番の照合記録](work_log/active/2027-01-02-atlas00-usb-power-path.md)を参照。

### 起動時の選択

[サービス](../atlas/sbc/atlas-usb2-role.service)は中継の起動後に[判定処理](../atlas/sbc/usb2_role.py)を1回実行する。SPIを開くのは従来どおり中継だけで、判定側は指令を送らない。

1. 機種・プロファイル・対象カーネルとUSB0のDevice固定設定を照合する。UDCが未接続でガジェットもない場合だけ進む。
2. `atlas-spi.service` 内でSPI2を開く帰還プロセスとUDPソケットを照合し、ローカルで[帰還を購読](../specs/common/feedback_subscription.md)する。約15秒以内に[Atlasの帰還](../specs/common/feedback_packet.md)の同期・長さ・CRC、Mainの送信連番、機体電圧が判定条件を連続して満たすことを確認する。電圧範囲は6S機の識別用で、走行可否や充電の判断には使わない。
3. 中継の同一性・帰還の鮮度・USB未使用を再確認し、条件を満たした場合だけ `usb_host` を1回読み出し、`otg_role` で照合する。タイムアウト時は変更しない。以後、通信断・機器の抜き差し・中継の再起動による再判定は行わない。

[RadxaのHost固定手順](https://docs.radxa.com/en/cubie/a7z/hardware-use/type-c)はUSB給電と兼用する0番には適用しない。**このカーネルで `usb_otg` を読み出さない。** Device固定起動では自動検出処理の初期化が行われない。sysfsの `usb_*` を一括で読まない。

### 導入と確認

稼働中の0番には導入済み。対象はRadxa Cubie A7Z、Linux `6.6.98-8-aw2511`、標準のDevice起動とAtlas SPI中継。別のカーネルでは適合確認を行うまで判定処理が操作を見送る。SBC上のrobotsルートで、上記の配線条件を満たす個体だけに次回起動から有効にする。

```sh
sudo install -D -o root -g root -m 0644 atlas/sbc/usb2_role.py /usr/local/libexec/atlas-usb2-role.py
sudo install -o root -g root -m 0644 atlas/sbc/atlas-usb2-role.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable atlas-usb2-role.service
```

起動後に次を確認する。サービスは一度正常終了すると `active (exited)` になる。これは判定の完了を示す。選択した役割はログと `otg_role` で確認する。

```sh
journalctl -b -u atlas-usb2-role.service -o short-monotonic
cat /sys/devices/platform/soc@3000000/10.usbc0/otg_role
lsusb -t
systemctl is-active atlas-spi.service
```

判定だけを確認する場合は `sudo python3 -I /usr/local/libexec/atlas-usb2-role.py`。Hostへ変更済みなら何もしない。自動判定を取りやめるときは `sudo systemctl disable atlas-usb2-role.service` を実行し、安全に電源を切った後、次の起動で標準のDeviceに戻ったことを確認する。サービスの停止だけでは現在の役割は戻らない。

## 認識済みの無線を選ぶ手順案

1. 外付けはポート番号や `wlan1` の名前に依存せず、USB ID `35bc:0108` と対応する無線インターフェイスで識別する。ストレージ状態、ドライバーなし、認証失敗では内蔵を使う。
2. 起動時に優先する無線を選ぶ。0番の測定場所では内蔵優先を推奨する。外付け優先の構成も選択可能にし、接続・疎通確認が制限時間内に成功しなければ内蔵へ戻す。電波強度だけで運転中に行き来させない。
3. 機体用固定IPは選択したNICのみに持たせる。切り替え時は停止を確認して中継を止め、旧経路を解放し、新経路のIP・近隣キャッシュ・診断と帰還のマルチキャスト経路を確認して中継を再開する。走行中の切断は停止扱いにし、古い指令を引き継がない。FW更新中には経路を切り替えない。
4. [プロファイル](../cm4/deploy/profiles/atlas-cubie-a7z.json)、[起動待ち](../cm4/deploy/systemd/atlas-spi.service)、[機体とIPの照合](../cm4/deploy/device.py)で同じ選択結果を使う。[中継の起動](../atlas/sbc/atlas_spi.py)には診断用 `--multicast-if` を明示し、[帰還側の機体IP](../shared/bridge/forward_robot_feedback.cpp)と一致させる。既定経路の優先度だけを変更してもこの条件は満たせない。
