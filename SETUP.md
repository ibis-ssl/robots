# SBCのセットアップ

同一LANの機体には[共通仕様の機体番号](specs/common/system_overview.md#機体番号とネットワーク)を重複なく割り当てます。SBC交換で番号を引き継ぐ場合は旧機を先に切り離します。

| 構成名 | SBC | NIC・Main接続の既定値 | 起動方式 |
|---|---|---|---|
| `orion-cm4` | Raspberry Pi Compute Module 4 | `wlan0`・`/dev/serial0` | 制御APIから両ブリッジとカメラを起動 |
| `atlas-cubie-a7z` | Radxa Cubie A7Z | TX20U優先、内蔵は `wlan0`・`/dev/spidev2.0` | `atlas-spi.service` から指令と帰還を起動 |

## 初期導入

Linuxの一般ユーザーで、固定IPv4、Python 3、iproute2、sudoとSSHを準備します。OrionはUARTとそのアクセス権を設定します。Atlasは[給電基板とMainの配線、SPI2の有効化](doc/bridge.md#cubie-a7zのspi2疎通試験)を済ませ、spidevグループで `/dev/spidev2.0` を読み書きできることを確認します。両機種ともリポジトリを `~/robots` に配置してください。

機体を停止してから、**その機体に該当する行だけ**を実行します。以下はOrion 1番機とAtlas 0番機の例です。初期導入にはAPT接続が必要です。

```bash
cd ~/robots
bash cm4/setup.sh orion-cm4 1
# または
bash cm4/setup.sh atlas-cubie-a7z 0
```

初回に `/etc/ibis-robot/device.json` を登録し、機体番号、SBCのモデル、通信デバイス、NICのIPv4を照合します。通常更新ではこのファイルを変更しません。既存の設定は引数で上書きできません。配線差がある場合は管理者が以下の形式でファイルを事前に配置し、`check` を実行してください。`interface` は省略できます。`serial` はOrionのみ指定できます。

```json
{"profile":"atlas-cubie-a7z","machine_no":0,"interface":"wlan0"}
```

```bash
python3 cm4/deploy/device.py check
```

既設機で依存とカメラを導入済みの場合は、新しいソースを配置し、初回だけ `sudo python3 cm4/deploy/device.py register orion-cm4 1` のように登録してから `bash cm4/update.sh` を実行できます。構成を変更するときは旧サービスを停止・無効化し、実機設定を照合してから該当する構成のセットアップを行います。

### Orion CM4の省電力設定

`bash cm4/setup.sh orion-cm4 1` のように初期導入すると、最後に[省電力設定](cm4/deploy/orion_power.py)が適用されます。機体番号は実機に合わせてください。起動設定を変更したときは、機体を停止したまま `sudo reboot` で再起動します。自動では再起動されません。

- 対象は `wlan0` で機体通信するCM4です。再起動後は有線LANを使えないので、先にWi-Fi経由でSSH接続を確認してください。
- アナログ音声、HDMI音声、内蔵Ethernet、PCIeを無効にします。USBホスト、UART、Bluetooth、Wi-Fi、CPU・GPUのクロックと電圧の設定は変更しません。
- 有線LAN、PCIe機器、音声出力を使う場合は、初期導入時に `SKIP_ORION_POWER=1 bash cm4/setup.sh orion-cm4 1` を実行します。既に適用した設定はこの指定では解除されません。
- USBカメラはOSの自動休止を使います。7番機と同型のカメラでは、撮影を終了してデバイスを閉じると約2秒で休止します。他のUSB機器の休止設定は変更しません。

#### 既設機に省電力設定だけを適用する

通常の `cm4/update.sh` とフリート更新では起動設定を変更しません。登録済みのOrionで、最新のソースを配置し、走行を停止してから次を実行します。実行ファイルの再ビルドは不要です。`dtc` が未導入の場合だけAPT接続が必要です。

```bash
cd ~/robots
command -v dtc || sudo apt install -y device-tree-compiler
sudo python3 cm4/deploy/orion_power.py
```

対象機種、機体番号とIP、UARTが照合されます。登録したNICが `wlan0` 以外の場合やPCIe機器が検出された場合は、起動設定を変更せずに終了します。初回の `/boot/firmware/config.txt` は同じディレクトリの `config.txt.pre-orion-power` に保存されます。[Ethernet用の定義](cm4/deploy/orion-no-ethernet.dts)は `overlays/orion-no-ethernet.dtbo` にコンパイルされます。

設定を変更したら `sudo reboot` を実行し、Wi-Fi経由で再接続します。次のコマンドでEthernetとPCIeが両方とも `disabled`、サウンドカードが0枚、制御APIが `active` であることを確認します。

```bash
for f in /proc/device-tree/scb/{ethernet,pcie}@*/status; do
  printf '%s ' "$f"; tr -d '\0' < "$f"; echo
done
cat /proc/asound/cards
systemctl is-active control_server.service
```

元に戻すときは `cd /boot/firmware` で移動し、`diff -u config.txt.pre-orion-power config.txt` で差分を確認します。初回適用後に加えた別の変更がなければ、`sudo cp config.txt.pre-orion-power config.txt` を実行して再起動します。別の変更があれば、音声、PCIe、Ethernetの設定だけを戻してください。

### Orion（CM4）のWi-Fi

`orion-wifi-no-bgscan.service` が、接続中の定期スキャンだけを止めます。NetworkManagerは接続先を登録するとき、300秒ごと（電波が-65 dBm未満なら30秒ごと）のスキャンを付けます。スキャンの約3秒間は指令が約130 msずつ途切れ、機体が細かく止まるためです。接続が切れたときのスキャンと再接続はこれまでどおりで、ルーターを固定しません。

配備だけでは、つながっている接続には効きません。初回の配備後は、機体停止中に再起動してください。`journalctl -b -u orion-wifi-no-bgscan` に「定期スキャンを止めました」と出れば有効です。

接続中はより電波の強いアクセスポイントへ自動で移らなくなります。同じSSIDのアクセスポイントを複数置く場合は注意してください。

### Atlas 0番機のWi-Fi

0番機ではホスト名を `atlas-00`、配備ユーザーを `ibis` にします。デバイスツリーの機種名は `Radxa Cubie A7Z` です。`wlan0` の `SSL_ibis` には固定IPv4 `192.168.20.100/24` とゲートウェイ `192.168.20.1` を設定し、Wi-Fi省電力を無効にします。TX20Uがある場合は[起動時にUSBを優先](doc/atlas_wifi.md#起動時のwi-fi選択)し、使えなければ内蔵に戻ります。選択モードはありません。個体設定の `interface` は内蔵のNIC名です。起動結果は `ip -4 -brief address` で確認してください。

### Atlas A7ZでTX20U Nano/Aを使う場合

[初期導入](#初期導入)の後、外付け無線を使うA7Zにだけ[追加セットアップ](atlas/sbc/setup_tx20u.sh)を実行します。0番の検証環境はDebian 13、aarch64、Linux `6.6.98-8-aw2511` です。通常の `cm4/setup.sh` はTX20U用の外部カーネルモジュールを導入しません。走行、キック、充電、GUIとFW更新を停止し、内蔵Wi-FiでSSH接続できる状態で作業します。

1. 先に[給電とUSBポートの条件](doc/atlas_wifi.md#給電経路とデータ接続)を確認します。機体給電で端子①を使う新規機体は[起動時の役割選択](doc/atlas_wifi.md#導入と確認)も設定します。端子②だけで使う場合はこのサービスを導入する必要はありません。**機体とUSBから同時に給電しないでください。**
2. 内蔵用の接続プロファイルが `wlan0` に限定されていることを確認します。0番では導入前に `nmcli -g connection.interface-name connection show SSL_ibis` が `wlan0` を返します。自動接続を有効にし、MACアドレスで固定しないでください。外付け側に同じ固定IPを設定しないでください。
3. A7Zで必要なパッケージを準備し、一般ユーザーで次を実行します。ドライバーの取得にはGitHubへの接続が必要です。

```bash
cd ~/robots
sudo apt update
sudo apt install -y git build-essential dkms "linux-headers-$(uname -r)" usb-modeswitch usb-modeswitch-data usbutils iw iputils-arping
bash atlas/sbc/setup_tx20u.sh
```

[ドライバーの固定版](https://github.com/morrownr/rtl8852bu-20250826/tree/b6a299b4fe95cb6a37eec27a6c3b21cbaa6abfa8)を照合し、`rtl8852bu/1.19.21-86` をDKMSに登録します。別機種・未検証カーネルや競合を検出した場合は中止します。0番での初回ビルドは約18分でした。登録済みの同じ版は再ビルドせず確認します。

A7ZからGitHubに接続できない場合は、パッケージを準備した上で、PCから固定版を転送できます。以下は0番の例です。Windowsでも改行を変換せず、Gitの `-o` で保存します。

```bash
git clone --no-checkout https://github.com/morrownr/rtl8852bu-20250826.git tx20u-src
git -C tx20u-src -c core.autocrlf=false archive --format=tar.gz --prefix=rtl8852bu-1.19.21-86/ -o ../tx20u.tar.gz b6a299b4fe95cb6a37eec27a6c3b21cbaa6abfa8
scp tx20u.tar.gz atlas-00:~/
```

A7Zでは通常の追加セットアップの代わりに `bash ~/robots/atlas/sbc/setup_tx20u.sh ~/tx20u.tar.gz` を実行します。圧縮を解いたtarのSHA256をオンライン取得時と同様に照合します。

初期導入済みの機体では、新しいコードを配置して機体停止中に `bash cm4/update.sh` で中継とWi-Fi選択サービスも更新します。今回の版で初期導入した機体では不要です。起動時に[TX20Uの受信集約](doc/atlas_wifi.md#tx20uの受信集約)も調整します。既存の同じドライバーを入れ直す必要はありません。

TX20Uを接続したまま、機体が停止している状態で `sudo systemctl reboot` を実行し、SSHで再接続して[自動ロードと通信経路](doc/atlas_wifi.md#tx20uの自動ロードと確認)を確認します。スクリプトによる自動再起動、無線接続先の変更はありません。

## 起動と確認

- Orionでは `control_server.service` がHTTP APIを提供します。通常はAPI待機に戻り、ホストから起動します。初期導入時に限り `SKIP_APT_UPGRADE=1`、`SKIP_KERNEL_HEADERS=1`、既存のカメラ実行ファイルがある場合の `SKIP_CAMERA_BUILD=1` を指定できます。
- Atlasでは `atlas-spi.service` から指令と帰還を起動します。起動時はWi-Fi選択の後、1回の起動につき最大12秒、内蔵またはTX20Uの片方だけに機体IPv4が付くのを待ち、個体設定と照合します。機体番号、機種、IP、SPIデバイスが一致しない場合は起動されません。
- [ひな型](cm4/deploy/systemd/)に設置先とユーザーを反映します。機種別の動作は[ブリッジ](doc/bridge.md)、一括更新は[フリート管理](doc/fleet.md)を参照してください。

```bash
# Orion
systemctl status control_server.service
# Atlas A7Z
systemctl status atlas-spi.service
journalctl -u atlas-spi.service -b
```

## HSV 設定（Orion）

カメラサーバーの HSV 設定は、`cm4/lancher.py` 経由で起動した場合に `cm4/runtime/cam_server_v3_hsv.json` に保存されます。

初回起動時は `cm4/camera/default_hsv_config.json` から作成されます。


## 手動ビルド

ビルド定義は `cm4/build.sh` に一本化されています（`cm4/setup.sh` と `cm4/update.sh` は
これを呼ぶだけです）。sudo も apt も使わないので、ホスト PC (x86_64) でもそのまま実行できます。

```bash
./cm4/build.sh                          # ビルド + テスト一式
./cm4/build.sh --no-tests               # ビルドのみ（全 5 本）
./cm4/build.sh --no-tests --targets=bridge # 実機の2本だけ
./cm4/build.sh --no-tests --targets=sim # cm4_sim.out に必要なものだけ（Docker 用）
```

`cm4/update.sh`（`cm4-fleet deploy` 経由）は `--no-tests` で呼びます。デプロイ中の
実機で UDP を bind するテストプロセスを立てないためです。Orionの初期導入ではテストも実行します。A7Zでは実機用ブリッジだけをビルドします。

テスト一式は実機 UART も STM32 も使わないので、ホスト PC でそのまま走ります。

出力は `cm4/bin/` です。

| バイナリ | 用途 |
|---|---|
| `ai_cmd_v2.out` | AI 制御 UDP を受けて UART で STM32 へ送るブリッジ |
| `robot_feedback.out` | STM32 からの 128B feedback を、購読した相手へ unicast で再配信 |
| `robot_packet_layout_test.out` | `robot_packet.h` のオフセットと量子化結果を固定値と照合 |
| `test_position_controller.out` | 位置制御則の単体テスト |
| `cm4_sim.out` | シミュレータ用の CM4 相当プロセス（**ホスト PC 専用**。実機では使わない） |

### ai_cmd_v2.out

- AI指令は自機IPのUDP `12345`へ65バイト（CHECK_COUNTER 1バイト + 指令64バイト）で送る。
- `--debug` バイナリ表示になる。マイコン側には送信されない。
- Orionでは `-s` でボーレートを変更できます。既定値は1 Mbpsです。
- Orionでは `--serial-port` でUARTを指定できます。Atlasは `atlas-spi.service` から起動し、SPI2を使います。
- `--ai-cmd-port` / `--local-cam-port` で待ち受けポートを変更できる
  （既定 `12345` / `8890`。ホスト PC でのテスト用）。
- `--robot-id` でロボット ID を明示指定できる。既定は `wlan0` の IPv4 最終オクテット
  `- 100` で、**決定できない場合は 0 号機として動かず終了します**。
- `--machine atlas` では位置制御を行わず、mode 4 は停止指令に変換します。
- Orionでは `--passthrough` で mode 4 を位置制御せず素通しする。G474 は mode 4 を処理しないため、mode 4 の診断では `--debug` と併用し、実機 UART へ送らない。
- `--tx-rate-hz` で位置制御パスの UART 送信レートを変更できる（既定 `100`）。
  500 Hz は G474 メインループ相当ですが UART 占有率 36% になるので、ST-Link で
  `ORE`/`FE`/`NE`/`PE` を確認してから使ってください。
- `--kp` / `--decel` / `--tolerance` / `--command-timeout-ms` / `--feedback-timeout-ms`
  で位置制御の定数を変更できる。
- `-h` で全オプションを表示します。
- **不明なオプションや値の書き忘れがあると起動せずに終了します**。位置制御の
  ゲインとタイムアウトがこの経路に載っているので、打ち間違いを既定値で
  黙って走らせません。

```bash
./cm4/bin/ai_cmd_v2.out --debug
```

位置制御の実装は[位置制御](doc/position_control.md)、通信契約は[specsの制御パケット](specs/common/control_packet.md)を参照してください。

### robot_feedback.out

- `-n` でIP指定(例:101)
- 構成で指定したUARTの**唯一の読み手**です。UART から読んだ 128B を、UDP `12360` へ購読パケットを送った相手
  （送信元 ip:port）へ unicast で再配信します（[購読仕様](specs/common/feedback_subscription.md)）。
  同時に、`127.0.0.1:(50100 + ロボットID)` へ loopback unicast でも常時投げます。
  `ai_cmd_v2.out` はこれを受けて位置制御ループを閉じます。

```bash
./cm4/bin/robot_feedback.out -n 101
```

### cm4_sim.out（ホスト PC 専用）

シミュレータ環境で CM4 の役を演じるプロセスです。実機では使いません。
`ai_cmd_v2.out` と**同一の位置制御ソース**をリンクしています。
使い方は[sim運用](doc/simulation.md)を参照してください。

```bash
./cm4/bin/cm4_sim.out --help
```

Docker イメージ `ghcr.io/ibis-ssl/orion-cm4-sim` も用意しています（crane の
`docker/scenario/docker-compose.yaml` が `cm4-loop` プロファイルで参照します）。

```bash
# ローカルでビルドする場合
docker build -t orion-cm4-sim -f cm4/Dockerfile cm4
docker run --rm --network host --entrypoint tini orion-cm4-sim -- cm4_sim --help
```

`--network host` が必要です。`cm4_sim` は 127.0.0.1 上で simulator-cli と
やり取りするため、独立したネットワーク名前空間では何も届きません。
イメージ内のバイナリ名は `cm4_sim`（`.out` なし）です。
