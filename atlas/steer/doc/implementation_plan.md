# 実装・検証計画 — 次回の作業一覧

**現行の未解決事項はこの文書だけで管理する。** 更新日：2027-01-02。
動作条件の正本は [FW仕様](fw_spec.md)。履歴記録の「未実施」は当時の状態であり、この一覧に自動で追加しない。

## 次に取り組む課題

ブートのCAN応答再投入を実機で確認する。各基板にST-Linkでブートを導入し、C610の帰還がある状態でMainの消去・確定要求と応答を記録する。

0番機で両ステア更新後にMain世代24の再起動10回で周辺起動成功を確認した。次回はRESET要求と[成功応答](can_protocol.md#帰還)をCAN1・CAN2で採取し、応答欠落と再起動後のFaultを区別する。

0番機で[温度・電圧の帰還](can_protocol.md#帰還)と実測電圧を比較し、S0・S1の表示と配線の対応を確認する。

| ID・優先度 | 状態 | 課題 | 再開条件・完了の確認 |
|---|---|---|---|
| CUR-01 高 | 未検証 | 電流換算・低設定時の制限精度 | 平均取得版FWで外部電流プローブとGUIを比較し、IN/OUT/IPROPIと巻線電流を照合する。平均/ピーク/RMSを区別。[観測と考察](records/2026-11/dual_v4_current_limit_rl_analysis_20261114.md) |
| LOG-01 中 | 一部実装 | 初回FaultのGUIログ統合 | RAM退避とUART出力は完了。RPC読出し・GUI自動受信・ZIP同梱を実装し、異常検出からリセット前後まで突合できること。[現状](guides/logging.md) |
| LOG-02 中 | 未対応 | 事象選択・後続10秒を含むZIP | 専用の事象履歴/選択UIと、自動収集完了後のZIPを用意する。現状は要求時点までのセッション全体を書き出す |
| LOG-03 中 | 未検証 | 長時間ログ・低速ディスク・大容量 | 保存障害中の停止/PING、欠損表示、RAM使用量、ZIP作成と容量整理を測定。2 GiBを厳密な総容量上限としない |
| MOT-04 高 | [v13の初期校正](../../../doc/work_log/active/2027-01-02-atlas-original-homing.md)・[指定1.5 A・保護1.8 A](../../../doc/work_log/active/2027-01-02-atlas-homing-trip1800.md)・[初回FaultとADC](../../../doc/work_log/active/2027-01-02-atlas-fault-adc.md)・[1.8 A接地試験](../../../doc/work_log/active/2027-01-02-atlas-seek1800.md)・[停止確認と中立の位置制御](../../../doc/work_log/active/2027-01-02-atlas-stop-center.md)・[校正停止と再始動の切り分け](../../../doc/work_log/active/2027-01-02-atlas-seek-isolation.md)・[接地再現性と端への進入速度](../../../doc/work_log/active/2027-01-02-atlas-seek-repeat.md)・[1.5 A固定試験](../../../doc/work_log/active/2027-01-02-atlas-seek-fixed-limit.md)・[両方向の途中停止対策](../../../doc/work_log/active/2027-01-02-atlas-both-ends.md)・[G1の角度別負荷](../../../doc/work_log/active/2027-01-02-atlas-g1-stall.md)・[再探索時の累積上限](../../../doc/work_log/active/2027-01-02-atlas-reseek-travel.md)・[始動補助と再探索](../../../doc/work_log/active/2027-01-02-atlas-reseek.md)・[速度制御の試験版](../../../doc/work_log/active/2027-01-02-atlas-seek.md)・[受動観測](../../../doc/work_log/active/2027-01-02-atlas00-steer-load.md) | 接地校正の再現性と機械端の負荷 | v13は一定Dutyの端探索・通常の中立制御、指定1.5 A・保護1.8 A。無駆動試験済み。実機では浮上時の端への進入速度と停止、電流の実測照合を先に確認する。v12での接地成功は別方式の1回。機体・床面・初期角を変え、摩擦による誤検出、原点再現性と端の荷重を確認する。[外乱推定の検討履歴](design/ground_homing_observer.md) |
| MOT-01 中 | 機能確認済み・精度未検証 | 両軸角度精度 | 1基板M0/M1の端探索・中立・5°指令・同時Duty駆動は確認済み。誤差・再現性・バックラッシュ・整定時間の合格基準を決め、測定する |
| CAN-01 中 | 温度再送の上限と待ち時間をホスト確認済み | 混在CAN・設定保存・更新との組合せ | ID重複・帯域・最悪遅延を測定し、停止・再接続・設定保持を組み合わせて確認 |
| CAN-02 高 | 2基板実機確認済み・Main結合未検証 | Atlas CANとFlash board_id | 同じバスで2基板の指令/帰還分離・共通FAULT伝播を確認。Main/C610/電源混在の帯域、旧ブートとの実機更新互換を確認する |
| DBG-02 中 | 実装・1基板実機確認済み、仕様残 | 限定RTTとPCの通常CAN制御化 | 通常CAN制御・限定RTT・個体設定・両軸駆動/LUT読出しを確認。キャリブレーション有効期間・温度閾値・全体エラーコードのMainとの結合確認は未定 |
| GUI-02 中 | 2基板実機確認済み・実更新未検証 | 2基板4軸のGUI/CLI | 同時接続・片側切断・全停止を確認。実際のFW書込み要求で2基板が接続を解放することを確認する |
| MOT-03 中 | 角度制御中の反映と停止後の保存を実機確認 | ステア制御設定の調整 | 旧設定移行と、ID 0 M0の角度制御中に4軸へ反映し停止後に保存できることを確認した。物理電源再投入、4軸同時駆動時の通信遅延とゲイン変更後の応答評価を残す。[実機記録](records/2026-11/steering_gain_live_20261119.md) |
| MOT-02 高 | ID 0両軸初期化成功・再現条件未確定 | 2台目ステアの探索幅 | 過去にID 0 M0がerror 4。最新試験では両軸とも初期化完了。再発時に端位置、機械抵抗、AB換算を切り分ける。[実機記録](records/2026-11/atlas_two_boards_20261118.md) |
| DRV-01 高 | 実装済み・g1無回転 | C610速度制御の4輪動作 | 4台の帰還と電流指令を確認。基板ID 0側のC610 ID 2だけ速度がほぼ0 rps。実機の機構とC610/M2006の状態を切り分け、4輪の速度追従を確認する。[実機記録](records/2026-11/c610_gui_speed_20261119.md) |
| DRV-02 高 | 遅延を実機計測・発生箇所の切り分け中 | GUI運転時のC610通信周期 | GUI使用時の一部に50 ms以上の帰還間隔。GUIなしでは0 A送信が約100 Hzで安定。PC側の処理ごとの待ち時間を測り、100 Hz送信と50 ms以内の帰還処理を確認する。[計測記録](records/2026-11/c610_can_timing_20261120.md) |
| THM-01 中 | 換算実装済み・実機未確認 | 温度保護・負荷耐久 | J4/J10の温度と基準温度計を比較し、断線・短絡時の無効表示を確認する。許容温度を決めてから、保護実装・長時間負荷試験を行う |

状態は「未対応」「一部実装」「未検証」「機構/仕様/他課題待ち」を区別する。
解決した行は根拠記録へのリンク付きで下の完了範囲へ移し、古い作業記録は書き換えない。

## 成立済みの範囲

2026-11-18：PCを通常CANへ移行し、1基板のM0/M1初期化・5°指令・同時Duty・通信途絶停止/復帰・GUI・RTT LUTを実機確認。[記録](records/2026-11/atlas_pc_live_20261118.md)。MEC-01はユーザーから両軸駆動可能との回答を得て解除した。極性不一致は個体設定を修正し、探索幅の検査は維持した。

2026-11-18：旧RTT駆動経路と100 msのRTT生存通知依存を廃止。CAN/限定RTTのHTMLはMarkdownから生成し検査する。新FWの検証は[Atlas実装記録](records/2026-11/atlas_can_fw_20261118.md)を参照。

| 内容 | 根拠 |
|---|---|
| シリアル省略での初回Flash、未書込128 KiB基板の配置・起動設定 | [初回導入の実機確認](records/2026-11/initial_flash_20261118.md)。モーター駆動なし |
| 2 kHz独立2軸制御、設定V3・設定保持更新 | [アーキテクチャ](architecture.md)、[開発・更新](guides/development.md) |
| 実機GUI、約10 Hz、Duty/角度切替、共通Duty上限 | [GUI統合](records/2026-11/dual_v4_dense_gui_live_20261114.md)、[共通上限](records/2026-11/dual_v4_shared_duty_limit_20261114.md) |
| 各操作の電流設定初期値1 A・上限2 A、AI限定30秒待ち | [電流設定変更](records/2026-11/dual_v4_current_limit_2a_20261114.md)、[冷却のホスト移管](records/2026-11/dual_v4_host_cooldown_20261114.md) |
| PWM同期の平均電流取得 | [平均電流検証](records/2026-11/dual_v4_average_current_validation_20261114.md)。外部測定との照合はCUR-01 |
| FaultのGUI表示、MCUリセットのみで解除 | [異常復帰](records/2026-11/dual_v4_fault_reset_20261114.md) |
| 共通永続ログ、ZIP/CSV/HTML、欠損・不完全終了の検出 | [実装確認](records/2026-11/dual_v4_debug_logging_validation.md)、[区切りレビュー](records/2026-11/dual_v4_checkpoint_20261114.md) |
| UART初回Fault退避とSPI競合修正 | [UART診断](records/2026-11/dual_v4_uart_fault_diagnostics_20261114.md)、[SPI修正](records/2026-11/dual_v4_spi_wait_fix_20261114.md) |

両軸の同時Duty駆動まで実機確認済み。短時間の機能確認であり、精度・熱・耐久の合格ではない。

## 作業を再開する順序

1. [入口](overview.md)・[FW仕様](fw_spec.md)と `git status` を確認し、対象の課題IDを選ぶ。
2. 関連する記録と最新のコードを読む。過去の数値を現在の設定へそのまま適用しない。
3. 実機確認では対象FW、構成、軸、設定、観測方法、ログ保存先、終了条件を記録する。
4. AIの駆動試験は `--automatic-test` または `LiveBackend(..., automatic_test=True)` を使用する。
5. 結果を `records/YYYY-MM/` に追加し、現行仕様とこの一覧を更新してコミットする。
