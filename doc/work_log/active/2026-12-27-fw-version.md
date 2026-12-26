# Orion・AtlasのアプリFWにビルド日と基板別の連番を導入

- 作業日　2026-12-27
- セットアップ　Windows開発PC、PowerShell 7、STM32CubeCLT 1.21.0、WSL Ubuntu 24.04。robots 9a45eedに今回の変更を適用。ホスト試験とビルドのみ。実機の照会・更新・駆動なし。

[作業ログ一覧](../../work_log.md)・[版の更新ルール](../../firmware_update.md#fwバージョンの更新)・[共通仕様PR #40](https://github.com/ibis-ssl/specs/pull/40)

## 互換性と移行

OrionはMainのFWVRがスロットと周辺4枚のID・CRC32Cをそのまま返す。Atlas MainはBID1、ほかはFWVRの既存32ビット欄を使う。ブート、起動世代、CRC方式、Flash配置は変更なし。Atlas Mainの初版は0番機の旧世代48に続けて49とし、以後は独立管理する。ほかの初版は1。AtlasのOLEDは9.1に日付と連番、9.2にCRC32CとMainスロット・世代を表示する。ステアは旧来のCRC照会から、既存の0x611でJ15と同じ更新用CRC32Cを得る方式へ変更。Orionの表示はCM4で行う。

specsはe488e3eからPRマージ後の8a43e00へ更新。ローカルcraneのfeat/check-counter-unicastではspecsの固定参照を確認できなかった。制御・設定・帰還・購読・停止の形式は不変。craneやシミュレータの変更・配備は行っていない。旧形式の照会は日付だけを復元する。旧ツールは新IDをUnix秒として誤表示し得るためツールも更新する。

## 生成物の読戻し

全て2026-12-27（日本時間）。更新ツールでIDを読み戻し、CRC32Cを再計算した。MainはA/B順。ログは開発PCの `tmp/fw-機種-基板.log`。

| 基板 | 構成・入口 | 版 | CRC32C |
| --- | --- | --- | --- |
| Orion Main | Debug build_slot_b.ps1 | 1 | BE10D911 / 736E9424 |
| Orion BLDC | Debug build_application.ps1 | 1 | 731C261F |
| Orion Sub | Debug build_application.ps1 | 1 | E0931B42 |
| Orion Power | Debug build_application.ps1 | 1 | 714AF61F |
| Atlas Main | Release build_atlas.ps1 | 49 | 526ABE8D / 18D43F87 |
| Atlas Steer | Release build.ps1 | 1 | 7F7A650E |
| Atlas Sub | 通常版 build_can.py | 1 | 4BC63CEB |
| Atlas Power | Debug build_application.ps1 | 1 | 99CA586B |

## 試験と記録整理

- 両Powerのbuild.ps1 Debugと更新用ビルドを確認。Windows PowerShell 5では既存の日本語コメントで構文エラーとなるためpwshを使用した。Atlas Subは同じ日に同じ版を2回生成し、出力先の分離とCRC一致を確認。
- OrionのScript/test_fw_confirm.pyで上位ビット付きIDが60バイト応答の各欄に保持されること、周辺応答欠落時の確定拒否を確認。Atlas MainのScript/test_drivers.pyで31画面、新旧ID、うるう日、CRC、失効を確認。ログは `tmp/fw-oled.log`。
- cm4/firmwareの更新試験39件、host.apps.test_atlas_updateの4件が合格。日付・版の境界、旧Unix秒、無効ID、転送と確定を含む。ログは `tmp/fw-tools.log`。実機の新旧混在時の読取り、OLED目視、実更新は未確認。
- 12月27日のAtlas OLED追加と分類変更の記録は世代47・48の試験条件を再利用できるため維持。旧版の表示項目に注記した。
