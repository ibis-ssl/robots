# AtlasSubBoard V1 実機確認

対象は基板単体と Slim40A。外部の回転指令は送っていない。現在の[回路図](../../hardware/sub/schematic.pdf)と[両面の配置図](../../hardware/README.md)は `atlas/hardware/` にある。実装型番の刻印は未確認。SWD は ID 0x468、Flash 32 KiB、VTref 約3.27 V。

|項目|記録|
|---|---|
|ホスト単体試験|PWM、タイムアウト、時刻周回、不正値、光学判定、電圧、テレメトリCRCが合格|
|Bench|18,300 B 読み戻し一致。外部PWMとIRを止めて内部CANで 0、+0.5、−0.5 の変換・失効を確認。3件成功、失敗0。RAM記録|
|Release|18,172 B 読み戻し一致。SYSCLK設定160 MHz、約2 kHzの制御。USART2は2 Mbps 8N1。デバッガ起動時のログ|
|停止PWM|PA9の入力状態をCPUサイクルカウンタで計測。High 239987周期、立上り間3199988周期。換算1499.92 µs、19.99993 ms。外部計測器による絶対精度やESCの認識は未検証|
|ADC・表示|電池換算約25.0～25.1 V、受光入力約4090/4095。I²CのRGBドライバ書き込み成功。電圧校正、目視点灯確認は未実施|
|未確認|外部CAN相手、実ボール検出、ESC回転方向・回転数。光学系なしの ball=1 は遮光相当。USART1 RX 115200 8N1 の有効テレメトリは0件。速度0は停止の実測値として扱えない|

## 書き込みと再確認

最初は空のFlash。CubeProgrammerでUSB通信断と消去失敗があり、対象USBの再起動と抜き差し後にOpenOCD 0.12.0のHLAで書き込み・照合した。P1はNRSTなし。COM番号とプローブ番号は接続に合わせる。OpenOCD 0.12.0、Pythonとpyserialを使用する。

~~~powershell
./Script/build.ps1 -Configuration Release
python Script/verify_board.py Release --port COM167 --sn 002D00373033510635393935
~~~

上記はビルドと照合のみ。単体版の上書きには --write --replace-bootloader が必要で、CAN更新機能が消える。[通常の更新手順](can-update.md)を参照。通常版はCAN指令を受けるため、初回は機体から切り離す。BenchではPWMを出さない。起動ログのPA9計測は通常版の起動直後に1回だけ出力する。
## 自動起動

変更前は電源再投入でも 0x00000000 のリセットベクタが 0x1FFF4B15 で、内蔵ブートローダーに入った。基板の U2 PB8（31番）は未接続。許可を得て nSWBOOT0 のみ 1 → 0、nBOOT0=1 を維持した。設定の再ロードでOpenOCDのエラー表示があったが、再接続してOPTRが 0xFFEFF8AA → 0xFBEFF8AA、起動ベクタが 0x080014F5 になったことを確認。PB8による起動切り替えは無効。新しい基板にFWを書くだけではこの設定は移らない。

通常のソフトリセットで3回中3回、自動起動と停止PWMを確認した。High 1499.92～1500.01 µs、周期約20 ms。1回目 ／ 2回目 ／ 3回目。変更後の電源断を伴う再起動は未確認。

起動後約42秒の RAM では制御83779回、初期化エラー0、テレメトリの受信バッファと受信時刻はゼロ。ESCの定期送信設定とJ1の2番からPA10までの信号が次の確認対象。

SWDの読み戻しはコアを一時停止するので、実機の運転中は実行しない。動作中に一括読み出しを行うとゼロが返る場合があり、コア停止中に再照合している。

## 旧周期でのOrion互換通常版とUSB-CAN実機試験

以下の送信周期と受信件数は旧版での測定。現行版は[制御仕様](firmware.md)を参照。

通常運用は Release。Motor の COM 指令は無効。Orion_F303_sub の main.c、can.c と G474_Orion_main の actuator.c、can_ibis.c に合わせ、Classic CAN 1 Mbit/s、標準ID、DLC 8、送信3種類を500 µsずつずらした。各IDの周期は1.5 ms。Atlasでは200 msで指令を失効し、中立へ戻す。

最終試験記録 ・ CANデータ ・ UARTログ

WeAct USB2CANV1 (COM12) とAtlas単体。3秒間で0x204、0x214、0x240を各1993件受信。0x104の0%指令を50 ms間隔で20件送信し、UARTの有効受信数0→20、cmd=0→1→0、停止幅1500 µsを確認。定常時TEC/REC、バスオフ、送信キュー投入失敗はいずれも0。試験終了後はアダプターを閉じるので、単体ではACK相手がなくTECが上がる。Main実機との同時試験・非ゼロ指令での回転・光学検出・ESC速度の実測は対象外。

再試験はAtlas単体とWeActのみを接続し、他のCOM利用ツールを閉じて以下を実行する。--neutralを省略するとCAN指令を送らず受信のみを確認する。

~~~powershell
python Script/check_can.py --can COM12 --uart COM167 --neutral
~~~
