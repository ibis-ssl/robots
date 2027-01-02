# Atlas・OrionのMain、ステア、BLDC、Sub、Powerの文書を点検し、specsの上流確認を追加

- 作業日　2027-01-02
- セットアップ　robots `3d32bab`、specs `8a43e00`、Windows、Python 3.13.5、PowerShell 7.7、Arm GNU 14.3.1、STM32CubeIDE 2.1.1のmake、CMake、Ninja、Clang、VS 2022。PC上で検証。実機への接続・書き込みなし。

[作業ログ一覧](../../work_log.md)・[文書の整備ルール](../../documentation_rules.md)・[specsの取得と照合](../../git_rules.md#specsの取得と照合)

## 点検範囲と変更

8基板配下の現行Markdown 95件を検索対象とし、基板間通信、設定値、ビルド、書き込み、試験の説明を中心にコード・スクリプト・記録を照合した。履歴、個別の測定記録、外部ライブラリは現行手順の集計から除いた。機体のFW、VERSION、通信契約は変更していない。

| 対象と版 | 不整合・重複と修正先 |
| --- | --- |
| Atlas Main 56 | [現行の構成](../../../atlas/main/doc/overview.md)はA7Z、J15、SPI2。旧SBCの記載・信号名と運用経路を区別。実装済みのモジュールと将来の層を分離 |
| Atlas ステア 13 | [CANの説明](../../../atlas/main/doc/design/atlas_can.md)で0x510/0x512の通知間隔約199 msとMain側のタイムアウト1秒を区別。ブート時の2軸の出力状態を訂正し、通信HTMLを再生成 |
| Atlas Sub 1 | [更新手順](../../../atlas/sub/doc/can-update.md)から旧ビルドの空き1,624 Bを外し、生成時の値を確認する手順に変更。CAN表はMain側を参照 |
| Orion Main 6 | [ビルドと書き込み](../../../orion/main/doc/overview.md)を分離。通常版と7番専用の距離換算、Sub受信、ST-Link接続の作用を区別 |
| Orion BLDC 1 | [開発手順](../../../orion/bldc/doc/overview.md)で未同梱タスクへの依存を除き、更新用成果物の生成と送信周期の説明を修正 |
| Orion Sub 2 | [初期設定](../../../orion/sub/README.md)に解析用の構成例を追加。リンカの指定とCANの通知条件を訂正 |
| Atlas Power 2、Orion Power 2 | 両者のCoreに差がないことを確認。[共通の手順と仕様](../../power/README.md)に一本化し、各機種からリンク。対象機種名と旧Main版への固定を修正。Powerの生カウントと各Mainの距離換算を分離 |

## 仕様の確認

上流確認を基板開発・基板文書点検・機器間通信変更の着手手順に加えた。`python tools/check_development_docs.py --check-specs` で採用版、インデックス、手元、上流mainがすべて `8a43e00` で一致。別の一時Git環境でも、一致・上流のみ1件追加・未コミットの編集を試し、更新通知やエラー時に採用版・手元の編集を維持した。

[共通の0x240](../../../specs/common/orion_can.md#テレメトリー)は検出2個と記載。Orion Subは検出有無と位置コードを送り、Mainは帰還byte 17・18へ転送する。第2バイトだけで検出を判定できない。Mainのキック判定は先頭バイトを使う。当初は仕様差と考えたが、同日の設計者の説明とSubの点灯・ADC処理から、受光素子1個とLED 2個で接触具合を判別し、機体では1つの検出として扱うことを確認した。[ボール検出と位置の扱い](../../../orion/main/doc/specs.md#ボール検出と位置の扱い)に反映。通信契約とspecsの参照に変更はない。

## 確認結果

既存の生成物を使わず一時クローンの各基板ディレクトリで次を実行し、全8基板のビルドに成功した。

| 対象 | 実行したコマンド |
| --- | --- |
| Atlas Main | `pwsh -NoProfile -File Script/build_atlas.ps1` |
| Atlas ステア | `pwsh -NoProfile -File Script/build.ps1 -Configuration Release` |
| Atlas Sub | `python Script/build_can.py` |
| Orion Main | `pwsh -NoProfile -File Script/build_slot_b.ps1 -Configuration Debug` |
| Orion BLDC、Orion Sub、両Power | 各基板で `pwsh -NoProfile -File Script/build_application.ps1 -Configuration Debug` |

- Atlas Subの通常版はアプリ21,556 B、8 B境界で21,560 B、空き968 B。ブート6,312 B。今回の生成物に限る。
- [Atlas Main](../../../atlas/main/Script/test_drivers.py)の模擬試験、[Atlas Sub](../../../atlas/sub/Script/test.ps1)のCAN試験、Orion BLDCの `python -m unittest tools.orion_can.test_driver`、両Powerの `python sim/test_bus_off.py` が成功。
- Orionの解析用DBを一時環境で再生成。MainはDebug/Release各60件、Subは42/38件、BLDCはDebug 53件。Subは初期設定に `compilerPath` がないと失敗するため設定例に含めた。エディター画面と実機の通信は未確認。
- `python -m unittest tools.test_check_development_docs`、共通の文書検査、ステア専用検査を実施。通常の文書検査はオフラインでも使える。

## 記録の整理

[開発ルール](2027-01-02-development-docs.md)、[BLDCビルド](2026-10-10-orion-bldc-build.md)、[Atlas Sub](2026-12-27-atlas-sub-can-retry.md)、[Orion Sub](2026-12-28-orion-sub-can.md)、[マウスFW](2026-12-28-mouse-fw.md)、[Atlas実測](2027-01-02-atlas00-mouse-validation.md)、[ステア校正](2027-01-02-atlas-original-homing.md)を見直した。対象版の測定値・試験条件・変更理由を比較に使うため保管への移動はない。
