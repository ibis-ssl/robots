# Atlasの前方カメラ搭載位置をOrionのFusionモデルと比較

- 作業日　2026-12-28
- セットアップ　Windows開発PC、robots 91a8dc8から分岐したstudy/atlas-camera-fit。Fusion内蔵MCP、RoboCupSSL_ibisのATLAS_MAIN_ASSY_2026A v111とORION_MAIN_ASSY_2026A v2。実機操作なし。

[作業ログ一覧](../../work_log.md)・[配置検討と制約](../../../atlas/doc/camera_fit.md)・[側面図](../../../atlas/doc/camera_fit.svg)

Orionのトップフレーム内の既製品相当モデルを、Fusionの一時BRep上でAtlasに重ねた。OrionはX=−20、Atlasではマザー基板と干渉するためX=0を選び、上へ2 mm・前へ1.5 mm移した。TOPと回路台の干渉を確認。天板、A7Z、ドリブラーに対する距離と、球中心を狙う視線を評価した。A7Zは参照版v1のまま。現物のケーブル、画角、取付強度は未検証。

読み取り専用スクリプトで調べ、両アセンブリのisModifiedがfalseであることを確認した。Fusionの保存・参照更新、ハードウェアリポジトリの編集、FWや共通仕様の変更は行っていない。12月26日の画像処理と撮影範囲の記録は実測条件が有用なため維持した。検討資料は作業ブランチに限定する。
