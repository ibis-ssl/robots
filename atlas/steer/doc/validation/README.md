# 検証根拠の保管

ここは小さい検証要約・重要なログ抜粋をGitで保管する場所。試験全体の説明は [履歴記録](../records/README.md) に置く。

- [2027-01-02 Atlas 0番の初回FaultとADC](20270102_atlas00_fault_adc.json)に両基板の生記録、直前と停止判定時の電流、監視結果と原本ハッシュを収録。[G0の電流](20270102_atlas00_fault_adc.png)・[試験](../../../../doc/work_log/active/2027-01-02-atlas-fault-adc.md)。
- [2027-01-02 Atlas 0番の固定1.8 A試験](20270102_atlas00_seek1800.json)に電流設定段、観測ピーク、送信確認と原本ハッシュを収録。[角度と電流](20270102_atlas00_seek1800.png)・[評価](../../../../doc/work_log/active/2027-01-02-atlas-seek1800.md)。
- [2027-01-02 Atlas 0番の整定境界修正](20270102_atlas00_stop_center_v9.json)にv9の両試行、停止診断、原本ハッシュを収録。[2回目の軌跡](20270102_atlas00_stop_center_v9.png)・[評価](../../../../doc/work_log/active/2027-01-02-atlas-stop-center.md)。
- [2027-01-02 Atlas 0番の停止送信確認と中立復帰](20270102_atlas00_stop_center.json)にv8の軸別計測値、再送回数と原本ハッシュを収録。[軌跡](20270102_atlas00_stop_center.png)・[評価](../../../../doc/work_log/active/2027-01-02-atlas-stop-center.md)。
- [2027-01-02 Atlas 0番の校正停止と再始動](20270102_atlas00_seek_isolation.json)にMainの保持値、無駆動時のCAN送信状態、原本ハッシュを収録。[切り分けと中立復帰の比較](../../../../doc/work_log/active/2027-01-02-atlas-seek-isolation.md)。
- [2027-01-02 Atlas 0番の接地校正の再現性](20270102_atlas00_seek_repeat.json)に端の進入速度、停止付近の観測、再始動の模擬結果と原本ハッシュを収録。[比較図](20270102_atlas00_seek_repeat.png)・[評価](../../../../doc/work_log/active/2027-01-02-atlas-seek-repeat.md)。
- [2027-01-02 Atlas 0番の電流上限1.5 A固定試験](20270102_atlas00_seek_fixed_limit.json)に各相の計測値・監視結果・原本ハッシュを収録。[軌跡](20270102_atlas00_seek_fixed_limit.png)・[接地試験](../../../../doc/work_log/active/2027-01-02-atlas-seek-fixed-limit.md)。
- [2027-01-02 Atlas 0番の両方向の再探索と中立復帰](20270102_atlas00_both_ends.json)に各相の計測値・監視結果・原本ハッシュを収録。[比較図](20270102_atlas00_both_ends.png)・[接地試験](../../../../doc/work_log/active/2027-01-02-atlas-both-ends.md)。
- [2027-01-02 Atlas 0番のG1の角度別負荷](20270102_atlas00_g1_stall.json)に浮上・接地の集計と原本ハッシュを収録。[比較図](20270102_atlas00_g1_stall.png)・[原因調査](../../../../doc/work_log/active/2027-01-02-atlas-g1-stall.md)。
- [2027-01-02 Atlas 0番の再探索時の累積上限](20270102_atlas00_reseek_travel.json)に軸別の実測値と原本ハッシュを収録。[接地試験](../../../../doc/work_log/active/2027-01-02-atlas-reseek-travel.md)。
- [2027-01-02 Atlas 0番の始動補助と再探索](20270102_atlas00_reseek.json)に各相の計測値と原本ハッシュを収録。[接地試験](../../../../doc/work_log/active/2027-01-02-atlas-reseek.md)。
- [2027-01-02 Atlas 0番の初期校正](20270102_atlas00_seek.json)に試験版の条件・計測値・原本ハッシュを収録。[実機試験](../../../../doc/work_log/active/2027-01-02-atlas-seek.md)。
- [2027-01-02 Atlas 0番の受動負荷観測](20270102_atlas00_load.json)に各試験の原本ハッシュと角度区間別の集計を収録。[計測条件と評価](../../../../doc/work_log/active/2027-01-02-atlas00-steer-load.md)。
- [2026-11-14区切りサマリー](20261114_checkpoint.json)：SPI修正前後、初回Fault行、故障注入、M0短時間駆動、元ログのSHA256。
- [記録本文](../records/2026-11/dual_v4_checkpoint_20261114.md)：当時の確認範囲。

大きい生ログは既存の場所から無断で移動・削除しない。要約は生ログ全量の代わりにはならない。

| データ | 場所・扱い |
|---|---|
| 通常のPC永続ログ | `%LOCALAPPDATA%/dual-debug/logs/`。再現時に明示した `--log-dir` があればそちら |
| UART別受信 | 採取時の指定先。推奨は `Tool/log/uart/` |
| 設定・書込みバックアップ | `Script/log/flash_backup/`。元の個体・更新との対応を維持 |
| 使い捨ての実機検証ログ・スクリプト | `build/` 等。清掃前に必要な生データを別保管する |
| Gitで残す要約 | `validation/`。記録日、対象、FW、構成、条件、元ファイル名/保存先、ハッシュ、結果・限界を記載 |

外部保管へ移す場合は、履歴記録に保管先と元ファイルとの対応を追記する。
元ファイルが既にない場合は、その事実を明示し、要約だけで完全な再解析ができるとは扱わない。
機器のUID等を外部共有する際は必要な範囲へ絞る。
