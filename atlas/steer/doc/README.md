# 文書管理方針

[基板別の開発ルール](../../../doc/board_rules.md)・[記録と整理](../../../doc/work_log_rules.md)・[作業ログ](../../../doc/work_log.md)

入口は [overview.md](overview.md)、動作条件の正本は [fw_spec.md](fw_spec.md)。対象はV4のM0/M1。
現行文書は日付付き履歴の数値で上書きしない。フォルダーの名称だけで採用済み・検証済みと判断しない。

| 配置 | 役割 | 更新方法 |
|---|---|---|
| `doc/`直下の仕様 | 現行の動作・通信・構成・設定の定義 | 実装変更と同時に更新。数値の定義先を一つに決める |
| `implementation_plan.md` | 現在の課題・優先度・再開条件 | 未対応/一部実装/未検証/待ちを区別し、課題IDで管理 |
| `guides/` | 現行ツールの実行手順 | 動作条件は仕様を参照。コマンド・画面・保存先を実装と合わせる |
| `records/YYYY-MM/` | 実装・比較・検証の履歴 | 既存資料を参照する。過去の試験条件や結論を現在の値へ書き換えない |
| `design/` | 採用理由・設計案・比較 | 採用/一部採用/検討履歴を明示し、現行仕様と結び付ける |
| `validation/` | 小さい検証要約・重要な波形/ログ抜粋 | FW・測定条件・元ログ・ハッシュを残す |
| `reference/` | 他機器・モデル・補助調査 | V4の運転条件や合格根拠と区別する |
| `archive/` | 旧1ステア・初期フェーズ | 比較参考専用。運転手順として使用しない |

## 正本と参照

- 上位の意味・責務・安全・互換性は[specs](../../../specs/README.md)で管理する。AtlasのCAN ID・DLC・byte配置・周期・バス割当・キャリブレーション転送は[MainFWの接続仕様](../../main/doc/design/atlas_can.md)と[ID一覧](../../main/doc/design/atlas_can_ids.csv)を正本とする。ステアFWは同じ仕様を参照し、ID表を複製しない。電源の既存契約は[Orion CAN](../../../specs/common/orion_can.md)を維持する。
- 本FWの保護・出力条件・設定値は [FW仕様](fw_spec.md)、現在の実装wire形式と新しい共通契約への対応差は [CAN](can_protocol.md) と [RPC](dual_v4_debug_rpc.md) で記録する。
- 手順では数値を再定義しない。入力例の値は例であることを明示し、既定値・上限と混同しない。
- 未解決事項は [実装・検証計画](implementation_plan.md) が唯一の現行一覧。履歴に残る「未対応」は当時の状態。
- HTMLは[閲覧用プロトコル資料](communication_protocol.html)。現行CAN/限定RTTのMarkdownから`uv run python Script/generate_protocol_html.py`で生成する。文書検査で生成結果との一致を確認する。
- `overview.md` と `fw_spec.md` のパスは維持する。別の文書を移すときはリポジトリ全体の参照先を更新する。

## 記録に残すもの

[共通の個別ログ](../../../doc/work_log_rules.md#基板の記録)に測定条件、結果、未確認範囲を残す。過去の月別記録は参照専用。現行文書は[共通の整備ルール](../../../doc/documentation_rules.md)と上の分類に従う。

生ログは既存の場所を保持し、[証拠の保管方針](validation/README.md)に従う。
大きい生ログの全量をMarkdownへ複製せず、主要な抜粋・要約と元ファイルの対応を残す。

## 更新の確認

ロボットのリポジトリ内の `atlas/steer/` から実行する。

```powershell
uv run python Script/check_docs.py
```

現行文書・記録・READMEのローカルリンク、主要なプロトコル値、生成HTMLを検査する。
[標準の初期校正](fw_spec.md#標準の初期校正)の表は、[FWの電流指定・Duty](../Core/Dual/dual_atlas.c)と[過電流判定](../Core/Dual/dual_debug_control.c)に照合する。電流指定とDutyは[PC側の定数](../Tool/dual_debug/atlas_protocol.py)とも比べる。定義の形式を変えた場合は[検査処理](../Script/check_docs.py)も確認する。
旧構成の`archive/`本文とローカル実測ログの有無は、現行文書の受入条件にしない。
コード・通信契約を変更した場合は、この検査だけでなく該当するホスト/実機検証も行う。
