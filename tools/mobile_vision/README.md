# Mobile Vision

Android端末1台を真上に固定し、黄色チームのマーカーを認識して、PCに位置と向きを表示します。家庭で機体の走行を観察するための独立した開発ツールです。機体への指令は送りません。robots本体のセットアップ、ROS、Duck、specsの取得は不要です。

## 初回の準備

PC は Windows、撮影は Google Pixel 8 Pro（Android 17）または Huawei P20 Pro（HW-01K、Android 9）の背面カメラを想定しています。Pixel 8 Pro ではまず USB の 120 モードを使ってください。高速モードは端末固有の解像度・向き・画角を前提とします。他機種の互換性は未確認です。

1. PC に uv、Tk が使える Python 3.13、JDK（javac と keytool）、Android SDK Platform 28、Build Tools 36.0.0、Platform Tools を用意します。adb を PATH に追加します。SDK の既定位置は ANDROID_HOME または %LOCALAPPDATA%\Android\Sdk です。
2. 端末で USB デバッグを有効にし、PC を承認します。adb devices に対象端末だけが表示される状態で、ロックを解除します。
3. PowerShell でこのフォルダ（tools/mobile_vision）に移動し、以下を実行します。ルートの uv 環境とは別に依存関係を管理します。

~~~powershell
uv sync --locked
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Install
~~~

標準版は Home SSL のみを含み、WSL や NDK は不要です。-Install を外すと build/android/HomeSSL.apk の作成と署名検証だけを行います。署名はユーザーの Android デバッグ鍵を使用し、未作成の場合は生成します。同じパッケージ local.ssl.home のアプリが別の鍵で署名されている場合は上書きできません。

## 接続と起動

| 起動ファイル | 接続 | 起動時の撮影モード |
|---|---|---|
| [HomeSSL.cmd](HomeSSL.cmd) | USB / ADB | 120 |
| [HomeSSL-WiFi.cmd](HomeSSL-WiFi.cmd) | Wi-Fi | 120 |
| [HomeSSL-Fast.cmd](HomeSSL-Fast.cmd) | Wi-Fi | 240 |

USB では PC の起動ファイルが端末アプリを起動します。映像が出ない場合はカメラ権限とロック状態を確認してください。ビューアーは一つだけ起動します。

Wi-Fi の初回は PC と端末を同じ信頼できる LAN に接続し、USB をつないだまま端末で **Home SSL WiFi** を開きます。端末に IPv4 アドレスが表示されたら PC で実行します。

~~~powershell
uv run --locked src/pc/pair_wifi.py
~~~

USB を外して Wi-Fi 用の起動ファイルを開きます。次回からは端末アプリを開いてから PC 側を起動するだけです。無線 ADB は不要です。端末のアドレスが変わったら IP ボタンで変更します。

ペアリングでは証明書の指紋と共有鍵を USB 経由で %LOCALAPPDATA%\HomeSSL に保存します。端末の再インストール後は再ペアリングしてください。開発用 APK は adb の run-as を使うためデバッグ可能です。鍵やペアリングファイルを共有せず、端末の TCP 19540 は外部公開しないでください。終了時はビューアーを閉じ、通信断の場合は端末の戻る操作で撮影も止めます。

## 走行実験

- 既定は Home SSL です。SSL のマーカー配置を使う独自実装です。中央が黄色の ID 0〜15 に対応し、青チーム、ボール、フィールド線は検出しません。
- Camera で映像を確認し、Overlay で ID と向きを重ねます。計測時は Camera をオフにすると認識結果だけが届きます。ID の選択は表示、CSV、UDP に反映し、runtime/selected.json に保存します。
- 30、120、240 は撮影要求値です。240 では P20 Pro の画角の幅・高さが通常の約69%になります。Pixel 8 Pro の 240 は 120 とほぼ同じ画角で、120 より受信頻度が低く、照明によっては検出が途切れます。LIVE は PC の受信頻度です。モード変更時は一時的に出力が止まります。
- X は画像右、Y は上、原点は画像中心。位置は mm、角度は右向きを 0 とする反時計回りの rad です。画面の角度表示は度です。表示範囲は 2000 × 1100 mm。端末のレンズ高 1540 mm、マーカー高は 0 番 100 mm、7 番 90 mm、ほか 30 mm を仮定しています。pixel_x と pixel_y は表示中の画角を 1280 × 720 に換算した座標です。自動校正はありません。設置ごとに既知の位置・距離・向きで確認してください。
- CSV で runtime/tracks/ に記録します。phone_capture は端末の画像取得処理開始時刻です。端末と PC の時計は同期していません。受信間隔には pc_monotonic を使用します。
- PC は選択した検出を [SSL_WrapperPacket](https://github.com/RoboCup-SSL/ssl-protocol-defs/tree/fdd7988ac689d894479b4ec80ce054ba2e686836/proto/vision) の detection として UDP 127.0.0.1:10006 に転送します。TrackerWrapperPacket、Geometry は送信しません。Wi-Fi では到着間隔が空いた後にデータがまとまって届くことがあります。制御に使う場合は欠測や古いフレームを扱う処理が必要です。

## Vision Processor を使う場合

標準版で Vision Processor を選ぶと VP unavailable になり、出力が停止します。Home SSL を選ぶと復帰します。両方式を切り替える場合は以下の APK を使用します。

WSL Ubuntu 24.04 で Git、uv、Python 3、libeigen3-dev、opencl-headers、Linux x86_64 用 Android NDK r27d を用意します。端末側は arm64 と利用可能な OpenCL ランタイムが必要です。NDK は WSL 内の ANDROID_NDK_HOME または ~/android-ndk-r27d を参照します。別の配置なら -WslNdk に WSL 内の絶対パスを指定します。

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -WithProcessor -Install
~~~

ビルド時に [SSL Vision Processor の固定コミット](https://github.com/RoboCup-SSL/ssl-vision-processor/tree/5157610ed2a8512f78f7759aa3b5dfe3227c86f8) を一時取得します。インターネット接続が必要です。出力は build/android/HomeSSL-VP.apk。上流の OpenCL カーネルとロボット認識処理を使用し、入力、候補探索、追跡を単眼の Android 環境に合わせています。[上流ライセンス](src/native/LICENSE-processor.md) を APK に含めます。通常の端末アプリと同じ署名・パッケージで更新します。

## オフラインテスト

~~~powershell
uv run --locked tests/test_stream.py
~~~

JDK と Android SDK Platform 28 を使い、マーカーパターン、Java から Python への通信、ID 選択、プレビューとエンジン切り替えを確認します。実機や UDP の送信先は不要です。
