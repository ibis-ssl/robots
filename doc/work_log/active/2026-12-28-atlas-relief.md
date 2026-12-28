# Atlas L180の上部フレーム・回路台・天板の逃げ加工と開閉検証

- 作業日　2026-12-28
- セットアップ　Windows開発PC、study/atlas-camera-fit、CadQuery、MeshLib。ATLAS_2026A_1226.stepのコピーから作成。Fusion原本、参照リポジトリ、基板設計は変更なし。

[作業ログ一覧](../../work_log.md)・[加工した3部品のSTEP](../../../atlas/doc/camera_study/Atlas_L180_relief.step)・[カメラとUSB](../../../atlas/doc/camera_study/L180_fixed_A7Z.step)・[再現コード](../../../atlas/doc/camera_study/relief.py)・[判定結果](../../../atlas/doc/camera_study/relief_results.json)

[閉](../../../atlas/doc/camera_study/relief_closed.png)・[45°](../../../atlas/doc/camera_study/relief_half.png)・[切削範囲](../../../atlas/doc/camera_study/relief_cut.png)・[軸受](../../../atlas/doc/camera_study/relief_hinge.png)・[回路台](../../../atlas/doc/camera_study/relief_tray.png)

## 変更した形状

[前回の配置](2026-12-28-atlas-stack.md)と同じ俯角18°、A7ZとTX20Uは現行位置。機体座標、単位mm。3DP部品の再製作を想定し、切削に加えて以下の形状変更を行った。

- 上部フレームに幅82のカメラ開口と幅22.5の配線用切り欠きを設けた。天板前縁はX−5.75～16.75、Z−54.5まで除去。
- 天板の軸受は幅10を維持してX方向に−8移し、固定側にも逃げと径3.2の軸穴を設けた。回転中心は現行のY89.5、Z−70。軸ピン長、抜け止め、組立手順は要設計。
- 回路台は切削だけでは左右が分離する。高さ1.6の連結部を付け、中央をUSBの前方に迂回させた。追加部とMainの隙間0.90、A7Zとは4.90、上部フレームとは1.05。再読込したSTEPは天板1、上部フレーム一式3、回路台1の計5ソリッドで有効。

## 形状検査

| 部位 | カメラとの最小隙間 mm | USBとの最小隙間 mm |
| --- | ---: | ---: |
| 上部フレーム | 2.00 | 1.05 |
| 回路台 | 0.65 | 1.02 |
| 天板 | 9.32 | 0.56 |
| マーカー | 10以上 | 2.06 |

天板・マーカーをX軸回りに0～−90°、0.1°刻みで901姿勢検査。閉じるときも同じ剛体軌跡。最小隙間はメッシュでのサンプル値。天板からA7Z一式へ2.20、Mainへ4.11、回路台へ5.00。USBとは閉じた位置で最接近し、45°で2.51、90°で3.15。天板と上部フレームは0～0.3°でメッシュの接触判定があったが、4姿勢ともソリッド交差体積はゼロ。加工前にも後部で接触があり、その面は変更していない。入力値の丸めやメッシュ化の影響があり、製造公差やたわみへの余裕を保証しない。

電池形状での判定は実施していない。自由配線、ヒンジピン、ねじ、実際のカメラ固定具、部材の強度、視野の遮りは対象外。前回のA7Zとカメラ間0.35 mmも変わらない。

再現は atlas/doc/camera_study で extract.py 実行後に `uv run --no-project --with cadquery --with meshlib python relief.py`。
