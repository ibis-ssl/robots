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
| 共通の電源・キッカー | [F303_boost](https://github.com/ibis-ssl/F303_boost/tree/dev/fw_ota) | `dev/fw_ota` | `STM32CubeIDE/workspace_1.17.0/F303_boost` | [shared/power/](../shared/power/) |
| SBCとPCツール | [Orion_CM4](https://github.com/ibis-ssl/Orion_CM4/tree/feature/a7z-spi-check) | `feature/a7z-spi-check` | `Documents/Orion_CM4` | 下表のとおり |

**`robots` は公開、`4WS_G474_Controller` は非公開です。** ステアFWとGit管理外のファイルは、取り込み前に公開できる範囲を確認します。

基板ごとにFW本体、ブートローダー、ビルド手順、専用ツール、テスト、実装資料をまとめます。同じFWで動く左右の基板には一つのソースを使います。

### Orion_CM4の振り分け

| 移行する部分 | 配置先 | 内容 |
| --- | --- | --- |
| `cm4/` | [shared/sbc/](../shared/sbc/) | OrionのCM4とAtlasのRadxa ZEROで共用する通信、制御、配備処理。Cubie A7Zの個別試験用コードもここに含める |
| `host/apps/`、`host/lib/`、`host/robot-manager/` | [host/](../host/) | PCの操作・診断、FW更新、複数台への配備、Web管理画面。各フォルダ名を維持する |
| `host/atlas_sim/` | [atlas/simulation/](../atlas/simulation/) | Atlasの走行評価と実機ログによるモデル調整 |
| `SETUP.md`、`doc/` | [doc/](./)、[atlas/doc/](../atlas/doc/)、[orion/doc/](../orion/doc/) | 共通手順と機種別の手順を分ける。実機での確認結果と未解決事項は[作業ログ](work_log.md)に残す |

`cm4/bridge/cm4_sim.cpp` はSBC側の制御と一緒に扱います。[orion/simulation/](../orion/simulation/) はOrion単体の走行試験用に確保しています。

## 基板設計と機構資料

基板設計は機体に使うプロジェクトを選んで取り込みます。表中のローカル名は `Documents/KiCAD_Projects/` からの相対パスです。AtlasのMain、Sub、赤外線LED、Cubie A7Z給電基板は手元の未追跡ファイルを使う予定です。

| 移行元 | 選ぶ資料 | 配置先 |
| --- | --- | --- |
| [ChikuwaRobo/KiCAD_Projects](https://github.com/ChikuwaRobo/KiCAD_Projects) と手元のファイル | `mother_4steer_v3`、`DualDCMotorDriver_V4`、`AtlasSubBoard_V1`、`AtlasIR_LED_V1`、`CubieA7Z_Power_V1` | [atlas/hardware/](../atlas/hardware/) |
| [ibis-ssl/Mother_Orion](https://github.com/ibis-ssl/Mother_Orion) | `mother_orion_v5`。手元の `Mother_Orion-main` と重複するため一組だけ選ぶ | [orion/hardware/](../orion/hardware/) |
| `KiCAD_Projects` | `ORION_VV_driver_v3`、`Orion_sub_board` | [orion/hardware/](../orion/hardware/) |
| `KiCAD_Projects` | `ORION_boost_v3`。両機種で使う電源・キッカー基板 | [shared/hardware/](../shared/hardware/) |
| [ibis-ssl/OrionHardware](https://github.com/ibis-ssl/OrionHardware) | `STEP/` と `BOM/`。機体の世代を明記して扱う | [orion/hardware/](../orion/hardware/) |

次の点は設計データの取り込み前に確認します。

- Atlasの `MA7x2_enc_V1` とOrionの `ORION_enc_v3`、`ORION_enc_v4` は、実機のエンコーダ基板と照合して採用版を選びます。
- Orionの基板はフォルダと設計ファイルで版名が異なります。例として、`ORION_boost_v3` にあるプロジェクト名は `ORION_boost_v4` です。
- `OrionHardware` の組立STEPは2025Aと2026A、部品表は2024Bです。2026A用の部品表とAtlasの機体全体の機構資料は移行元を特定できていません。

## 別管理の範囲

- [specs](https://github.com/ibis-ssl/specs)、[crane](https://github.com/ibis-ssl/crane)、[Duck](https://github.com/ibis-ssl/Duck) は外部から参照します。各FWにある `specs/` のコピーは作りません。
- [ORION_boost_v3](https://github.com/ibis-ssl/ORION_boost_v3)、[ORION_VV_driver_v3](https://github.com/ibis-ssl/ORION_VV_driver_v3)、[Orion_sub_board](https://github.com/ibis-ssl/Orion_sub_board) の各READMEは統合先の `KiCAD_Projects` を案内しています。個別リポジトリからの二重取り込みを避けます。
- `SwerveControllerF303`、`GUI_Qt`、`Orion_can_tester`、`AutoBringupCM4` は現行のビルド、配備、診断での利用を確認できていないため、今回の対象から外します。
