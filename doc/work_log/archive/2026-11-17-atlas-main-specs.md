# Atlas Mainとステアの仕様分担の整理

- 作業日　2026-11-17
- セットアップ　旧4WS_MainFW、specs、ステアFW
- 保管理由　SPI導入前の実装差を含むため

[保管一覧](README.md)

## 作業記録

2026-11-17に、specsとMain/ステアFWの記述範囲を整理した。以前の2026-10-20の整理から、AtlasのCAN接続詳細をMainFW所有へ変更した。

### 現在の実装差

- CM4 SPIと通常モードの機体制御は未実装。Mainの通常制御入口は500 Hz。基板上のモーターデバッグは[本repoで実装・管理](../../../atlas/main/doc/atlas_bringup.md)。
- Orion汎用解析は8 byte限定、NaN/Inf拒否。電源デコーダーはCAN2の0x215/216のDLC4を扱う。Atlasの通常CANとステアV3更新は専用経路で処理する。[ステアFW更新](../../../atlas/main/doc/steer_fw_update.md)
- CAN2高負荷時のRX破棄は未解決。詳細な検証状況は各実装文書で管理する。
- Orionの停止条件・UART・ブートローダーをAtlasへ適合済みとして転用しない。
