# 運用上の判断事項

| 決めること | 現在の扱い | 判断に必要な確認 |
| --- | --- | --- |
| Orionのエンコーダー基板の版をどれにするか | 資料は保留しています。 | v3とv4のどちらかを現物で照合します。 |
| robot-managerの運用 | craneのWebデバッガーにも管理機能があり、単独版の公開は移していません。 | [機体管理の対応範囲](#機体管理の対応範囲)を確認し、単独版を残すか決めます。 |
| 旧リポジトリの開発をいつ終了するか | 移行元のREADMEからrobotsへ案内しています。 | 並行開発で発生した差分を確認し、旧側の書き込み停止日を決めます。 |

共通仕様の更新はrobots側の配置確認後に別作業で進めます。

## 機体管理の対応範囲

[単独版](../host/robot-manager/server.py)と[crane内蔵版](https://github.com/ibis-ssl/crane/blob/8c3f7e61d/crane_web_debugger/web_server/robot_manager.py)は各機体のTCP 8000に `GET /status`、`POST /start`、`POST /stop` を送ります。craneでは `./scripts/docker-dev.sh --robot-manager` で有効にできます。

- Orionの[起動API](../cm4/lancher.py)には3つの経路があります。ただし、状態応答は `running` の真偽値で、両管理画面のサーバーは `status` がない場合に `Running` を返します。停止状態の確認には [fleet](fleet.md) を使います。APIが調べるのは指令プロセスの有無だけです。
- Atlasの[起動設定](../cm4/deploy/systemd/atlas-spi.service)ではHTTP制御APIが起動されません。SSHで `systemctl is-active atlas-spi.service` を確認します。
- [共通仕様の制御対象](../specs/common/system_overview.md#機体番号とネットワーク)は0～10番です。両管理画面の既定の走査台数は13台です。対象を合わせるには管理サーバーの環境変数を `NUM_ROBOTS=11` にします。

2種類の管理画面を並行して修正する負担を避けるため、crane内蔵版を優先する案を推奨します。停止表示を修正し、Atlasでは非対応の操作を無効にしてから運用します。画面の停止操作はプロセスの終了要求です。機体の停止確認には使えません。
