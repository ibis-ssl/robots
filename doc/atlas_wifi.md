# AtlasのUSB給電と無線の選択

[機体SBCの概要](sbc_operations.md)・[起動判定の試験](work_log/active/2027-01-02-atlas00-usb-dpdm.md)・[内蔵と外付けの比較結果](work_log/active/2027-01-02-atlas00-wifi-compare.md)

## 給電経路とデータ接続

**給電元を変えるときは、先にシャットダウンし、電源を切って元の給電を外す。機体とUSBから同時に給電しない。** 機体給電時に①へPC・充電器・給電するハブをつながない。Device表示中でも電源ラインは分離されない。

| 起動条件 | USB 2.0端子① | USB 3.1端子② |
| --- | --- | --- |
| PCのUSB給電、機体給電なし | 給電入力に使用。Deviceのまま | 空きまたはTX20U |
| 機体給電、①にTX20Uを接続済み | 起動時に接続を検出してHostへ移行 | カメラなど |
| 機体給電、①が空きまたは変換アダプターのみ | Deviceのまま | TX20Uなど |
| 判定前にUSB使用中、測定不成立、対象外の設定 | 役割を操作しない | 変更しない |

0番の[サービス](../atlas/sbc/atlas-usb2-role.service)は起動時だけ動作する。端子①に使う機器は電源投入前に挿しておく。起動後の抜き差しで役割を再選択しない。内蔵Wi-Fiを維持し、外付け無線ドライバーの導入・接続先の変更は行わない。

### 給電の判定に使える条件

**この判定で分かるのは周辺機器の接続候補まで。給電元や電流の向きは測れない。** 0番では機体とUSBの給電を排他にし、USB給電には試験済みのPCとケーブルを使用する。[データ線に電圧を与える充電器](https://www.ti.com/lit/ds/symlink/tps2514a.pdf#page=11)など未確認の接続先を使う場合は、事前に自動判定を無効にする。給電方向の直接検出や逆流防止には合流前の電源経路を扱う回路が必要になる。

[給電経路の調査](work_log/active/2027-01-02-atlas00-usb-power-path.md)と[接続状態の実測](work_log/active/2027-01-02-atlas00-usb-dpdm.md)を参照。

| 判定候補 | 制約 |
| --- | --- |
| 端子①のVBUS、電源管理IC、ADC | [J16のVBUS](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_cubie_a7z_schematic_v2.00.pdf#page=13)はFB2を経て[40ピンヘッダーJ11](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_cubie_a7z_schematic_v2.00.pdf#page=14)の5 Vと合流する。合流前の電流方向や外部入力だけを測る信号がない。 |
| Type-C、Linuxの電源表示 | ①のCC1・CC2は各5.1 kΩで固定プルダウン。0番の `port1` の役割はソフトから変わる。`usb2-vbus` とET7304の電源情報は[端子②のJ4](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_cubie_a7z_schematic_v2.00.pdf#page=12)に対応する。 |
| USB通信の有無 | PCと通信中ならHost化を見送れる。充電器や給電専用ケーブルでは通信がなくてもUSB給電される。TX20UのUSB IDが分かるのはHost化した後。 |
| [給電基板V1](../atlas/hardware/a7z/Pinout.md#保護と給電) | 降圧ICのPGは未配線。LEDドライバーはA7Zの3.3 Vで動くため、実装されていても応答から給電元を特定できない。 |

### 起動時の選択

[判定処理](../atlas/sbc/usb2_role.py)はMain、SPI中継、ネットワーク、機体電圧を参照しない。

1. 起動後8秒以降に機種・プロファイル・カーネル・USB0のDevice固定設定とUDCのアドレスを照合する。Device待機中でガジェットがなく、Deviceのクロックが有効、両Hostのクロックが停止中の場合だけ測定する。
2. `/dev/mem` を読み取り専用で開き、UDCの1ページにあるISCRのD+（bit 26）とD−（bit 27）を読む。約5 ms間隔で64回とも0番の実測値 `0x4703f000`（D+ High、D− Low）に一致した場合だけHost候補にする。両線Low、逆極性、状態変化、50 ms超の途絶、読取不能時は切り替えない。
3. マッピングを閉じた後で `usb_host` を1回読み、`otg_role` とUSB0直下の認識結果を確認する。USB IDは切り替え後に判明する。4秒待っても列挙されず、役割がHostのままでガジェットもなければDeviceへ1回戻す。再試行はしない。

[RadxaのHost固定手順](https://docs.radxa.com/en/cubie/a7z/hardware-use/type-c)はUSB給電と兼用する0番には適用しない。**このカーネルで `usb_otg` を読み出さない。** Device固定起動では自動検出処理の初期化が行われない。sysfsの `usb_*` を一括で読まない。

### 導入と確認

稼働中の0番には導入済み。対象はRadxa Cubie A7Z、Linux `6.6.98-8-aw2511`、標準のDevice起動、debugfsのクロック表示と読み取り専用の `/dev/mem` マッピングが使える環境。別のカーネルでは適合確認を行うまで判定処理が操作を見送る。SBC上のrobotsルートで、上記の配線条件を満たす個体だけに次回起動から有効にする。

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
lsusb
systemctl is-active atlas-usb2-role.service
```

TX20Uは最初に `0bda:1a2b` で見え、その後 `35bc:0108` に変わることがある。サービスの記録は最初のIDなので、最終状態は `lsusb` で照合する。

判定だけを確認する場合は `sudo python3 -I /usr/local/libexec/atlas-usb2-role.py`。Hostへ変更済みなら何もしない。自動判定を取りやめるときは `sudo systemctl disable atlas-usb2-role.service` を実行し、安全に電源を切った後、次の起動で標準のDeviceに戻ったことを確認する。サービスの停止だけでは現在の役割は戻らない。

## 認識済みの無線を選ぶ手順案

1. 外付けはポート番号や `wlan1` の名前に依存せず、USB ID `35bc:0108` と対応する無線インターフェイスで識別する。ストレージ状態、ドライバーなし、認証失敗では内蔵を使う。
2. 起動時に優先する無線を選ぶ。0番の測定場所では内蔵優先を推奨する。外付け優先の構成も選択可能にし、接続・疎通確認が制限時間内に成功しなければ内蔵へ戻す。電波強度だけで運転中に行き来させない。
3. 機体用固定IPは選択したNICのみに持たせる。切り替え時は停止を確認して中継を止め、旧経路を解放し、新経路のIP・近隣キャッシュ・診断と帰還のマルチキャスト経路を確認して中継を再開する。走行中の切断は停止扱いにし、古い指令を引き継がない。FW更新中には経路を切り替えない。
4. [プロファイル](../cm4/deploy/profiles/atlas-cubie-a7z.json)、[起動待ち](../cm4/deploy/systemd/atlas-spi.service)、[機体とIPの照合](../cm4/deploy/device.py)で同じ選択結果を使う。[中継の起動](../atlas/sbc/atlas_spi.py)には診断用 `--multicast-if` を明示し、[帰還側の機体IP](../shared/bridge/forward_robot_feedback.cpp)と一致させる。既定経路の優先度だけを変更してもこの条件は満たせない。
