# Mobile Vision の Pixel 8 Pro 対応と実機試験

- 作業日　2027-01-01
- セットアップ　Windows、Python 3.13、JDK 25、SDK Platform 28、Build Tools 36.0.0、WSL と NDK r27d。Pixel 8 Pro（husky、Android 17）背面カメラ、USB と Wi-Fi、静止マーカー ID 0・2・3・7。

[作業ログ一覧](../../work_log.md)・[Mobile Vision](../../../tools/mobile_vision/README.md)・[PR #5](https://github.com/ibis-ssl/robots/pull/5)

## 確認した問題と修正

元の APK は古い対象 API のため Play プロテクトがインストールを拒否した。最小 API 28 を維持し、対象 API を 36 に更新して任意の libOpenCL.so を宣言した。端末の保護設定は変更していない。

高速撮影の強制終了後にカメラサービスが異常終了し、次の起動に失敗した。USB も Wi-Fi と同じ経路で切り替え、撮影セッションの終了を待ってからカメラを解放するよう変更した。修正後の連続切り替えで再発なし。

Pixel では 120 と 240 の画角がほぼ同じだったため P20 Pro 用の 1.445 倍補正を外した。30 と 240 の色判定も Pixel 用に調整した。画面上の座標は端末で表示画角に換算し、PC 側の固定補正を除いた。機体 FW と共通仕様は変更していない。

## 静止試験

各モードの開始後、映像プレビューを切り、約2秒後から5秒間の PC 受信を集計した。4つの ID をすべて検出したフレーム数を示す。撮影要求値と受信頻度は異なる。

| 接続・認識 | モード | 受信 fps | 4 ID 検出 / 受信 |
| --- | ---: | ---: | ---: |
| USB・Home SSL | 120 | 85.6 | 428 / 428 |
| USB・Home SSL | 240 | 69.9 | 223 / 349 |
| USB・Home SSL | 30 | 29.9 | 150 / 150 |
| Wi-Fi・Vision Processor | 120 | 60.1 | 301 / 301 |
| Wi-Fi・Vision Processor | 240 | 59.1 | 0 / 295 |
| Wi-Fi・Vision Processor | 30 | 30.2 | 151 / 151 |

240 では両方式とも ID 0・2・3 は全フレームで検出したが、ID 7 は Home SSL で断続的に欠測し、Vision Processor では検出できなかった。今回の条件では 120 を推奨する。走行時の追従性、絶対座標、遅延、P20 Pro での再試験は未確認。

両 APK の署名、プレビュー JPEG、ID 絞り込み、PC 内 UDP の復号、オフライン試験5件（合成パターン1,152通りを含む）、Ruff を確認した。Wi-Fi は一時設定を利用し既存の PC 側ペアリングを維持した。

USB で PC ビューアーのプレビュー、再接続、エンジン切り替えと CSV 記録（ID 0・7 のみ378行）を確認した。終了時はカメラの切断と ADB 転送の解除を確認し、Pixel に両方式を含む APK を残した。
