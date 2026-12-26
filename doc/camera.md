# カメラ制御・デバッグ

このドキュメントは、CM4 側カメラサーバー、ホスト側カメラクライアント、デバッグ GUI の責務と通信仕様をまとめます。

## 対象ファイル

- `cm4/camera/cam_server_v3.py`
  - CM4 上で動作するカメラサーバーです。
- `cm4/camera/default_hsv_config.json`
  - 初回起動時に使うデフォルト HSV 設定です。
- `cm4/camera/cam_server_v3.spec`
  - `cam_server_v3.py` を PyInstaller で単体実行ファイルへ変換する設定です。
- `host/lib/cm4_camera_client.py`
  - ホスト側から CM4 カメラサーバーを操作する共通 CLI / ライブラリです。
- `host/apps/cam_viewer.py`
  - `host/lib/cm4_camera_client.py` を利用する Qt ベースのカメラデバッグ GUI です。

## CM4 側カメラサーバー

`cm4/camera/cam_server_v3.py` は、カメラ画像を取得し、HSV マスクによるボール検出、HTTP API、multicast 座標配信を行います。

### Orion 7番機の撮影条件

USBカメラ（0806:0806）をV4L2で開き、640×480のMJPEGを120 fpsで要求します。実際のfpsは露出と照明条件で変わります。7番機では `~/.orion_deploy/env` に以下を設定し、制御APIの起動時に読み込みます。手動設定には `v4l-utils` が必要です。

```ini
ORION_CAMERA_EXPOSURE=78
ORION_CAMERA_GAIN=35
ORION_CAMERA_POWER_LINE=2
```

露出の単位は100 µsで、78は7.8 msです。補正は0が無効、1が50 Hz、2が60 Hzです。露出の環境変数を省略するとカメラの設定を変更しません。自動露出へ戻す場合は3行を削除し、カメラ停止中に `v4l2-ctl -d /dev/video0 -c auto_exposure=3,power_line_frequency=1,gain=0` を実行します。設定変更後は制御停止中に `sudo systemctl restart control_server` を実行してください。

7番機ではHSVの下限を `[175,150,80]`、上限を `[12,255,255]` に設定します。Hの下限が上限より大きい場合、下限から179と0から上限までの両方を検出します。照明が変わったら画像とマスクを見て調整してください。

### 通常制御中の撮影モード切り替え

通常起動では高速から始まります。PCで `uv run cam-viewer --machine-no 7` を実行し、「高速」「高精細」で切り替えます。走行系の再起動は不要です。7番機では切り替え中にカメラの観測が約0.6秒途切れます。制御側は100 msを超えて届かない観測を無効にします。ボールの連続観測が必要な動作中は切り替えを避けてください。

### 制御を停止してカメラだけでデバッグする

7番機では、制御APIの `/status` が `running: false` で、ほかにカメラを使用するプロセスがないことを確認します。SSHで次を実行します。

```bash
cd ~/robots
ORION_CAMERA_EXPOSURE=78 ORION_CAMERA_GAIN=35 ORION_CAMERA_POWER_LINE=2 \
  cm4/camera/dist/cam_server_v3 -n 107 --camera-debug \
  --hsv-config "$HOME/robots/cm4/runtime/cam_server_v3_hsv.json"
```

SSHを切っても配信を続けたい場合は、上のコマンドの代わりに、7番機で次を実行します。露出などは配備時の環境ファイルから読み込まれます。

```bash
sudo systemd-run --unit=orion-camera-debug --uid=ibis \
  --property=EnvironmentFile=/home/ibis/.orion_deploy/env \
  --working-directory=/home/ibis/robots \
  /home/ibis/robots/cm4/camera/dist/cam_server_v3 -n 107 --camera-debug \
  --hsv-config /home/ibis/robots/cm4/runtime/cam_server_v3_hsv.json
```

PCで `uv run cam-viewer --machine-no 7` を実行します。上部の「高速」「高精細」を押すとカメラを開いたまま解像度が変更されます。PCへの配信と表示には観測の再開からさらに時間がかかります。切り替え中は画像と座標の更新が止まります。変更はこのプロセスの終了まで有効です。`--camera-debug` で起動するたびに高精細から始まり、高速に切り替えても制御用UDPと座標multicastは送信されません。機体側のカメラサーバーを起動し直すと、配信の再接続時に切り替えの可否が再取得されます。ビューワーで編集中のHSVの値は保持されます。

ビューアーから機体のカメラサーバーは起動されません。初回のHSV設定取得に失敗した場合、2秒待ってから再試行されます。

通常の制御を開始する前に、SSHで直接起動した場合はCtrl+Cで、systemdで起動した場合は `sudo systemctl stop orion-camera-debug` で配信を止めてください。

| モード | MJPEG撮影・検出 | 要求fps | 用途 |
|---|---|---:|---|
| 高速 | 640×480 | 120 | 通常起動、近距離 |
| 高精細 | 1280×720 | 60 | 遠距離、細部の確認 |

7番機の左右の撮影範囲は両モードでほぼ同じです。高精細では上下の撮影範囲が狭くなります。どちらも最大の輪郭1つを選びます。`--fhd-debug` も `--camera-debug` の別名として使えます。

### 認識の並列処理

撮影スレッドから最新のMJPEGを2つのワーカーに渡します。各ワーカーがTurboJPEGで原寸に展開し、色判定、ノイズ除去、輪郭選択まで処理します。検出結果の送信時に、直前の結果よりも前に撮影された画像とモード変更前の結果を除外します。

64ビットArm用のPyInstallerビルドでは `uvc_capture.c` と `red_mask.c` がコンパイルされます。V4L2の撮影形式を設定した後、フレーム周期が要求値と異なる場合だけ周期を再設定します。露出を指定した機体では、撮影再開後にフリッカー補正、手動露出、露出時間、ゲインを同じデバイスに設定し、先頭4枚を破棄します。直接取得を利用できないときはOpenCVで撮影し、露出の指定には `v4l2-ctl` を使います。

`libturbojpeg0` をインストールしてからビルドしてください。起動ログの `V4L2=True TurboJPEG=True NEON=True workers=2` で読み込みを確認できます。TurboJPEGを読み込めない場合はOpenCVで展開します。NEONの共有ライブラリがない場合や色相範囲が赤・橙以外を含む場合もOpenCVで判定します。

### HTTP API

- API ポート: `8001`
- `GET /stream/pairs/v2` と `GET /stream/pairs`
  - `/v2` では原画像のx、yを32倍し、最も近い整数に丸めます。PCでは32で割ります。`/stream/pairs` では原画像の整数座標を返します。ビューワーは `/v2` が404の場合に整数版に接続します。
  - 1接続で同じフレームのJPEG画像、1ビットPNGマスク、検出座標を配信します。検出のたびに送信側へ通知し、送信や画面の更新が追いつかないときは最新の組を優先します。同じ組のJPEGと1ビットPNGを並列に圧縮します。検出側は圧縮や配信を待ちません。必要な帯域は画像内容や接続数で変わるため、不要なビューアーは閉じてください。
  - 各組は16バイトのヘッダー（ネットワークバイト順 `!IIHHI` でJPEG長、PNG長、x、y、面積）、JPEG、PNGの順です。長さの単位はバイトです。
- `GET /frame/raw`
  - raw 画像を JPEG で返します。
- `GET /frame/mask`
  - HSV マスク画像を JPEG で返します。
- `GET /params`
  - HSV設定、モード切り替えの可否（`mode_switch`）、最後に検出処理を終えた画像の `mode`（`fast` または `wide`、初回画像の前は `null`）を返します。
- `POST /mode`
  - `{"mode":"fast"}` または `{"mode":"wide"}` を指定します。別の切り替え中は409が返ります。6秒以内に対象解像度の検出処理が終わらなければ元のモードに戻り、504が返ります。
- `POST /params`
  - `hsv_min` と `hsv_max` を更新します。
  - 更新後、CM4 側の設定ファイルへ保存します。

### HSV 設定

- 初回起動時のデフォルト値は `cm4/camera/default_hsv_config.json` に置きます。
- `cm4/lancher.py` 経由で起動した場合、保存先は `cm4/runtime/cam_server_v3_hsv.json` です。
- 保存時は一時ファイル `cm4/runtime/cam_server_v3_hsv.json.tmp` に書いてから、`cm4/runtime/cam_server_v3_hsv.json` へ置き換えます。
- `cm4/lancher.py` は保存先を環境変数 `ORION_CM4_HSV_CONFIG` で渡します。
- `runtime/*.json` と `runtime/*.tmp` は Git 管理対象外です。

### 座標計算

1. `hsv_min` と `hsv_max` の範囲を読み取ります。
2. 赤・橙ではNEONでRが最大の候補を抽出してHSVを判定します。OpenCV経路では画像全体をHSVに変換してから2値化します。
3. `cv2.morphologyEx(..., MORPH_OPEN, 5x5)` で小さいノイズを落とします。
4. `cv2.findContours()` で外部輪郭を抽出します。
5. 最大面積の輪郭を選びます。
6. `cv2.minEnclosingCircle()` の中心を `x, y` とします。
7. `cv2.minEnclosingCircle()` の半径を `radius` とします。
8. `cv2.contourArea()` を `area` とします。
9. 輪郭が無い場合は `x=0, y=0, area=0, radius=0` とします。

### 画像中心を原点にした座標

7番機のUSBカメラでは高精細画像が高速画像の中央640×360に対応します。両モードの共通座標は高速画像を320×240に縮小したときの画素単位です。中心を (0, 0)、右を正のx、下を正のyとし、中心と半径は送信形式に変換するまで小数を保持します。

| 値 | 高速 (0 / fast) | 高精細 (1 / wide) |
|---|---|---|
| dx | `(x - 320) / 2` | `(x - 640) / 4` |
| dy | `(y - 240) / 2` | `(y - 360) / 4` |
| 半径 | `radius / 2` | `radius / 4` |

高精細では上下各30画素分が共通座標の画角から外れます。画像中心はレンズの光軸と一致するとは限りません。角度や実距離には個体ごとの校正が必要です。球が画面端で欠けると、見えている輪郭から求めた中心と半径はモード間でずれます。未検出では変位を両方0にするため、中心の検出とは面積または半径で区別してください。

### 座標の利用先

| 利用先 | 座標と用途 |
|---|---|
| PCビューワー | 画像と組で届いた検出座標から共通座標を計算して表示します。十字線には原画像の座標を使います。 |
| CM4の指令ブリッジ | ローカルUDPから共通座標と半径を復元し、診断ログの `center` に共通座標を表示します。未検出・期限切れは `(0, 0)` です。`detected=1` で中心の検出と区別できます。走行指令には反映しません。 |
| Orion Main | 手動操作の横速度補正には中心が160のx座標が必要です。現行ブリッジではUARTの64～70バイト目（0始まり）をゼロにするため、機体カメラによる補正は作動しません。 |

### multicast 座標配信

- `-n` に渡した値を `N` とすると、配信先は `224.5.10.N:5000+N` です。
- `cm4/lancher.py` 経由では CM4 の IP 末尾を渡します。
  - 例: 機体番号 10、IP `192.168.20.110` の場合は `-n 110`
  - 配信先は `224.5.10.110:5110`
- 座標と面積は撮影画像の画素単位です。送信ペイロードは文字列です。
  - 形式は `x,y,area,fps,mode,dx,dy` です。先頭3項目は原画像に対応し、末尾2項目は符号付きの共通座標です。x、y、dx、dyは小数点以下3桁で送ります。モードは高速が0、高精細が1です。切り替え後にfpsを計算できるまでfpsは0です。
- multicast 送信は既定で `wlan0` の IP アドレスを `IP_MULTICAST_IF` に設定して行います。
- `--mcast-if` で送信インターフェイス名を指定できます。
- `--mcast-if-ip` で送信元 IPv4 アドレスを直接指定できます。

### CM4向けローカルカメラ UDP

`cam_server_v3.py` はCM4内で使う検出結果をローカルUDPにも送ります。`shared/bridge/forward_ai_cmd_v2.cpp`が受信します。

- 中心からの変位と共通座標の半径を128倍し、最も近い整数に丸めます。ちょうど中間の値は偶数側に丸めます。受信時は128で割ります。1刻みは高速の原画像で1/64画素、高精細で1/32画素です。
- 既定の送信先: `127.0.0.1:8890`
- 送信ペイロード: 8 バイト
  - `0..1`: dx × 128、big-endian int16
  - `2..3`: dy × 128、big-endian int16
  - `4..5`: 共通座標の半径 × 128、big-endian uint16
  - `6`: fps、uint8
  - `7`: uint8。bit 7が固定小数点形式、bit 0がモードです。高速は `0x80`、高精細は `0x81` です。bit 1～6はゼロです。
- 更新時はブリッジを先に更新してください。ブリッジは7バイトの整数形式を高速、8バイトで末尾が0または1の場合をモード付き整数形式として受け付けます。どちらも左上原点から中心 (160, 120) を引きます。
- `--local-cam-host` と `--local-cam-port` で送信先を変更できます。
- `--disable-local-cam-udp` でこのローカル UDP 送信を無効化できます。

カメラが動作していてボールを検出できない場合は `radius=0, x=0, y=0` とします。カメラが未起動でローカルUDPを一度も受信していない場合は、CM4は有効なボール観測なしとして扱います。カメラ停止や通信断で更新が途絶えた場合は、最終受信から100 msを超えた時点で観測値を無効にします。ローカルカメラの値はOrionMain向けUARTパケットに含めません。

ボール基準制御への利用は[共通の設計案](../specs/proposals/control_modes.md)を参照してください。

## ホスト側カメラクライアント

`host/lib/cm4_camera_client.py` は、GUI と CLI から共通利用するカメラ通信処理です。

### 接続先規則

機体番号を `N` とすると:

- HTTP 接続先 IP: `192.168.20.(100 + N)`
- API ポート: `8001`
- multicast グループ: `224.5.10.(100 + N)`
- multicast ポート: `5100 + N`

例: 機体番号 10 の場合:

- HTTP: `http://192.168.20.110:8001`
- multicast: `224.5.10.110:5110`

### CLI 例

- 接続先確認
  - `uv run cm4-camera config --machine-no 10`
- HSV パラメータ取得
  - `uv run cm4-camera get-params --machine-no 10`
- 画像取得
  - `uv run cm4-camera frame --machine-no 10 --image-name raw --output raw.jpg`
- HSV 更新
  - `uv run cm4-camera params --machine-no 10 --hsv-min 0 100 100 --hsv-max 15 255 255`
- 座標受信
  - `uv run cm4-camera coords --machine-no 10 --timeout 1.0`
- ROI 推定
  - `uv run cm4-camera roi-calibrate --machine-no 10 --left 90 --top 180 --width 40 --height 40`

## カメラデバッグ GUI

`host/apps/cam_viewer.py` は、CM4 側カメラサーバーの出力を見るためのデバッグ GUI です。

### 役割

- 原画像とマスクをそれぞれ480×360の固定枠の中央に表示します。高速は480×360、高精細は480×270で、上下各45画素は撮影範囲外です。どちらも共通座標1単位が表示上の1.5画素に対応します。ROIは原画像の表示部分から選択します。
- 「共通座標（中心原点）」は起動時にオンです。オフにすると原画像の左上からの座標に切り替わります。表示の切り替えは機体の制御や配信に影響しません。面積は原画像の画素単位です。
- 受信した座標に基づいて十字線を描画します。
- HSV パラメータを表示・更新します。
- raw 画像上の ROI ドラッグから HSV を推定し、CM4 側へ送信します。
- 使用しているホスト側 IP とインターフェイス名を接続先表示に出します。

### 注意

- 配信画像と座標を組で受信している間は、表示画像と同じフレームの数値を表示します。fpsには同じモードのmulticast値を使います。単画像で受信するときはmulticastの座標を表示します。
- 十字線は画像と一緒に届いた座標を使います。配信APIに接続できないときは単画像の取得に切り替え、十字線にはmulticast座標を使います。
- mask 画像は表示だけに使います。

### 起動例

```powershell
uv run cam-viewer --machine-no 10
```

表示例:

```text
機体10: http://192.168.20.110:8001 / 224.5.10.110:5110 / host 192.168.20.200 (AnkerUSBC-Eth)
```

## ビルド

`cm4/setup.sh` は `cm4/camera/cam_server_v3.py` を PyInstaller で `cm4/camera/dist/cam_server_v3` へビルドします。

`cm4/camera/dist/cam_server_v3` を使う場合は、`cam_server_v3.py` の変更後に CM4 上で再ビルドが必要です。
