# Atlas Mainの操舵初期化

- 作業日　2026-12-11
- セットアップ　Atlas Main、J13、Debug
- 保管理由　AtlasのSBC接続をJ15 SPI2に統一したため

[保管一覧](README.md)

## 作業記録

- 2026-12-11 J13操舵初期化キャリブレーション。Debugビルドと `uv run ./Script/test_drivers.py` が成功。UART由来の上位入力で開始・継続・完了・解除・非常停止・失効と再開始抑止を確認。実機書き込みと実機キャリブレーションは未実施。
