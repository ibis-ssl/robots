# Atlasの無線とUSB給電の切り替え案

[機体SBCの概要](sbc_operations.md)・[内蔵と外付けの比較結果](work_log/active/2027-01-02-atlas00-wifi-compare.md)

**検討段階。** 現行のAtlas 0番は内蔵Wi-Fiで起動する。TX20Uのドライバーは一時試験のみ。以下の自動選択は未導入。

## 給電経路とデータ接続

| 使い方 | USB 2.0端子① | USB 3.1端子② | Wi-Fi候補 |
| --- | --- | --- | --- |
| 開発用USB給電 | Device／Sinkで給電 | 空き | 内蔵 |
| 開発用USB給電と外付け無線 | Device／Sinkで給電 | TX20U | 内蔵、認識したTX20U |
| 機体から給電 | 役割不明時はDeviceを維持 | TX20Uまたは空き | 内蔵、認識したTX20U |
| 機体から給電し、②をカメラに使う | ①のHost動作と給電方向の検証が必要 | カメラ | 現状は内蔵。①の外付けは手動試験のみ |

[Radxaの端子説明](https://docs.radxa.com/en/cubie/a7z/hardware-use/type-c)にあるHost固定のオーバーレイは、①を開発時の電源入力に兼用する構成には採用しない。[機体側の給電とVBUS配線](../atlas/hardware/a7z/Pinout.md#保護と給電)を確認する。ドングルが見えないことを根拠に給電方向を反転させない。

[Allwinner A733のUSB仕様](https://docs.allwinnertech.com/docs/soc/a733-aiot-linux/software-development/linux-driver-development/allwinner-developer-guide-linux-usb2-zh/)にはPMU検出によるOTGの設定がある。0番の設定は `usb_port_type=0`、`usb_detect_type=2`、`usb_detect_mode=2`。実行時のOTG切り替え試験で再起動が起きたため、起動時OTGは未評価。次の確認はシリアルコンソールと復旧方法を用意し、電源入力時、機体給電で空き、機体給電で周辺機器接続の各起動を分ける。CC・VBUS、カーネルログ、抜き差し時の役割と再起動の有無を確認する。通常の状態確認には `otg_role` だけを読む。

## 認識済みの無線を選ぶ手順案

1. 外付けはポート番号や `wlan1` の名前に依存せず、USB ID `35bc:0108` と対応する無線インターフェイスで識別する。ストレージ状態、ドライバーなし、認証失敗では内蔵を使う。
2. 起動時に優先する無線を選ぶ。0番の測定場所では内蔵優先を推奨する。外付け優先の構成も選択可能にし、接続・疎通確認が制限時間内に成功しなければ内蔵へ戻す。電波強度だけで運転中に行き来させない。
3. 機体用固定IPは選択したNICのみに持たせる。切り替え時は停止を確認して中継を止め、旧経路を解放し、新経路のIP・近隣キャッシュ・診断と帰還のマルチキャスト経路を確認して中継を再開する。走行中の切断は停止扱いにし、古い指令を引き継がない。FW更新中には経路を切り替えない。
4. [プロファイル](../cm4/deploy/profiles/atlas-cubie-a7z.json)、[起動待ち](../cm4/deploy/systemd/atlas-spi.service)、[機体とIPの照合](../cm4/deploy/device.py)で同じ選択結果を使う。[中継の起動](../atlas/sbc/atlas_spi.py)には診断用 `--multicast-if` を明示し、[帰還側の機体IP](../shared/bridge/forward_robot_feedback.cpp)と一致させる。既定経路の優先度だけを変更してもこの条件は満たせない。
