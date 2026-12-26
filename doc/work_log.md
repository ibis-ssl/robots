# 作業ログ

## 2026-12-26　移行先の準備

AtlasとOrionを同じリポジトリで開発するため、機種別のフォルダと共通部分の置き場を作り、[移行対象と配置先](overview.md)を整理した。既存のGit履歴は取り込まず、必要な判断、実機での確認結果、未解決事項をこのログに残す。固定の機体構成は文章と図で管理する。

### 移行元の照合結果

- FWとSBC・PCツールの7リポジトリで、手元のコミットが一覧の各リモートブランチの先頭と一致した。Atlas SubのFWはCubeIDEの作業フォルダにある。
- Orion Mainは `Documents/CubeProjects` 側を選んだ。CubeIDE側の同名フォルダにはGitHubの `main` との差分があった。`Orion_CM4_unwind` は `Orion_CM4` の別作業ツリーで、独自のコミットはなかった。
- `KiCAD_Projects` ではAtlasのMain、Sub、赤外線LED、Cubie A7Z給電基板が未追跡で、ステア基板に未コミットの変更があった。移行時は手元のファイルも確認する。
- Orion Mainの `mother_orion_v5` はGitHubと手元で回路図・PCBが一致し、プロジェクト設定に差があった。設定を照合してから一組だけ取り込む。

### ソース移行時に確認すること

- `host/apps/atlas_update.py` のFW検索先と、`host.atlas_sim` の実行手順を配置先に合わせる。
- `host/lib/fleet/deploy.py` ではリポジトリ全体が配備用に圧縮される。SBCへの配備対象を絞り、基板設計や機構資料が含まれないことを確認する。
- 各基板のビルドに必要なファイルを選び、認証情報、端末固有の設定、生成物、作業用ログは取り込み対象から外す。

## 2026-12-26　公開範囲とSBCの処理分担

- `robots` に移す内容は公開する。既存リポジトリの公開設定は変更していない。
- `specs` はルートに一つだけ置き、`main` の `148511c` を参照した。仕様本文の見直しは `robots` 側の整理後に進める。
- KiCadの設計プロジェクトと公開用の `OrionHardware` を対象から外した。基板については回路図、外観データ、設計仕様を扱う。
- [Orion_CM4の処理と分割案](sbc_layers.md)で共通処理と機種ごとの責務を整理した。`shared/sbc/` は空のままにし、ソースの配置は保留した。
- `Orion_CM4` の `1158284` と `4WS_MainFW` の `a86059b` を照合した。Radxa ZEROのUART起動設定と、走行指令をJ15でのみ受け付ける4WS Mainの組み合わせは、移行時に区別する。

### 移行前の動作確認

WSLの一時フォルダで `Orion_CM4` をビルドし、`cm4/build.sh` の制御・通信・シミュレーション試験、FW更新の模擬試験37件、配備の模擬試験1件が通った。

追加で、同一のMode 3停止指令をカウンタ17、18、19の順にループバックUDPで送り、各番号を1回ずつ再送した。Orionの仮想UART、Atlasの仮想UART、AtlasのSPI転送前のプロセス間ソケットで、各番号のMain向け72バイトが一致した。同じ番号の再送から40 ms以内に追加出力はなかった。SPIバス、Mainの受理、実機動作はこの試験の対象外とした。

## 2026-12-26　電源基板の配置とSBCの図解

電源基板は今後機種ごとに変わる可能性があるため、FWの移行先を `orion/power/` と `atlas/power/` に分けた。基板資料は各機種の `hardware/power/` に置く。実装を分ける必要がない限り両機種で同じ実装を使う方針を[開発ルール](../AGENTS.md)に記載した。今回は空フォルダの移動に限り、`F303_boost` はまだ取り込んでいない。

[SBCの図解資料](sbc_layers.pdf)を作成し、[処理ごとの説明](sbc_layers.md)に3枚の図を載せた。指令・帰還の6層とUART・SPIの通信経路は現行実装を示し、SBCのフォルダ構成は検討中の案として区別した。

## 2026-12-26　SBC全体構成図

PC、各機体のSBC、Main基板の接続と処理分担を[1枚の構成図](sbc_layers.md)にまとめた。通信の詳細とフォルダ配置案は資料から外した。

SBC全体構成図に6つの処理層と、帰還を次の制御に使う経路を追記した。

## 2026-12-26　FW・SBC・PCツールと基板資料の配置

開発PCの作業ツリーから必要なファイルをコピーした。履歴は引き継いでいない。移行元のパスはホームフォルダからの相対パスで示す。

| 用途 | 移行元 | ブランチ | 手元のフォルダ | 配置先 |
| --- | --- | --- | --- | --- |
| Atlas Main | [4WS_MainFW](https://github.com/ibis-ssl/4WS_MainFW/tree/feature/a7z-spi-check) | `feature/a7z-spi-check` | `Documents/CubeProjects/4WS_MainFW` | [atlas/main/](../atlas/main/) |
| Atlas ステア2枚 | [4WS_G474_Controller](https://github.com/ibis-ssl/4WS_G474_Controller/tree/dev/dual_board) | `dev/dual_board` | `Documents/CubeProjects/G474_SWCLDvier` | [atlas/steer/](../atlas/steer/) |
| Atlas Sub | `AtlasSubBoard_V1`（Git管理外） | — | `STM32CubeIDE/workspace_1.17.0/AtlasSubBoard_V1` | [atlas/sub/](../atlas/sub/) |
| Orion Main | [G474_Orion_main](https://github.com/ibis-ssl/G474_Orion_main) | `main` | `Documents/CubeProjects/G474_Orion_main` | [orion/main/](../orion/main/) |
| Orion 左右BLDC | [Orion_F303_BLDC](https://github.com/ibis-ssl/Orion_F303_BLDC/tree/dev/fw_ota) | `dev/fw_ota` | `STM32CubeIDE/workspace_1.17.0/Orion_F303_BLDC` | [orion/bldc/](../orion/bldc/) |
| Orion Sub | [Orion_F303_sub](https://github.com/ibis-ssl/Orion_F303_sub/tree/dev/fw_ota) | `dev/fw_ota` | `STM32CubeIDE/workspace_1.17.0/Orion_F303_sub` | [orion/sub/](../orion/sub/) |
| Atlas・Orionの電源・キッカー | [F303_boost](https://github.com/ibis-ssl/F303_boost/tree/dev/fw_ota) | `dev/fw_ota` | `STM32CubeIDE/workspace_1.17.0/F303_boost` | [atlas/power/](../atlas/power/)、[orion/power/](../orion/power/) |
| SBCとPCツール | [Orion_CM4](https://github.com/ibis-ssl/Orion_CM4/tree/feature/a7z-spi-check) | `feature/a7z-spi-check` | `Documents/Orion_CM4` | [SBCとPC](overview.md) |

参照時のコミットはAtlas Mainが `a86059b`、ステアが `64ca7d5`、Orion Mainが `d7677d9`、BLDCが `a7ab9f3`、Subが `66f76d8`、電源が `c00732b`、Orion_CM4が `803f083`。Atlas SubにはGit履歴がない。電源とOrion Subにはビルドに必要なGit管理外のMakefile類も取り込んだ。

- 機構とMainの通信方式が異なるため、Atlasの操舵とSPI処理、Orionの位置制御を各機種に置いた。共通の通信処理とビルド・配備の参照先を更新した。
- KiCadから回路図10件と表裏の図20件を出力し、PDFを描画してSVGの構文を確認した。電源基板は両機種に同じ資料を置いた。設計プロジェクト、OrionHardware、実機のFlash読み出し、個人の鍵、計測ログは取り込んでいない。
- Gitに登録したファイルだけを展開し、Windowsで8か所のFWをビルドした。LinuxでSBCのビルドと制御・通信・FW更新の模擬試験を実施した。WindowsでPCツール68件とAtlasのシミュレーション23件が通った。
- 実機への配備、FW書き込み、コンテナ公開、旧リポジトリの変更は実施していない。specsの参照は `148511c` のままにした。[判断事項](decisions.md)を別にまとめた。

### Atlas 0番機の引き継ぎ

[Orion_CM4の作業記録](https://github.com/ibis-ssl/Orion_CM4/blob/803f083/doc/work_log.md)によると、ステアID 0は消去応答が2回タイムアウトした後、3回目の再転送で復旧した。電源とSubの版照会は100回中、初回でそれぞれ89回と86回、最大3回の試行で100回と99回成功した。MainのCAN自動再送は無効のまま。これらは移行前の機体での測定値で、robotsからビルドしたFWの実機試験は未実施。

## 2026-12-26　AtlasのSPI専用化と機体上の配置

- AtlasはCubie A7ZのSPI2とMainのJ15で通常通信とFW更新を扱う。MainのLPUART1、J13保守処理、UARTブート更新とZERO向け配備設定を削除した。既存イメージを識別する `ATLASJ13` は残した。UART4デバッグ、SubのESC通信、OrionのUARTは用途が異なるため維持した。
- 両機種の配備先を `~/robots` に統一した。Atlasは `atlas-spi.service` から個体設定の番号で2プロセスを起動する。実機への配備、機体上のファイル移動、FW書き込みは実施していない。
- ステアの外部仕様にMA7x2_enc_V1の接続を記載した。エンコーダー基板の内部設計は収録していない。
- 旧7リポジトリの既定ブランチと移行元ブランチでREADMEだけを更新した。旧Orion_CM4のビルド、シミュレータとrobot-managerのイメージ公開は移していない。specsの参照は変更していない。
- MainのブートとA/B、ドライバー試験、PCツール69件、Atlasシミュレーション23件、LinuxでSBCビルドと結合試験、配備復旧試験、FW更新試験38件を確認した。巻き戻し要求の試験が一度失敗した。コードを変えずに再実行して全件通過し、同試験の単独10回では再現しなかった。

## 2026-12-26　GitHub Actionsの移行

robotsの `c64808ef9411ff7e59ca8100d2d06b42b57d941d` で [build](https://github.com/ibis-ssl/robots/actions/runs/51918578002) が全項目を通過した。[cm4-sim docker](https://github.com/ibis-ssl/robots/actions/runs/51918577928) は初回の公開が権限不足で失敗した。既存パッケージのActions許可先にrobotsをWriteで追加し、再実行で公開、匿名取得、起動に成功した。旧Orion_CM4の権限とワークフローは維持した。両方から同じlatestを更新できるため、旧側からは公開せず、craneではSHAを固定して使う。

SHAタグとlatestのダイジェストはともに `sha256:3c28f293cef6a1ec91a13dba13769390cbfd31d42a8a2592d5501530c509a683` だった。匿名取得したイメージから実行ファイルを取り出し、WSLで `test_cm4_sim.py` の22件が通った。crane本体とsimulator-cliは起動していない。

craneの `8c3f7e61d` とspecsの `148511c` を参照した。単独版robot-managerにOrionの状態応答を模擬入力し、停止時も稼働表示になることを確認した。[判断事項](decisions.md)に対応範囲を記載した。管理画面と実機の設定は変更していない。

## 2026-12-26 機体統合後の通信仕様とcraneの参照確認

[specs #39](https://github.com/ibis-ssl/specs/pull/39)をマージし、参照を `e488e3e` に更新した。AtlasのMain接続はCubie A7ZとMainのJ15をSPI2で結ぶ構成に統一した。通信識別子 `ATLASJ13` は維持した。Orionの位置目標はCM4で、Atlasの位置目標はcraneで速度指令へ変換する。設定パケットのv2とv3の説明も実装に合わせた。

[crane #1694](https://github.com/ibis-ssl/crane/pull/1694)では同じspecsを参照し、仕様差分の確認手順を追加した。craneとSBCとOrion Mainで指令の先頭25項目の列挙定義が一致し、craneとSBCでは続く位置目標など6項目も一致した。拡張フラグの定義範囲は異なるため、ヘッダー全体の一致は前提にしない。

WSLで `cm4/build.sh` と配備・更新関連のテスト、Windowsで帰還・機体設定の19件、craneのレイアウト生成の3件が通った。実機とROS 2を組み合わせた試験は実施していない。craneのシミュレータの固定タグは変更していない。

単独版robot-managerと専用のComposeファイルを削除した。crane内蔵版の動作は変更していない。

## 2026-12-26 Atlas 0番機のA7Z移行

ホスト名を `atlas-00` に設定し、`ibis` でSSHとSPI2のアクセスを確認した。CUI起動、日本語ロケール、日本時間に切り替え、時刻同期の設定は維持した。SSL_ibisの固定IPは192.168.20.100/24のまま、ゲートウェイを192.168.20.1に変更し、Wi-Fi省電力を無効にした。ゲートウェイからのARP応答は確認できなかった。

機種判定を実機の表示に合わせ、`37abd2e` を配備した。再起動後にPCで3秒間に374件の帰還を受信し、CRCエラーは0件だった。IPv4の設定前に機体照合が失敗して3秒後に自動復帰したため、Atlasの起動処理にIPv4の待機を追加した。Mainなどの基板FWは変更していない。

## 2026-12-26 Orion 7番機のCM4移行とMain更新

[PR #1](https://github.com/ibis-ssl/robots/pull/1)のマージ後の `1522a43` をCM4とMainに配備した。CM4のホスト名を `orion-07` に設定し、固定IP 192.168.20.107、ユーザーibis、UART /dev/serial0を維持した。Wi-Fi省電力を無効にしてCUI起動に変更し、再起動後のSSHと管理APIを確認した。旧環境からカメラ実行ファイルとHSV設定を引き継いだ。USBカメラは320×240 MJPGで120 fpsを指定し、実測は約50 fpsだった。240フレーム取得時に開始直後のバッファ欠落が1件あった。

MainはDebugビルドのA/Bを用意し、稼働中のBを残してAへ書き込んだ。AのビルドIDは1798274881、CRC32Cは7829DA69、サイズは86,072バイト。仮起動後と確定後にSub・左右BLDC・電源の応答を確認した。4枚の版は変更していない。UARTの100件とPCで3秒間に受信した372件の帰還にCRCエラーはなかった。走行とキックは試さず、管理APIの待機状態に戻した。

## 2026-12-26 Orion 7番機の露出とボール検出

USB 0806:0806、MJPEG 320×240、要求120 fps、V4L2バッファ3枚。露出変更後の1.2秒を除き、各条件で約2.5秒間、OpenCVでデコードが終わった時刻を単調時計で記録した。輝度はグレースケール全画素の平均値（0～255）。静止球の目視中心 (154,175) から5 px以内を一致とした。比較中のHSVは下限 [0,100,100]、上限 [15,255,255]。

| 露出 ms | ゲイン | 補正 Hz | fps | 輝度 | 間隔中央値 / 95%点 ms | 中心一致率 % |
|---|---:|---:|---:|---:|---:|---:|
| 自動 | 0 | 50 | 49.8 | 106.0 | 20.00 / 20.29 | 100 |
| 自動 | 0 | 60 | 59.7 | 97.0 | 16.01 / 19.99 | 100 |
| 7.8 | 0 | 60 | 119.2 | 54.9 | 8.00 / 11.99 | 24.1 |
| 7.8 | 40 | 60 | 119.0 | 89.4 | 8.00 / 11.99 | 38.6 |
| 7.8 | 80 | 60 | 119.2 | 124.4 | 8.01 / 11.96 | 0 |
| 7.8 | 50 | 無効 | 99.7 | 103.3 | 11.94 / 12.01 | 48.2 |
| 7.8 | 50 | 50 | 99.7 | 114.4 | 11.90 / 12.01 | 29.5 |
| 5.0 | 50 | 無効 | 119.0 | 71.9 | 8.01 / 11.99 | 0 |
| 5.0 | 50 | 50 | 119.1 | 76.5 | 8.00 / 11.99 | 0.3 |
| 5.0 | 50 | 60 | 119.0 | 64.2 | 8.00 / 11.99 | 0 |
| 4.0 | 80 | 60 | 119.2 | 67.1 | 8.01 / 11.99 | 0 |
| 2.0 | 100 | 60 | 119.0 | 42.3 | 8.00 / 11.99 | 0 |

Hが179と0をまたぐため、[撮影条件](camera.md#orion-7番機の撮影条件)とHSVを合わせて変更した。12秒間の1,429枚で中心はすべて5 px以内、平均 (154.0,174.7)、半径17.0 px。119.04 fps、間隔中央値8.02 ms、95%点12.10 ms、最大16.04 ms。輝度は平均80.2で、起動後の変動を含む。ボールの周囲を除外した領域に1枚だけマスクが残った。ボールなしでの試験や移動中の評価は含まない。

PCへの単画像取得は原画像7.7 fps、マスク7.9 fps。7番機でビルドした実行ファイルから10秒間に200組を受信した。約1.87 Mbps、平均輝度87.9、受信間隔の中央値50.2 ms、95%点53.6 msだった。200組すべてでマスクから再計算した中心と受信座標が一致し、目視位置から5 px以内だった。WindowsのQtビューアーで139組の描画を確認した。旧実行ファイルとHSV設定は7番機の `~/.orion_deploy/camera-before-120/` に保存した。

## 2026-12-26 Orion 7番機の解像度と撮影範囲

USB 0806:0806のカメラを固定し、MJPEG、露出7.8 ms、ゲイン35、60 Hz補正で比較した。背景の特徴点をSIFTで対応付け、RANSACで画像間の拡大率と位置を推定した。横・縦は320×240で写った範囲を100%とした概算で、センサー内部の読み出し領域は未確認。速度はCM4でOpenCVの取得・展開・ボール検出を直列に約2.5秒ずつ実行した結果で、配信処理は含まない。

| 解像度 | 横 | 縦 | 処理fps |
|---|---:|---:|---:|
| 320×240 | 100% | 100% | 119.0 |
| 352×288 | 92% | 100% | 119.0 |
| 640×480 | 100% | 100% | 88.2 |
| 800×600 | 75% | 75% | 45.1 |
| 1024×768 | 112% | 113% | 29.9 |
| 1280×720 | 100% | 75% | 28.6 |
| 1280×1024 | 100% | 107% | 20.3 |
| 1920×1080 | 150% | 113% | 13.2 |

640×480はV4L2で30.5 fpsを明示した場合も120.1 fps指定時と同じ範囲だった。320×240に戻して中心と処理速度の再現を確認した。実機設定と配備版は変更していない。
