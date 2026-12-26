# 電源基板の配置とSBCの図解

- 作業日　2026-12-26
- セットアップ　Atlas・Orionの電源基板FWとSBCの構成図
- 記録元　[d9bdc8e9](https://github.com/ibis-ssl/robots/commit/d9bdc8e9a519558cd025f1f144d78e89ecf29528)
- 保管理由　図と配置の検討段階

[保管一覧](README.md)

## 作業記録

電源基板は今後機種ごとに変わる可能性があるため、FWの移行先を `orion/power/` と `atlas/power/` に分けた。基板資料は各機種の `hardware/power/` に置く。実装を分ける必要がない限り両機種で同じ実装を使う方針を[開発ルール](../../../AGENTS.md)に記載した。今回は空フォルダの移動に限り、`F303_boost` はまだ取り込んでいない。

[SBCの図解資料](../../sbc_layers.pdf)を作成し、[処理ごとの説明](../../sbc_layers.md)に3枚の図を載せた。指令・帰還の6層とUART・SPIの通信経路は現行実装を示し、SBCのフォルダ構成は検討中の案として区別した。
