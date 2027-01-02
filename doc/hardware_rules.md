# ハードウェア設計と物理配置の検討

[開発の進め方](development.md)・[機体と基板の構成](overview.md#機種ごとの実装)・[運用上の判断事項](decisions.md)

## 参照先と編集先

| 作業 | 使用する資料・リポジトリ |
| --- | --- |
| 既存の回路、外形、端子を確認する | robots内の[Atlas基板資料](../atlas/hardware/README.md)・[Orion基板資料](../orion/hardware/README.md) |
| 詳細な機構・基板モデルを参照する | [AtlasHardware](https://github.com/ibis-ssl/AtlasHardware)・[OrionHardware](https://github.com/ibis-ssl/OrionHardware)。両リポジトリは参照専用 |
| 回路図やPCBを設計・修正する | [KiCAD_Projects](https://github.com/ChikuwaRobo/KiCAD_Projects) で編集する。参照用のコピーを編集しない |
| MCUのコード、設定、ビルド、試験を変更する | robotsの[基板FWの開発・検証ルール](board_rules.md)。物理配置も変える場合は両方を適用する |

## 配置検討の表示ルール

**Atlas・OrionのHW設計で、実物の位置・向き・取り回しを提案、比較、変更するたびに、各案を回転・拡大できる簡易ビューワで示す。** 取付位置や干渉、可動範囲、部品間の隙間を評価する検討も含む。案が一つでも適用する。

| 適用する | この表示ルールの対象外 |
| --- | --- |
| カメラの取付角を変える、基板・コネクタや部品を移す、配線と天板の干渉を比較する | GUIの部品配置、文書・ファイルの構成、Flashの割り当て、通信パケットのバイト配置 |
| 機体上のセンサー取付位置を再設計する | 既存CADから寸法を読み取るだけの作業、FWの換算値変更、物理配置を伴わない回路の接続変更 |

ビューワには部品名・縮尺、視点と部品表示の切り替えを用意する。機体の前後、固定部品、動かした部品、配線、外装の位置関係が分かるようにする。干渉している箇所と、干渉していない箇所の最小隙間を分け、必要な変更と未検証の条件を示す。

検討条件、参照した機体やモデルの版、結果とビューワの参照先を[個別ログ](work_log_rules.md)に残す。[Atlasのカメラ検討](../atlas/doc/camera_study/README.md)は機種固有の事例として参照する。
