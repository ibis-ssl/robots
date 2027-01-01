# MCUファームウェア更新

## FWバージョンの更新

1. アプリFWの変更を確定する単位で、対象基板直下の `VERSION` を1増やしてから配布用にビルドする。ファイルは十進整数1～65535の1行。ビルド自体は番号を変更しない。試行中の再ビルド、同じ成果物の再配布、文書だけの変更では増やさない。上限では折り返さず形式を見直す。
2. 連番は機種・基板種別ごとに管理する。同じ変更を両機種に入れたら各対象を更新する。Main A/B、同一FWを使う左右BLDCやステア2枚はそれぞれ1つの版を共有する。A/Bの起動世代は機体ごとにブートが管理する。
3. 変更とVERSIONを同じコミットに含め、作業ログに対象・日付・版・CRC32C・試験結果を記録する。履歴は例として `git log -p -- atlas/main/VERSION` で追える。日付と版が同じ再ビルドでもCRCが変わり得るため、A/Bは同時に作った組を保管し、復旧には元の成果物を使う。

| 機種 | 版の管理ファイル |
| --- | --- |
| Orion | [Main](../orion/main/VERSION)・[BLDC](../orion/bldc/VERSION)・[Sub](../orion/sub/VERSION)・[Power](../orion/power/VERSION) |
| Atlas | [Main](../atlas/main/VERSION)・[Steer](../atlas/steer/VERSION)・[Sub](../atlas/sub/VERSION)・[Power](../atlas/power/VERSION) |

[共通仕様](../specs/common/firmware_update.md#アプリのビルド識別子)に従い、[共通の生成処理](../cm4/firmware/fw_identity.py)で日本時間のビルド日と連番を32ビットIDにまとめる。各基板をrobotsのディレクトリ構成でビルドする。旧Unix秒の画面表示は日付と `legacy`（OLEDでは版欄が `--`）。ID全体が0なら版不明。新形式の版0は無効。イメージごとの更新用CRC32Cを照合し、番号の大小だけでは更新しない。

OrionはCM4の `fw_version_reader.py` と `mcu_update.py`、AtlasはPC経由のA7Z照会と[MainのOLED](../atlas/main/doc/design/local_modes_oled.md)で確認する。CM4のツールを手動配備するときは `cm4/firmware/fw_identity.py` も同じ場所に置く。AtlasのPC更新ツールは自動転送する。

## Cubie A7Zから全基板をSPIで更新する

PCからSSHでA7Zの0番機（192.168.20.100）に接続し、Main、Sub、ステアID 0、ID 1、電源の順でアプリを更新する。Main自身はJ15のSPI、SubとステアID 0はMainのCAN1、ステアID 1と電源はCAN2を使う。[保守転送](../specs/common/atlas_spi.md)と[停止・復旧条件](../specs/common/atlas_firmware_update.md)を参照する。

### 準備

- Mainは[Mainの更新手順](../atlas/main/doc/atlas_update.md) に従い、J15に対応したブートとA/B版を初回にST-Linkで導入する。各周辺基板にも対応ブートが必要となる。ブート自体はこのツールの更新対象に含まれない。
- A7Zで `atlas-spi` が稼働し、配備ユーザーで `/dev/spidev2.0` とPython 3のpyserialが使えることを確認する。0番は[セットアップ](../SETUP.md)に合わせて `ssh atlas-00`（ibis、鍵認証）を使う。PCの `~/.ssh/config` で `Host atlas-00` に `HostName 192.168.20.100` と `User ibis` を設定し、接続先IPのホスト鍵を照合してknown_hostsに登録する。`ssh atlas-00 'hostname; whoami; sudo -n true && systemctl is-active atlas-spi'` で事前確認する。
- 更新ツールは `atlas-NN` のHostNameと機番のIP、ポート22を照合し、UserとIdentityFileを参照する。ibisでは非対話sudoを使う。別名が未設定の旧構成またはUser radxaでは従来のSSH/sudo共通パスワード入力になる。0番でradxaの入力を求められた場合は接続設定を見直す。
- 対応ブート導入済みのAtlasで、A7Z／J15から通常の版照会・アプリ更新を行う場合、PCから停止と安定給電を確認できれば接地したまま進める。更新のたびに持ち上げや確認操作を求める必要はない。照会だけの場合も中継が一時停止する。
- 更新前はGUI・走行・ドリブラー・充電・キックの操作がなく、指令元が停止していることを確認する。MainのRTTを使える場合は `input_status` の入力元・ボタン、`status` の状態・4輪の帰還鮮度・停止回転数・電流指令ゼロ、`temp` の電圧を確認し、RTT操作を終了する。更新中は給電を維持する。停止を確認できない場合は書き込まない。更新後は対象の版とCRC、停止応答を確認する。初回導入や駆動試験はそれぞれの手順に従う。

### PCでの実行

robotsのルートで実行する。パスワードはプロンプトに入力する。対象は `info`、`main`、`sub`、`steer0`、`steer1`、`steer`（2枚）、`power`、`all` から選ぶ。

~~~powershell
uv run --frozen --extra fleet python -m host.apps.atlas_update --machine-no 0 info
uv run --frozen --extra fleet python -m host.apps.atlas_update --machine-no 0 all
uv run --frozen --extra fleet python -m host.apps.atlas_update --machine-no 0 all --apply
~~~

`info` で稼働版を確認する。対象だけを指定すると、既存の成果物と稼働版が照合される。`--apply` を付けると差分だけが書き込まれる。未使用側のMainは `INACTIVE` と表示され、更新の判定には稼働側の版が使われる。Main更新時は反対側へ書き込まれ、仮起動と確定後の両方で起動先、周辺起動、サイズ、ビルドID、CRC32Cが照合される。通常中継の復帰後にPCから停止指令が送られ、帰還のCRCと受理番号が10件照合される。走行前に操舵を初期化キャリブレーションする。

`--build` を追加すると、照合前に対象をビルドする。ビルド時刻が変わると同じソースでも差分になる。内容を確認してから書き込む場合は、ビルドと照合を先に済ませ、次に `--build` を外して `--apply` を付ける。

| 引数 | 既定のリポジトリ | 使用する成果物 |
|---|---|---|
| `--main-repo` | `atlas/main` | `build/slot0/app.bin` と `build/slot1/app.bin` |
| `--sub-repo` | `atlas/sub` | `build/can/<生成時刻ns>/AtlasSubBoard.asb` の最新。ファイル指定は `--package` |
| `--steer-repo` | `atlas/steer` | `build/Release/G474_SWCLDvier.bin` |
| `--power-repo` | `atlas/power` | `Debug/F303_boost_app.bin`。Windowsのmake.exeは `C:/ST` 以下のCubeIDEから検索し、`--make` で指定できる |

### 更新が中断した場合

A7Zで起動済みの更新処理はSSHが切れても継続される。再接続して `systemctl is-active atlas-sub-update` と `sudo journalctl -b -t <表示されたjob名> -o cat` を確認する。実行中は再起動や別の更新を行わない。失敗時は転送済みのファイルが表示された作業ディレクトリに残る。

- Mainのブートで通信が途絶えた場合は30秒以上待ち、`info` を再実行する。確定済みなら差分を確認する。仮起動中は同じビルドで `main --confirm` を使う。3回未確定のまま起動した次の起動で旧版に戻る。
- Subが `ASB1BOOT` で待機中なら、同じファイルで `sub --package <パス> --apply` を実行する。全基板の照会ができない間もSub単体で復旧できる。
- ステアの互換CAN更新または電源の転送で失敗したら、Mainの電源と駆動禁止を維持する。失敗した1枚に対して `steer0 --recover`、`steer1 --recover`、`power --recover` のいずれかを使う。失敗状態、対象、サイズ、CRC32C、ビルドIDが一致すると先頭から再転送される。復旧中はビルドし直さない。

## Cubie A7ZからAtlas Subを更新する

MainにはSub更新対応のSPI版を使い、Atlas SubをCAN1に1台だけ接続する。CAN2ではC610とIDが重なる。SubにはASB1のCANブートローダーが必要になる。PCでSSH接続先のホスト鍵を確認してknown_hostsに登録し、Paramikoを用意する。A7ZのradxaユーザーのSSHとsudoに同じパスワードを使う構成を対象とする。

全輪を浮かせ、指令送信、モーター、キック、充電、デバッグ操作を停止し、電源を維持する。[atlas/sub/](../atlas/sub/) で `python Script/build_can.py` を実行して表示された出力先のAtlasSubBoard.asbを使う。PCでこのリポジトリのルートから実行する。

~~~powershell
$pkg = "AtlasSubBoard.asbのフルパス"
uv run --frozen --extra fleet python cm4/firmware/atlas_sub_remote.py info
uv run --frozen --extra fleet python cm4/firmware/atlas_sub_remote.py plan $pkg
uv run --frozen --extra fleet python cm4/firmware/atlas_sub_remote.py apply $pkg
~~~

既定の接続先は192.168.20.100。各操作中はatlas-spiが停止され、[保守転送](../specs/common/atlas_spi.md#atlas-subの保守転送)だけが使われる。planで対象と稼働版を照合する。applyでは一致時に書き込みが省略され、更新後にASB1APP1の版とCRC32Cが検査される。処理終了後は中継が再起動される。

SSHが切れても起動済みの更新処理はA7Zで継続される。再接続後に `systemctl is-active atlas-sub-update` と `sudo journalctl -b -u atlas-sub-update` で確認する。更新中にMainをリセットしない。失敗後にASB1BOOTが返る場合は同じファイルでapplyをやり直す。消去後はアプリを確認するまでMainで駆動が禁止される。照会がタイムアウトした場合はCAN1の配線と給電を確認する。

## Orionの照会と差分更新

先にSBCの `cm4/firmware/` 一式を揃える。Python 3.9以上とpyserialを使う。安定給電で全輪を浮かせ、走行・充電・キック・デバッグを止める。下記の機種別手順でUARTを使うサービスを停止してから、リポジトリ直下で実行する。通信が切れても処理が継続される端末を使う。

- `info` でMain両スロットと各CAN基板を照会する。
- `plan` で更新対象のbinを指定する。照会と比較だけが実行される。MainはA/Bを両方指定し、稼働側だけで更新の要否を判定する。非稼働側に `DIFFERENT` が表示されても、稼働側が一致していればMainは更新されない。
- 内容を確認し、同じ引数で `plan` を `apply` に置き換える。指定した対象のビルドID・CRC32C・取得可能なサイズが一致した基板は更新されない。新旧の順序は判定しない。F303のSub、BLDC、電源はファイル内の情報だけで識別できないため、配布元と指定先を確認する。
- `UNKNOWN` は空スロット、未対応、無応答、検証失敗を含む。更新対象を照合できなければ書込み前に停止する。書込み後は基板ごとに再照会し、不一致なら後続へ進まない。完了後は機種別の復帰手順に従う。

OrionではSub、右BLDC、左BLDC、電源、Mainの順に処理される。Orion用ツールでは左右の差分を独立して判定し、1枚ずつ書き込む。

```bash
python3 cm4/firmware/mcu_update.py orion info
python3 cm4/firmware/mcu_update.py orion plan \
  --main-a main_a.bin --main-b main_b.bin --sub sub.bin \
  --bldc-can1 bldc.bin --bldc-can2 bldc.bin --power power.bin
```

## Orionの更新

Mainの更新前にSub、左右BLDC、電源の版がすべて取得できることを確認する。仮起動後、稼働スロット・ビルドID・CRC32C・同一照会での周辺4枚の応答が確認されると確定要求が送信される。再起動後も確定状態と同じ版・周辺応答が確認される。未確定なら原因を除去して `python3 cm4/firmware/main_ab_updater.py --slot-a main_a.bin --slot-b main_b.bin --confirm-only` で同一成果物を照合して確定する。周辺起動確認に対応するMainと更新ツールを組み合わせる。

CM4からUART接続のOrionMain（STM32G474）を更新し、OrionMainをゲートウェイとしてCAN上のSub、左右BLDC、Power（STM32F303）を更新する。OrionMainはA/Bスロット、CANノードは単一アプリ領域を使用する。転送データと書込み結果はCRC32Cで確認する。

## 事前準備と運用

更新対象、ノード番号、給電を考慮した更新順序、確定とロールバックの条件は[共通のMCU更新仕様](../specs/common/firmware_update.md)を参照する。以下のコマンドはその順序で個別に実行する例である。

CM4上のPythonには`pyserial`が必要である。`cm4/setup.sh`の依存には含まれていないため、未導入ならネットワークに接続できる環境で導入する。

```bash
python3 -m pip install --user --break-system-packages pyserial
sudo systemctl stop control_server.service
```

UARTを使用する診断プロセスも停止する。更新後に`fw_version_reader.py`で期待イメージと照合し、通常サービスへ戻す。`all_can_updater.py`の給電上の制約は共通仕様に従う。

## 実行例

以下はツールの引数形式を示す。実行前に対象の機体番号、バス、node ID、イメージを照合する。

```bash
python3 cm4/firmware/sub_can_updater_v2.py sub.bin --port /dev/serial0 --node-can1 4
python3 cm4/firmware/sub_can_updater_v2.py bldc.bin --port /dev/serial0 --node-can1 16 --node-can2 17
python3 cm4/firmware/sub_can_updater_v2.py power.bin --port /dev/serial0 --node-can1 100
python3 cm4/firmware/main_ab_updater.py --slot-a main_a.bin --slot-b main_b.bin --port /dev/serial0
python3 cm4/firmware/fw_version_reader.py --port /dev/serial0 \
  --main-a main_a.bin --main-b main_b.bin --sub sub.bin \
  --bldc-can1 bldc.bin --bldc-can2 bldc.bin --power power.bin
```

各コマンドの詳細な引数は`--help`で確認する。通信契約は[共通仕様](../specs/common/firmware_update.md)、CM4側の処理は`cm4/firmware/`の各ツール、Main内部の起動処理はMainリポジトリを参照する。

## 更新後の復帰

更新処理と照合が終わったら次を実行する。

```bash
sudo systemctl start control_server.service
sudo systemctl status control_server.service
```
