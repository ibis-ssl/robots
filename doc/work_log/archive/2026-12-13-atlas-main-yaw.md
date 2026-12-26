# Atlas Mainの方位補正

- 作業日　2026-12-13
- セットアップ　Atlas Main、Vision、Main
- 保管理由　AtlasのSBC接続をJ15 SPI2に統一したため

[保管一覧](README.md)

## 作業記録

- 2026-12-13 [機体方位の補正](../../../atlas/main/doc/sbc_spi.md#機体方位の補正)を追加した。Debug／Releaseのクリーンビルドと `uv run --locked ./Script/test_drivers.py` に合格した。±90°の静止同期、±180°境界、500／501 ms、履歴不足、奇数msの補間、RTT優先、Vision無効、J13の度単位と未キャリブレーション時のNaNを確認した。実機の軸方向、旋回時の遅延とOLED表示は未確認。
