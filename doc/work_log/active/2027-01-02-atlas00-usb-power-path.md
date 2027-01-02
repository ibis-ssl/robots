# Atlas 0番のA7ZでMainに依存しないUSB給電判別の可否を確認

- 後続試験　給電経路とカーネル調査を参照できる。D+・D−は後続試験で実測した。現行の[起動時の判定](2027-01-02-atlas00-usb-dpdm.md)はMainの帰還を使わない。
- 作業日　2027-01-02（開発PCの日付）
- セットアップ　robots `32b0216`、specs `8a43e00`、Atlas 0番、Radxa Cubie A7Z、Linux `6.6.98-8-aw2511`、機体給電、USB 2.0にTX20U Nano/A、内蔵Wi-Fi経由のSSH。USB給電時にも給電基板を外さないことを利用者に確認した。

[作業ログ一覧](../../work_log.md)・[給電と起動時の選択](../../atlas_wifi.md#給電の判定に使える条件)・[起動試験](2027-01-02-atlas00-usb-role.md)

## A7Zの給電経路

[Radxa公開資料](https://docs.radxa.com/en/cubie/a7z/download)の[V1.10](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_Cubie_A7Z_v1100__schematic.pdf#page=13)・[V1.11](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_cubie_a7z_schematic_v1.11.pdf#page=13)・[V2.00](https://dl.radxa.com/cubie/a7z/docs/hw/radxa_cubie_a7z_schematic_v2.00.pdf#page=13)で端子①の配線を比較した。0番の基板リビジョンはOSの機種表示から特定できなかった。以下はV2.00のページ番号と部品番号。

- 13ページのJ16はVBUSからフェライトビーズFB2を経由して `VCC5V0_SYS` に接続する。14ページのJ11の2・4番と4ページの電源管理ICのDCINも同じ電源。機体から給電してもJ16に5 Vが現れる。CC1・CC2はR47・R45で固定プルダウンされ、接続相手を読み取る経路がない。
- 6ページのGPADCにJ16の入力専用の検出線はない。12ページのET7304とVBUSスイッチはUSB 3.1のJ4に接続する。

## 0番の稼働情報との照合

- `10.usbc0/otg_role` は `usb_host`、TX20Uは `35bc:0108`、480 Mbit/sで列挙済み。`10.usbc0` 配下のType-C `port1` はHost・Source表示。すでにHostを選択した後の表示であり、給電の向きの独立した測定には使えない。
- `port0` はI²Cの `14-004e` に属し、電源クラスの唯一の項目 `tcpm-source-psy-14-004e` は `online=0`。レギュレーター `usb2-vbus` も同じET7304が使用し、端子①でTX20Uを認識中にdisabledだった。
- Device TreeでUSB ID用GPIOは未指定。GPADCの有効チャンネルは0～3。給電基板のTWI7は無効。I²C探索やUSBの役割変更は行わなかった。

## データ線による接続検出

同日、robots `36b8765` の時点で、0番の稼働カーネルと同版の起動イメージ、シンボル表、`sunxi_usbc` を読み取り、Hostへ移行する前に端子①の接続を推定できるか調べた。

- [USBの接続検出](https://www.analog.com/en/resources/technical-articles/2022/07/16/07/59/usb-onthego-otg-uses-and-support.html)はホスト側の両線のプルダウンと、周辺機器側の片線のプルアップを利用する。[High Speed対応機器も最初はFull Speedとして接続する](https://developerhelp.microchip.com/xwiki/bin/view/applications/usb/speeds-specs/high-speed/)。TX20Uで期待するのは接続直後、最初のUSBリセット前のD＋ High・D− Low。480 Mbit/s通信中にはこの判定を適用しない。
- `USBC_GetStatus_DpDm` は線の論理状態を読む。抵抗値や駆動元は分からない。`get_dp_dm_status_normal` はプルアップ関連の設定を書き、20 ms待ってから読む。Device側の `sunxi_udc_bsp_init` にも `USBC_EnableDpDmPullUp` の呼び出しがある。実際の端子への影響は未測定。UDCと役割管理のsysfsに線の状態を直接取得する項目は見当たらなかった。
- 次の検証では自機の送信と接続用プルアップが無効で、受信とプルダウンが有効なことを確認した上で、起動中の線状態を記録する。役割変更を行わず、未接続、変換アダプターのみ、TX20U付き、USB給電のPCと充電器を個別に比較する。[一部の充電器もデータ線に電圧を与える](https://www.ti.com/lit/ds/symlink/tps2514a.pdf#page=11)ため、Highの有無だけでHost化を許可しない。
- 今回は線状態の実測、カーネル関数の呼び出し、実機への書き込みは行っていない。

## 給電基板と判定方法

[設計元のCubieA7Z_Power_V1](https://github.com/ChikuwaRobo/KiCAD_Projects/tree/dbe1b2409abb71f74b3fabf11d8ea9e516a10bdc/Atlas/CubieA7Z_Power_V1)の回路図とPCBネットを確認した。0番の実装部品や配線の導通は未確認。

- U1のLMR33630CRNXRはPGが8番で未接続。`unconnected-(U1-PG-Pad8)` を確認した。[TIの電気特性とPGの説明](https://www.ti.com/lit/ds/symlink/lmr33630.pdf#page=8)には正常動作に必要な入力電圧の条件がある。VINが無給電のときにもA7Z側からプルアップしたPGを信頼できるとは限らない。
- U2のLP5816はJ1の1番から3.3 Vを受ける。基板を装着したままでは機体電源を切ってもUSBからA7Zを経て給電され得る。J3のVBUSはJ2へ渡すハーネス用で、A7ZのGPIOへは出ていない。

現行ではMainの帰還と電圧を利用する起動判定を維持した。独立検出を追加する場合は、降圧前の機体入力が6Sの動作電圧域にあることを確認できる信号を用意し、USB単独、機体単独、検出線断線で検証する。今回はUSB給電での起動、電圧・電流測定、配線変更、再起動は行っていない。

## 記録の整理

[TX20Uの列挙](2027-01-02-atlas00-tx20u.md)、[無線比較](2027-01-02-atlas00-wifi-compare.md)、[起動試験](2027-01-02-atlas00-usb-role.md)の条件と結果は引き続き有効なので保管への移動はない。AtlasのA7Z固有の調査で、Orion、共通仕様、FW、配備内容の変更はない。
