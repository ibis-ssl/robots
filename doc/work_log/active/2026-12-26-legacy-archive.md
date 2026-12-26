# 旧リポジトリの開発終了とOrionのエンコーダー基板の確定

- 作業日　2026-12-26
- セットアップ　Windows開発PC、robots `fbb66cb`、specs `e488e3e`、Git、GitHub API、KiCad 10.0。実機・FWの変更なし。

[作業ログ一覧](../../work_log.md)

## 作業記録

[移行元一覧](../archive/2026-12-26-import.md)のGitHubリポジトリ7件をアーカイブし、全件で `archived=true` を確認した。開発PCでは以下の場所にフォルダごと移動した。パスはホームからの相対パス。

| 保管場所 | フォルダ |
| --- | --- |
| `Documents/archive/` | Orion_CM4、Orion_CM4_unwind |
| `Documents/CubeProjects/archive/` | 4WS_MainFW、G474_Orion_main、G474_SWCLDvier |
| `STM32CubeIDE/workspace_1.17.0/archive/` | Orion_F303_BLDC、Orion_F303_sub、F303_boost、AtlasSubBoard_V1、G474_Orion_main、SwerveDC_test |

AtlasSubBoard_V1はGit管理外。G474_Orion_mainは両方のクローンを保持した。Orion_CM4の作業ツリーの参照を修復し、Gitの状態とサブモジュールを確認した。Orion_F303_BLDCの試験用クローンSwerveDC_testは未コミットの `Core/Src/motor_control.c` を保持し、移動前後のSHA-256が一致した。

### 保管時点で未反映だったAtlasの差分

2026-12-27に[両方の変更を取り込んだ](2026-12-27-atlas-can-retry.md)。以下は保管時点の記録。

移行基準と旧作業ブランチを比較した。ステア更新時のCAN送信に関する[Mainの変更 d4df22d](https://github.com/ibis-ssl/4WS_MainFW/commit/d4df22d)と[ステアのブートローダーの変更 cfa65bc](https://github.com/ibis-ssl/4WS_G474_Controller/commit/cfa65bc)はrobotsに未反映。取り込みの判断と実機試験は今回行っていない。

### Orionのエンコーダー

使用基板をV4・MT6835と確定した。ORION_enc_v4の回路図シンボルと基板の表記を照合し、[回路図と表裏の外観図](../../../orion/hardware/README.md)を出力した。PDFの文字抽出とSVGの読み込みを確認した。現行ログでエンコーダー基板に言及するAtlasのSPI記録は別機種のため保管への移動は不要。移行元の記録は保管済み。
