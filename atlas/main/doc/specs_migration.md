# 共通仕様との管理境界

[共通の更新手順](../../../doc/development.md#仕様と実装文書の更新)と[specsの管理方針](../../../specs/README.md#新しい項目を置く際の判断基準)に従う。

## specsで管理する内容

- 機器の役割、停止条件、互換性は[システム構成](../../../specs/common/system_overview.md)と[Atlasの責務](../../../specs/common/atlas_can.md)で定義する。
- PCとA7Zの[指令](../../../specs/common/control_packet.md)・[モード](../../../specs/common/control_modes.md)・[帰還](../../../specs/common/feedback_packet.md)、A7ZとMainの[J15 SPI2](../../../specs/common/atlas_spi.md)・[FW更新](../../../specs/common/atlas_firmware_update.md)を参照する。

## MainFWで管理する内容

| 内容 | 参照先 |
|---|---|
| Atlas CAN ID・予約・基板/軸/バス割当 | [Atlas CAN詳細](design/atlas_can.md)、[ID一覧CSV](design/atlas_can_ids.csv) |
| Main―周辺基板のDLC・byte配置・opcode・CRC・分割・周期・帯域・キャリブレーション転送 | 同上 |
| Mainの受理条件・Orion解析との対応差 | [CAN受信](peripherals.md#can受信)、[基礎ドライバ](drivers.md) |
| ピン・HAL・DMA・IRQ・バッファ・モジュール・ビルド | [ハードウェア](hardware.md)、[コード階層](architecture.md)、[開発](development.md) |
| 検証記録・旧実装調査 | [作業ログ](../../../doc/work_log.md)・[試験報告](records/README.md)、[互換調査](driver_compatibility.md) |

ステアFWも同じCAN詳細を参照し、別のID表を手動で保守しない。共通の角度意味とCAN上の単位が異なる場合は、変換責務を接続仕様へ明記する。
上位・停止・互換性要件も変わる場合は[specsの変更と採用版の更新](../../../doc/git_rules.md#specsの変更)まで行う。


## 参照方向

```text
Main/ステアFW → specsの上位・責務・安全・互換性
ステアFW → MainFWのCAN接続仕様
specsの概要 → MainFWのCAN詳細へのリンク
各FW → 自身の内部実装・操作・検証
```

規範を項目ごとに一つにし、具体的な値や表を複製しない。未実装案を現行実装と区別し、ID変更時は双方の実装と仕様を揃えて結合確認する。
