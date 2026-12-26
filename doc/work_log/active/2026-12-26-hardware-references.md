# AtlasとOrionの基板プロジェクトの参照先を整備

- 作業日　2026-12-26
- セットアップ　Windows開発PC、KiCad 10.0、robots `3230c8e`、KiCAD_Projects `3bfe141` の作業ツリー。実機・FW・設計元は変更なし。

[作業ログ一覧](../../work_log.md)

## 作業記録

同日追記　Windows開発PCでAtlasHardwareの参照対象を9件から7件に絞った（`91b065a` → `c1c56d1`）。配線用の `A30_wire` とアルミ基板を機械部品として使う `MOTOR_MOUNT_BOARD` は今後もコピーしない。残る7件とREADMEのリンクを照合した。設計元とOrionHardwareに変更はない。以下の件数は初回コピー時の検証記録として残す。

AtlasHardware（`bac3789`）に9件、OrionHardware（`fe45420`）に5件の参照用KiCadプロジェクトを配置した。共通電源を両方に収録し、既存の機構STEPとBOMを保持した。基板の設計・修正はKiCAD_Projectsで行う。コピー元の対応表は各HardwareのREADMEに記載した。

Atlas MainはGit管理外のローカル版、OrionのMT6835基板は未コミットのプロジェクト設定を含む。両Mainの参照する `crow_imu.step` は設計元にないため未収録。

コピーした300ファイルを設計元とバイト単位で照合した。全14件でKiCad CLIによる回路図PDFと基板SVGの一時出力に成功した。3D表示と製造検証は未実施。既存のエンコーダー確定記録と移行元記録は引き続き有効で、保管先の変更はない。
