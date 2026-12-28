# Atlasのステレオカメラ4候補をSTEP化して仮配置

- 作業日　2026-12-28

[作業ログ一覧](../../work_log.md)・[検討結果](../../../atlas/doc/camera_study/README.md)・[寸法根拠](../../../atlas/doc/camera_study/models.md)

## セットアップ

- セットアップ　Windows、Fusion MCPでATLAS_MAIN_ASSY_2026A v111を読み取り、AtlasHardwareのATLAS_2026A_1226.stepをCadQuery 2.8.0で参照した。検討専用ブランチ study/atlas-camera-fit を使用。Fusion原本・参照リポジトリ・基板・FW・通信仕様は変更なし。

## 作業と判定

購入候補の並行調査後に寸法条件を整理し、候補ごとにモデルを作成。機体座標で並列に干渉を確認した。Orionを参考に俯角25°を共通条件とすると、電池・ケース・ドリブラーを避けられるのはAとC。BとDは水平案も比較した。全候補とも共通姿勢ではTOP、天板、Main、A7Z、回路台に変更が必要。実測前の形状推定と離散角度の判定のため、実装可否の確定は保留した。前回の単眼相当モデルの検討は比較用として維持した。
