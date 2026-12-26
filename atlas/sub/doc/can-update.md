# AtlasSubBoard_V1 のCAN更新

## Cubie A7ZとMain経由の更新

Sub更新対応のSPI版4WS MainのCAN1に接続する。WeActは不要。通常起動の状態で駆動を止め、電源を維持する。本プロジェクトのルートで `python Script/build_can.py` を実行し、出力されたAtlasSubBoard.asbを使う。PCからOrion_CM4の `cm4/firmware/atlas_sub_remote.py` でinfo、plan、applyの順に実行する。手順はOrion_CM4の `doc/firmware_update.md` を参照する。消去後の中断時は同じファイルでapplyをやり直す。

## WeActによる直接更新

Arm GNU Toolchain と Python 3、pyserial を使う。作業場所はこのプロジェクトのルート。SW5を離し、モーターを停止してからAtlas SubとWeActだけを接続する。電源は更新完了まで維持する。Orion Subともノード番号4が共通のため、同じバスで更新しない。

~~~powershell
python Script/build_can.py
$tool = "$HOME/Documents/Orion_CM4/cm4/firmware/mcu_update.py"
$pkg = (Get-ChildItem build/can/*/AtlasSubBoard.asb | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
python $tool atlas info --sub-can COM12
python $tool atlas plan --sub-can COM12 --sub $pkg
python $tool atlas apply --sub-can COM12 --sub $pkg
~~~

ビルド成功後、表示された出力先とplanの対象IDを確認してからapplyを実行する。同じビルドID・CRC32Cなら書き込みは省略される。プロジェクト単独では `python Script/can_update.py --port COM12` で照会し、`--write $pkg` を付けて再書き込みできる。PC版の同じ処理は Orion_CM4/cm4/firmware/atlas_sub_can.py に収録している。

## 初回導入と復旧

初回またはブート自体の修復時だけ、同じビルドの factory.bin（32,768 B）をST-Linkで0x08000000に書き込み、全体を照合してリセットする。既存Flashは事前に退避する。アプリ単体のELFやbinはSWDで書き込まない。診断用の単体版はブート領域を上書きする。

|領域|開始|割り当て|使用量（8 B境界）|残り|
|---|---|---:|---:|---:|
|ブート|0x08000000|8192|6312|1880|
|アプリ|0x08002000|22528|20848|1680|
|管理情報|0x08007800|2048|40|2008|

更新要求時にPWMを停止し、SRAM先頭の要求フラグを介してリセットする。消去開始前の待機は約15秒で、有効なアプリがあれば自動復帰する。消去開始後は旧版へ自動で戻れない。中断時は同じapplyを最初からやり直す。管理情報、ベクタ、機種、全体CRCが無効ならブートで待機する。CRCは破損検出用で、認証機能はない。

Classic CAN 1 Mbps、標準ID、DLC 8。0x611/0x664でASB1APP1またはASB1BOOTと版を確認する。0x600で更新を要求し、0x610/0x654で制御する。データは0x480～0x4FFに7 Bずつ載せ、896 B単位で欠落とCRC32Cを検査する。.asb はアプリ本体と末尾4 BのCRC32C（リトルエンディアン）で構成する。アプリの+0x400にFWVR、ビルドID、ASB1、リンク先頭を格納する。

## 実機確認（ESC設定機能追加前の試験記録）

- 共通ツールでの更新 1798199008 → 1798199041、18,628 B、CRC32C CEE89A53。再指定時の省略も確認した。
- 復旧試験 不完全な転送で確定が拒否され、CANリセット後はブートで待機した。先頭ブロックで1フレームを抜くと再送に成功した。物理的な電源断試験は行っていない。
- 最終版のSWD読み戻しは factory.bin と全32 KiBが一致した。SHA-256 は B8F57FE4D5328D6BD7B6DA5F104567D910AD24BE96D8D16F5FE6838D6AA76567。
- doc/logs/CAN-20261225-204424 で0x204、0x214、0x240を約1.51 ms周期で受信し、停止指令20件とタイムアウト後の1500 µsを確認した。モーター回転指令は送っていない。
