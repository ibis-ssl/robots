# 移行対象と配置先

## FW、SBC、PCツール

移行元はGitHubのブランチと、開発PCで使っているフォルダで示します。パスはユーザーのホームフォルダを基準にしています。

| 用途 | 移行元 | ブランチ | 手元のフォルダ | 配置先 |
| --- | --- | --- | --- | --- |
| Atlas Main | [4WS_MainFW](https://github.com/ibis-ssl/4WS_MainFW/tree/feature/a7z-spi-check) | `feature/a7z-spi-check` | `Documents/CubeProjects/4WS_MainFW` | [atlas/main/](../atlas/main/) |
| Atlas ステア2枚 | [4WS_G474_Controller](https://github.com/ibis-ssl/4WS_G474_Controller/tree/dev/dual_board) | `dev/dual_board` | `Documents/CubeProjects/G474_SWCLDvier` | [atlas/steer/](../atlas/steer/) |
| Atlas Sub | `AtlasSubBoard_V1`（Git管理外） | — | `STM32CubeIDE/workspace_1.17.0/AtlasSubBoard_V1` | [atlas/sub/](../atlas/sub/) |
| Orion Main | [G474_Orion_main](https://github.com/ibis-ssl/G474_Orion_main) | `main` | `Documents/CubeProjects/G474_Orion_main` | [orion/main/](../orion/main/) |
| Orion 左右BLDC | [Orion_F303_BLDC](https://github.com/ibis-ssl/Orion_F303_BLDC/tree/dev/fw_ota) | `dev/fw_ota` | `STM32CubeIDE/workspace_1.17.0/Orion_F303_BLDC` | [orion/bldc/](../orion/bldc/) |
| Orion Sub | [Orion_F303_sub](https://github.com/ibis-ssl/Orion_F303_sub/tree/dev/fw_ota) | `dev/fw_ota` | `STM32CubeIDE/workspace_1.17.0/Orion_F303_sub` | [orion/sub/](../orion/sub/) |
| Atlas・Orionの電源・キッカー | [F303_boost](https://github.com/ibis-ssl/F303_boost/tree/dev/fw_ota) | `dev/fw_ota` | `STM32CubeIDE/workspace_1.17.0/F303_boost` | [atlas/power/](../atlas/power/)、[orion/power/](../orion/power/) |
| SBCとPCツール | [Orion_CM4](https://github.com/ibis-ssl/Orion_CM4/tree/feature/a7z-spi-check) | `feature/a7z-spi-check` | `Documents/Orion_CM4` | [処理別の移行先](#orion_cm4の振り分け) |

移行するFWは `robots` で公開します。基板ごとにFW本体、ブートローダー、ビルド手順、専用ツール、テスト、実装資料をまとめます。同じFWで動く左右の基板には一つのソースを使います。

電源・キッカーは両機種とも同じ基板とFWを使っています。機種ごとに管理し、[開発ルール](../AGENTS.md)に従って共通の修正を両方に反映します。

### Orion_CM4の振り分け

[SBCの図解資料（PDF）](sbc_layers.pdf)の1・2ページは現行実装、3ページは配置案です。

| 移行する部分 | 配置先と扱い |
| --- | --- |
| `cm4/bridge/`、`cm4/control/`、`cm4/camera/` | [指令・帰還と機種別制御の分割案](sbc_layers.md)を参照。`shared/sbc/` は仮の空フォルダで、移行先は未決定 |
| `cm4/firmware/`、`cm4/deploy/`、`cm4/hardware/`、起動・ビルドスクリプト | 機種共通の処理と、接続方法・起動手順・更新対象に依存する処理を分けて検討する |
| `host/apps/`、`host/lib/`、`host/robot-manager/` | [host/](../host/) に各フォルダ名を維持して置く |
| `host/atlas_sim/`、`cm4/bridge/cm4_sim.cpp` | [atlas/simulation/](../atlas/simulation/) にAtlasの走行評価、[orion/simulation/](../orion/simulation/) にOrionのシミュレータ用プロセスを置く案。制御器は各実機と共用する |
| `SETUP.md`、`doc/` | [doc/](./)、[atlas/doc/](../atlas/doc/)、[orion/doc/](../orion/doc/) に共通手順と機種別手順を分け、確認結果と未解決事項は[作業ログ](work_log.md)に残す |

## 基板の参照資料

各基板の**回路図、基板外観を確認できるデータ、設計仕様**を、機種と基板の版が分かる形で置きます。回路図はPDF、外観は表裏の画像や部品配置図など、開発中にすぐ参照できる形式を想定しています。

| 置き場所 | 対象 |
| --- | --- |
| [atlas/hardware/](../atlas/hardware/) | 4WS Main、ステア、Sub、センサー、SBC給電基板 |
| [orion/hardware/](../orion/hardware/) | Orion Main、BLDC、Sub、センサー |
| [atlas/hardware/power/](../atlas/hardware/power/) | Atlasの電源・キッカー基板 |
| [orion/hardware/power/](../orion/hardware/power/) | Orionの電源・キッカー基板 |

KiCadの設計プロジェクトと製造用データは移行対象外です。基板設計用の `KiCAD_Projects` や `Mother_Orion`、データ公開用の `OrionHardware` は開発用リポジトリに取り込みません。

## 共通仕様と外部リポジトリ

- [specs/](../specs) はルートに一つだけ置きます。通信パケット、単位、機器間の責務、停止条件はここから参照します。各FWにある `specs/` は移行対象から外します。
- [crane](https://github.com/ibis-ssl/crane) と [Duck](https://github.com/ibis-ssl/Duck) は引き続き別リポジトリで開発します。
- `SwerveControllerF303`、`GUI_Qt`、`Orion_can_tester`、`AutoBringupCM4` は現行のビルド、配備、診断での利用を確認できていないため、今回の対象から外します。
