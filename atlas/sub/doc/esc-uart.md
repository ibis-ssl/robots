# Atlas Sub の ESC 設定（UART 4way）

BLHeliSuite32 → ST-Link VCP → STM32G431のUSART2 → PA9の1-Wire → Skystars Slim40A。設定中はPC側の中継ソフト、OpenOCD、RTTを使わない。PC側は38,400 bps、ESC側は19,200 bps、いずれも8N1で通信する。G4自身がArduino 4wayのシングルチャンネルとして応答する。

## 配線

- ST-LinkのTXをP1-6（PA3、RX）、RXをP1-5（PA2、TX）、GNDをP1-1に接続する。3.3 Vロジックを使用する。SWDだけでは通信できない。
- ESC信号はJ1-1。GNDを共有する。J1-2のテレメトリ線は設定に使わない。
- 試験機ではR19（100 Ω直列）とR29（10 kΩプルダウン）を残し、J1-1と基板の3.3 V間に4.7 kΩを仮接続した。抵抗の着脱は電源を切って行う。追加前は待機Lowで応答なし、追加後はHighで識別に成功した。恒久的な抵抗値は信号レベルと通常起動の両方を確認して決める。

## 操作

1. CANからの駆動指令を止め、USER_0（SW5、モーター用）を離す。USER_1（SW6、PB3）を押したまま基板とESCの電源を入れ、約3秒後に離す。起動時にPA9をHighにし、設定モードでは通常のPWM、SW5駆動、CAN通信を開始しない。
2. 他のシリアル端末を閉じ、BLHeliSuite32でArduino 4way-interface（単一ESC）、ST-LinkのCOMポート（試験機はCOM167）、38400 bpsを選択する。Connect → Read Setup を実行し、対象の型番・版を確認して元設定を保存する。
3. 通常運転に戻すときはSuiteを切断し、両ボタンを離して基板とESCの電源を入れ直す。SuiteのDisconnectだけではPWMを再開しない。

## CLIでの診断

robots の [atlas/sub/](../) でPython 3とpyserialを使う。SuiteをDisconnectしてシリアルポートを解放する。試験機と同じST-Link V3（0483:3754）が1台ならポートを自動選択する。必要ならサブコマンドの後ろに `--port COM167` を付ける。正常時は終了コード0、通信不良や対象外のデータでは非ゼロを返す。

|モード|コマンド|確認内容|
|---|---|---|
|USER_1起動| `python Script/esc.py info` |4way識別子、ESCの応答|
|USER_1起動| `python Script/esc.py check --count 5 --json` |設定ページ256 Bを5回読み、ACK・CRC・応答時間を確認|
|通常起動| `python Script/esc.py monitor --seconds 10` |受信専用。PWM指令値、SW5、ボール検出、電圧、ESC温度・電流・電気回転数を表示|
|ファイルのみ| `python Script/esc.py profile "設定.ini"` |Suiteで保存した単一ESC用INIのESC0を表示し、方向コード4と900/1500/2100 µsの一致を確認|

`--json` は各コマンドで使用できる。monitorでは1行1件で出力する。通常時のUARTは2 Mbps。ボタンを操作しなくても受信できる。PWMはG4の指令値で、eRPMは電気回転数。テレメトリ失効時はTLM staleを表示し、JSONの測定値はnullにする。全期間で有効データがなければエラーになる。保存済みのログは `python Script/esc.py monitor --replay doc/logs/CAN-20261225-204424/uart.txt` で再生できる。

CLIはモーター指令・設定変更・FW書き込みを行わない。設定ページの読取試験では内容を解釈せず、設定値を確認するにはSuiteまたはその保存INIを使う。profileのfw_sub_rawはINIの格納値（例 32.9は90）。adapter_versionは4wayインターフェースの互換版で、ESCのFW版は示さない。

実機診断ログ ではシグネチャ0x3706、ARM ID 06 37 6D 04、設定読取5回成功。実機のSuite表示はSKYSTARS SL40A Butter 128K、BLHeli_32 Rev.32.9。PCソフトの32.10.0.0とは別に管理する。

## 検査と制限

Suiteを閉じた状態で `python Script/check_4way.py --port COM167` を実行すると、MSPの初期照会、CRC不一致の拒否、インターフェース名・版、ESC識別と生存確認、0x7C00から256 Bの読み取り3回を検査する。ESCへの書き込みは行わない。確認ログ

試験機のビルドは1798200837（CRC32C 4CFEC7C9）。BLHeliSuite32から38,400 bpsで接続し、G4のコマンド記録でインターフェース照会（31/32/33）、モード設定（3F）、リセット（35）、ESC識別（37）、3件の読取（3A、0x7C00・0xEB00・0xF7AC）、生存確認（30）がACK 00で完了した。接続中はCOM167を他のアプリで開かない。

4wayで返す名前 4wARm328P16 と版 20007 は互換動作用。実体はAtlasのG431。MSP初期照会は互換応答に限定し、フライトコントローラの操作やモーターコマンドには対応しない。対象はチャンネル0。設定領域の書き込みと照合は識別子0x3706で256 Bの読み取りに成功した0x7C00だけに制限している。全消去・ページ消去・ESCファームウェア更新には対応しない。BLHeliSuite32で実機の設定読み書きに成功したことを利用者が確認済み。

[4way処理](../Core/Src/esc_service.c) と [ビルド手順](can-update.md)。ブートローダーにはUSER_1の早期判定が必要。CANで更新できるのは通常起動時のアプリ領域のみ。

[AM32移行の評価とテレメトリ実測](am32-assessment.md)
