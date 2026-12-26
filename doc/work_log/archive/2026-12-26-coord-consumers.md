# 共通カメラ座標の利用先の確認

- 作業日　2026-12-26（元の記録に日付がないため、見出しを追加したコミットの日付）
- セットアップ　robots、specs e488e3e、craneの作業ツリーとorigin/develop
- 記録元　[fa796855](https://github.com/ibis-ssl/robots/commit/fa796855d4bb6ead48d3e69d3e7858b3cb1adb19)
- 保管理由　整数座標の利用状況調査

[保管一覧](README.md)

## 作業記録

robots、specs e488e3e、craneの作業ツリーとorigin/develop 7dd1ff005を確認した。craneではカメラ搭載フラグとLocalCameraModeの指令定義・デバッグ表示を確認した。機体カメラの画素座標を購読する処理は見つからなかった。specsにあるmode 7・8のボール基準制御は現行の指令ブリッジには未実装。Orion Mainのstate_func.cに手動時の横速度補正があるが、現行UARTではfpsがゼロで観測は更新されない。

原画像座標、ローカルUDP、UARTを維持し、CM4内の診断で中心差と検出有無を確認できるようにした。7番機のmulticast 120件すべてで中心差の計算が一致した。疑似UARTを使うブリッジ試験24件が通った。7バイトと8バイトの両方のカメラ入力、中央検出と未検出の区別、カメラ入力時にUARTの64～70がゼロであることを検証した。
