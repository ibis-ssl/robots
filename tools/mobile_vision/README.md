# MobileVision

Android端末1台を真上に固定し、黄色チームのマーカーを認識して、PCに位置と向きを表示します。家庭で機体の走行を観察するための独立した開発ツールです。機体への指令は送りません。robots本体のセットアップ、ROS、Duck、specsの取得は不要です。

[手動走行GUI](../../doc/host_tools.md#手動走行の観測入力を選ぶ)と組み合わせる場合は、PCビューアーを起動し対象IDを選んでおきます。GUIの「自動」で対象の黄色マーカーが認識されると、タイトルに「自動 / MobileVision」と表示されます。競技用の入力もある場合は「MobileVision」に固定できます。

## 初回の準備

PC は Windows、撮影は Google Pixel 8 Pro（Android 17）または Huawei P20 Pro（HW-01K、Android 9）の背面カメラを想定しています。Pixel 8 Pro ではまず USB の 120 モードを使ってください。高速モードは端末固有の解像度・向き・画角を前提とします。他機種の互換性は未確認です。

1. PC に uv、Tk が使える Python 3.13、JDK（javac と keytool）、Android SDK Platform 28、Build Tools 36.0.0、Platform Tools を用意します。adb を PATH に追加します。SDK の既定位置は ANDROID_HOME または %LOCALAPPDATA%\Android\Sdk です。
2. 端末で USB デバッグを有効にし、PC を承認します。adb devices に対象端末だけが表示される状態で、ロックを解除します。
3. PowerShell でこのフォルダ（tools/mobile_vision）に移動し、以下を実行します。ルートの uv 環境とは別に依存関係を管理します。

~~~powershell
uv sync --locked
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -Install
~~~

更新時はビューアーと端末の MobileVision を閉じ、カメラの使用が終了してから -Install を実行します。高速撮影中に APK を上書きするとカメラサービスが異常終了する場合があります。ビルドスクリプトは端末で MobileVision が前面または撮影中と判定した場合にインストールを中止します。

標準版は MobileVision のみを含み、WSL や NDK は不要です。-Install を外すと build/android/MobileVision.apk の作成と署名検証だけを行います。署名はユーザーの Android デバッグ鍵を使用し、未作成の場合は生成します。同じパッケージ local.ssl.home のアプリが別の鍵で署名されている場合は上書きできません。

## 接続と起動

| 起動ファイル | 接続 | 起動時の撮影モード |
|---|---|---|
| [MobileVision.cmd](MobileVision.cmd) | USB / ADB | 120 |
| [MobileVision-WiFi.cmd](MobileVision-WiFi.cmd) | Wi-Fi | 120 |
| [MobileVision-Fast.cmd](MobileVision-Fast.cmd) | Wi-Fi | 240 |
| [MobileVision-Control.cmd](MobileVision-Control.cmd) | Wi-Fi、最新位置優先 | 120 |

USB では PC の起動ファイルが端末アプリを起動します。映像が出ない場合はカメラ権限とロック状態を確認してください。ビューアーは一つだけ起動します。

Wi-Fi の初回は PC と端末を同じ信頼できる LAN に接続し、USB をつないだまま端末で **MobileVision WiFi** を開きます。端末に IPv4 アドレスが表示されたら PC で実行します。

~~~powershell
uv run --locked src/pc/pair_wifi.py
~~~

USB を外して Wi-Fi 用の起動ファイルを開きます。次回からは端末アプリを開いてから PC 側を起動するだけです。無線 ADB は不要です。端末のアドレスが変わったら IP ボタンで変更します。

ペアリングでは証明書の指紋と共有鍵を USB 経由で %LOCALAPPDATA%\MobileVision に保存します。旧版でペアリング済みの場合は従来の保存先をそのまま使用します。ペアリング鍵が変わると旧設定は同じ場所の backup-日時 フォルダに保存されます。端末の再インストール後は再ペアリングしてください。開発用 APK は adb の run-as を使うためデバッグ可能です。鍵やペアリングファイルを共有せず、端末の TCP 19540 は外部公開しないでください。終了時はビューアーを閉じます。

## 計測と制御の選択

端末とPCの両方を更新してください。用途を決めてから起動します。ビューアーに表示されるモードを確認してください。どちらも機体への指令は送りません。SSL形式の位置は速度・加速度の推定を待たずにローカルUDPへ転送します。

- **MEASURE**（通常起動）は取得した検出パケットを順番に記録します。端末は認識待ちと送信待ちのデータを上書きせず、送信待ちが4096件に達すると空きができるまで待機します。古い位置も順に届くため制御には使用しないでください。
- **CONTROL** は `MobileVision-Control.cmd` または `uv run --locked src/pc/viewer.py --wifi --latest` で起動します。USBなら `--wifi` を外します。PCからの要求に対し、認識済みの最新1件だけを返します。JPEGは送信しません。要求と一致しない応答、古い番号、鮮度の上限を超えた応答はUDPに流しません。全件の保存は行いません。受け手も滞留時は最新フレームだけを採用し、対象未検出や受信途絶を監視してください。
- 制御ではPCの要求送信から転送直前までの経過時間に、端末の要求受信時刻から撮像時刻を引いた差を加えてデータの経過時間の上限を見積もります。両端の単調時計の差分だけを使用します。既定の許容値は撮像から65 ms、撮像時刻が取れない場合は画像処理開始から40 msです。受信側での処理時間は含みません。
- 計測では接続ごとに `runtime/frames/` へ自動保存します。CSVボタンによる座標一覧とは別に、対象未検出でも1行残します。設定は計測前に確定し、終了時はビューアーを先に閉じ、残りの受信と書き込みが完了してからUSBやWi-Fiを切ってください。正常終了時に全件の連番を確認できたファイルは `.csv`、切断・撮影モード変更・欠番などで確認できないファイルは `.partial` です。切断後に自動接続した場合は別ファイルになります。カメラがアプリに渡さなかった画像、未検出の対象の位置、切断中の未送信データは復元できません。画像自体は記録しません。空き容量を確認してください。
- 全件記録は `frame`、選択した検出数 `count`、欠番数 `gap`、時刻、補正後のSSLパケット `ssl_base64` を含みます。後処理ではBase64を復号して `SSL_WrapperPacket` として読み、フレーム番号・端末時刻でGUIのログと照合します。画面の `skipped` は表示更新の省略を含み、全件記録の欠番は `missing` で確認します。
- `t_capture` は端末の画像処理開始、`t_sent` はパケット作成時の端末時計（Unix秒）です。センサー時刻や通信路への書き出しとは異なります。単調時計のns列は端末側が `sensor_ns`（取得不可は0）、`entry_ns`、`recognition_ns`、`ready_ns`、`phone_write_ns`、PC側が `pc_rx_ns` です。同期要求の `pc_probe_ns`、`phone_probe_ns` と送受信時刻で時計差を推定します。未対応の0値は同期計算に使いません。端末とPCの時刻をそのまま引き算しないでください。

端末に接続せずに全件記録から撮像・認識・端末内の待ち時間・PC受信までを集計できます。次の例のファイル名は実際の記録に合わせます。同期応答のあるファイルが必要です。2秒より長い記録では起動直後の約2秒を除いて遅延を集計します。

~~~powershell
uv run --locked tests/measure.py --frames runtime/frames/frames_20270102_015519_104099.csv
~~~

## Pixel 8 Pro での運用

1. USB 接続で MobileVision.cmd を開き、120 と MobileVision を選びます。Camera と Overlay をオンにして、画角・ID・向きを確認します。計測する機体の ID だけを選択します。
2. Camera をオフにして、LIVE（PC 受信頻度）と All selected IDs（直近1秒間の受信フレームのうち全選択 ID が揃った割合）を確認します。照明の映り込みや色の白飛びがあれば、照明・端末の位置を調整してください。動作確認の目安は静止状態で99%以上です。機体の位置精度とは別の指標です。
3. 短い通信断では再接続を待ちます。USB では起動時と同じ端末へ転送を復元します。撮影中に通信が切れ、切断検知から約30秒経っても復帰しなければ端末は撮影を終了します。再開には USB で Reconnect、Wi-Fi で端末の MobileVision WiFi を使います。初回の接続待ちは USB で30秒、Wi-Fi で3分です。すぐに止めたい場合は端末で戻る操作をしてください。
4. 記録は CSV で開始し STOP で閉じます。書き込み失敗時は画面下のエラーを確認し、保存先と空き容量を確認して記録を再開してください。失敗中のデータは復元できません。

Pixel 8 Pro の 240 では室内での白飛びを抑えるため露出を約0.83段下げます。120 では Vision Processor のみ0.5段下げます。切り替え直後は明るさが落ち着くまで待ってください。Pixel 8 Pro の Vision Processor では推定 ID と現在の画像の配色が明確に矛盾すると検出を破棄して再探索します。暗所や強い反射のある環境での検出は保証されません。

## 走行実験

- 既定は MobileVision です。SSL のマーカー配置を使う独自実装です。中央が黄色の ID 0〜15 に対応し、青チーム、ボール、フィールド線は検出しません。
- Camera で映像を確認し、Overlay で ID と向きを重ねます。計測時は Camera をオフにすると認識結果だけが届きます。ID の選択は表示、CSV、UDP に反映し、runtime/selected.json に保存します。
- 30、120、240 は撮影要求値です。240 では P20 Pro の画角の幅・高さが通常の約69%になります。Pixel 8 Pro の 240 は 120 とほぼ同じ画角で、120 より受信頻度が低く、照明によっては検出が途切れます。LIVE は PC の受信頻度です。モード変更時は一時的に出力が止まります。
- X は画像右、Y は上、原点は画像中心。位置は mm、角度は右向きを 0 とする反時計回りの rad です。画面の角度表示は度です。表示範囲は 2000 × 1100 mm。既定では端末のレンズ高 1540 mm、マーカー高は 0 番 100 mm、7 番 90 mm、ほか 30 mm を仮定しています。pixel_x と pixel_y は表示中の画角を 1280 × 720 に換算した座標です。自動校正はありません。設置ごとに既知の位置・距離・向きで確認してください。
- CSV で runtime/tracks/ に記録します。phone_capture は端末の画像取得処理開始時刻です。端末と PC の時計は同期していません。受信間隔には pc_monotonic を使用します。
- PC は選択した検出を [SSL_WrapperPacket](https://github.com/RoboCup-SSL/ssl-protocol-defs/tree/fdd7988ac689d894479b4ec80ce054ba2e686836/proto/vision) の detection として UDP 127.0.0.1:10006 に転送します。TrackerWrapperPacket、Geometry は送信しません。Wi-Fi では到着間隔が空いた後にデータがまとまって届くことがあります。制御に使う場合は欠測や古いフレームを扱う処理が必要です。

## 寸法補正と遅延計測

Pixel 8 Pro では 120 の入力を 1280 × 720 にして処理と転送の待ちを減らします。240 は受信頻度との兼ね合いで、撮影から受信までの時間を優先するときの候補です。[今回の実測と限界](../../doc/work_log/active/2027-01-01-pixel8-metrology.md)を参照してください。

ビューアーを終了し、更新した APK で計測します。Wi-Fi のときは端末で MobileVision WiFi を起動し、計測コマンドに `--wifi` を付けます。通常の USB 起動は自動です。

~~~powershell
uv run --locked tests/measure.py --mode 120 --seconds 20 --save runtime/120.json
uv run --locked tests/measure.py --mode 240 --seconds 10 --save runtime/240.json
uv run --locked tests/measure.py --mode 30 --seconds 10 --save runtime/30.json
~~~

- 先頭2秒を除外します。時刻の単位は表示が ms、保存する単調時計が ns です。sensor → rx は撮影時刻から PC 受信、t3 → rx は端末の書き込み直前から PC 受信です。30 と時刻基準が不明な端末では sensor を省略します。画面描画や PC からの UDP 転送は含みません。片道は往復の対称性を仮定した推定値です。
- 端末とPC間の内部通信では、通常の全件保存はビット28、最新位置は29、全件保存の終了要求は30を使用します。診断時のみ制御ビット19で色円を含む計測を要求し、負の制御値で同期番号を送ります。応答には時刻、通常のパケット、MobileVision では色円の中心を含めます。PC の UDP 転送は停止します。保存する座標は補正前です。標準出力の位置と静止ばらつきは有効な補正を使います。`--vp` は遅延の測定用です。
- 設置ごとの補正には、固定した端末、床面のメジャー、静止した ID 0・2・3・7 を使います。同じ配置で背面の高解像度静止画と上記の MobileVision の記録を用意します。[入力例](tests/still.example.json)の値を今回の静止画に合わせて置き換え、`runtime/still.json` に保存します。画像左上原点の px で、cx・cy は基準中心、focal は静止画の焦点距離、ticks は印刷された0から1100 mmまで100 mm刻みの12点、markers は中心・前左・前右・後左・後右の順です。入力例を別の設置に流用しないでください。

USB で端末を接続してビューアーと撮影を終了し、更新済み APK で `uv run --locked tests/still.py runtime/x.jpg` を実行すると、背面カメラの最大静止画サイズで1枚撮影します。メジャーを縦に置き直し、保存名を `runtime/y.jpg` に変えて繰り返します。端末内の一時写真は PC に保存後に削除します。

[縦横の入力例](tests/cross.example.json)では、横の ticks に加え、縦の vertical_ticks に0〜900 mmを100 mm刻みで10点指定します。両方向とも同じ平面にテープを伸ばし、画像上の角度は60度以上離してください。静止画間のずれは動かない背景の特徴点で合わせ、目盛りと直近の動画に対応するマーカーを同じ基準画像の座標で入力します。撮影後の目盛り読み取りと画像間の位置合わせは別作業です。

横の0・500・1100 mmと縦の0・400・900 mmから傾きと縦横の倍率を求め、ほかの目盛りで誤差を確認します。目盛りの残差が3 mmを超える場合は入力や段差を確認してください。縦の入力を省略すると従来どおり横の目盛りとマーカーの規定寸法から推定します。[縦横の検証記録](../../doc/work_log/active/2027-01-01-pixel8-vertical.md)も参照してください。

~~~powershell
uv run --locked --with numpy tests/calibrate.py runtime/still.json --capture 120 runtime/120.json --capture 240 runtime/240.json --capture 30 runtime/30.json
~~~

結果を確認し、同じコマンドに `--usb`（現在の ADB 端末）、`--wifi`（ペアリング済み端末）、または両方を追加すると `runtime/calibration.json` の対象端末だけを更新し、他端末の補正は残します。USBは端末、Wi-Fiはペアリング先で識別します。両方を指定する場合は同じ端末であることを確認してください。ビューアーを再起動し、下端の Calibrated を確認してください。Default scale は既定値です。破損した設定では出力を止めます。

補正時は静止画の中心を通る光線と床面の交点が原点です。マーカー高を考慮し、PC の俯瞰表示・CSV・UDP の位置と向きを変換します。プレビューと pixel_x・pixel_y、端末内の出力はそのままです。**カメラ・床面・ズームを変えた場合は設定ファイルを退避して再起動し、再校正してください。** 移動は自動検知できません。2方向の距離が合っていても、画面全域の絶対 XY 精度を確かめるには実測した基準点が必要です。

## P20 Pro の画角とオドメトリ比較

P20 Pro では MobileVision の120を基本とし、受信遅延を優先する場合は240も使えます。240は画角が狭く、検出処理内の座標と表示画素の倍率が違います。計測 JSON の同じ検出の座標対から倍率を取得し、補正時に吸収します。Vision Processor の240では、画面端の色円を十分に確認できない候補を棄却します。4つの色円が端にかかる場合は120に戻してください。

[Orion 7番の実測記録](../../doc/work_log/active/2027-01-01-p20-odometry.md)のように停止を挟んだ走行ログがあれば、次のコマンドで比較できます。走行指令は送りません。

~~~powershell
uv run --locked --with numpy python tests/compare_odometry.py runtime/2027-01-01/p20/square.json runtime/2027-01-01/p20/reverse.json --csv runtime/compare.csv
~~~

入力は1走行1ファイルの JSON です。PC の同じ単調時計で取得した秒単位の時刻と区間名を使います。計測専用の `measure.py` の出力とは形式が異なります。

- `vis` は `[時刻, [X mm, Y mm, 方位 rad, ...], 他の検出情報, 区間名]` の列です。
- `fb` は `[時刻, 復号済みのOrion帰還辞書, 区間名]` の列です。CRC 検証済みのデータを使います。
- `cmd` は `[時刻, カウンタ, 方向 rad, 速度 m/s, 停止フラグ, 区間名]` の列です。方位同期後の停止を `stop_sync`、走行を `east` などの一意な名前、停止を `east_hold` などとします。
- 停止末尾250 msの中央値から変位を計算します。車輪はグローバル速度を帰還連番と実測周期で積分します。巡航は指令の先頭250 msと末尾200 msを除き、残りが400 ms以上の区間で2次近似します。4区間以上の走行が複数あれば、他の走行で求めた補正を適用して誤差を検証します。補正はログ上の比較に限ります。

### 方位を変えた走行の比較

[Orion 7番の4方位の検証](../../doc/work_log/active/2027-01-01-orion7-heading.md)では、過去の1周を `--reference` で指定します。検証用の周に合わせて係数を再調整せず、単一倍率、地面に固定した XY 変換、機体の向きに合わせて回した XY 変換を比較します。

~~~powershell
$d = "runtime/2027-01-01/p20"
uv run --locked --with numpy python tests/compare_headings.py --reference "$d/square.json" "$d/headings/quarters.json" "$d/headings/quarter4.json" --csv "$d/headings/square.csv"
~~~

上記 JSON の `vis` と `fb` を使用します。検証用ログは1ファイルに複数周を記録できます。各周は `stop_sync` から始め、東西南北の各方向について走行・減速・停止（例は `east`、`east_decel`、`east_hold`）を1回ずつ記録します。周の境界は `turn`、`turn_stop`、`final_stop` などで区切ります。中断した周は表示して除外します。各辺で機体方位を維持する走行向けです。

### 広い走路と旋回補正の比較

[P20 Pro と Orion 7番の広域試験](../../doc/work_log/active/2027-01-01-orion7-wide.md)では VP 120 を使用しました。HW-01K の VP 120 は、追跡位置付近で5色円の重心と配置を確認できたときに位置と方位を再計算します。確認できない場合は元の VP の値を使います。

~~~powershell
$d = "runtime/2027-01-01/p20"
$w = "$d/wide"
uv run --locked --with numpy python tests/compare_headings.py --reference "$d/square.json" "$w/wide_right.json" "$w/wide_last.json" --max-missing 4 --csv "$w/square.csv"
uv run --locked --with numpy python tests/compare_turns.py --reference "$d/headings/quarters.json" "$w/wide_right.json" "$w/wide_last.json" --csv "$w/turns.csv"
~~~

`--max-missing` は検証用ログの車輪積分で許容する連続欠測数です。既定値2、上限4で、今回の長距離ログは連番と時間間隔を確認して4を指定しました。基準ログは既定値で処理します。

`compare_turns.py` は、方位同期後の `pre_sync` または辺の停止から `turn` に入り、`turn_stop` と `stop_sync` または `final_stop` で終わる旋回を比較します。前後の静止区間の末尾250 msを使います。基準ログからマウス位置の既存の補正に残る誤差を求め、別ログで検証します。出力は機体座標での追加補正量（mm）で、取付位置の実測値とは区別してください。

### FW 更新前後の実測値

[Orion 7番 Main v5 の試験](../../doc/work_log/active/2027-01-01-orion7-fw-odom.md)では、完走した周の帰還に係数を重ねず、Vision との区間変位誤差、各周の終点差、旋回時のマウス誤差を比較します。CSV の `end` は始点からの変位、`turn` は時計回りが負で、角度欄に旋回角が入ります。旋回の集計は絶対角80〜100度です。

~~~powershell
$d = "runtime/2027-01-01/p20"
uv run --locked --with numpy python tests/compare_firmware.py --before "$d/wide/wide_right.json" "$d/wide/wide_last.json" --after "$d/fw5/fw5_all.json" "$d/fw5/fw5_rest.json" "$d/fw5/fw5_last.json" --max-missing 5 --csv "$d/fw5/comparison.csv"
~~~

この比較コマンドの連続欠測許容数は既定2、最大5です。5を指定したのは連番と実際の時間間隔を確認した上記ログ用です。走行中の監視条件には影響しません。

## Vision Processor を使う場合

標準版で Vision Processor を選ぶと VP unavailable になり、出力が停止します。MobileVision を選ぶと復帰します。両方式を切り替える場合は以下の APK を使用します。

WSL Ubuntu 24.04 で Git、uv、Python 3、libeigen3-dev、opencl-headers、Linux x86_64 用 Android NDK r27d を用意します。端末側は arm64 と利用可能な OpenCL ランタイムが必要です。NDK は WSL 内の ANDROID_NDK_HOME または ~/android-ndk-r27d を参照します。別の配置なら -WslNdk に WSL 内の絶対パスを指定します。

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 -WithProcessor -Install
~~~

ビルド時に [SSL Vision Processor の固定コミット](https://github.com/RoboCup-SSL/ssl-vision-processor/tree/5157610ed2a8512f78f7759aa3b5dfe3227c86f8) を一時取得します。インターネット接続が必要です。出力は build/android/MobileVision-VP.apk。上流の OpenCL カーネルとロボット認識処理を使用し、入力、候補探索、追跡を単眼の Android 環境に合わせています。[上流ライセンス](src/native/LICENSE-processor.md) を APK に含めます。通常の端末アプリと同じ署名・パッケージで更新します。

## 実機テスト

ビューアーを閉じ、黄色の静止マーカーを置きます。次の例では ID 0・2・3・7 を使用します。異なる配置なら --ids に視野内の全 ID を指定します。標準では USB で起動し、PC の UDP 転送と映像保存は行いません。

~~~powershell
uv run --locked tests/phone.py --ids 0 2 3 7 --modes 120 --seconds 180 --min-fps 60
uv run --locked tests/phone.py --modes 120 240 30 --repeat 2 --seconds 10
uv run --locked tests/phone.py --wifi --vp --modes 120 120 --seconds 20
~~~

Wi-Fi 試験の前に端末で MobileVision WiFi を開きます。--vp は同梱版、--preview は映像付きです。同じモードを連続指定すると途中で接続を切って復帰を試します。各区間の最初の約2秒を除いて集計します。期待した ID 集合との一致率（既定99%）、最大受信間隔（既定250 ms）、指定した最低受信頻度を満たさない場合や、想定外の ID が出た場合は終了コードが非ゼロになります。p99_ms は受信間隔の99パーセンタイル、skipped は受信したフレーム番号の欠番数で、撮影から表示までの遅延は測りません。

## オフラインテスト

~~~powershell
uv run --locked tests/test_stream.py
uv run --locked tests/test_viewer.py
~~~

JDK と Android SDK Platform 28 を使い、マーカーパターン、Java から Python への通信、ID 選択、プレビューとエンジン切り替えを確認します。ビューアー試験は Tk で受信状態の表示、CSV 失敗後の再開、壊れたプレビュー画像の処理を確認します。実機や UDP の送信先は不要です。
