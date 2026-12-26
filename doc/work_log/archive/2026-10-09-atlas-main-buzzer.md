# Atlas Mainの起動ブザー

- 作業日　2026-10-09
- セットアップ　4WS_MainFW、STM32G474、起動ブザー
- 保管理由　基板統合前の構成・手順の記録

[保管一覧](README.md)

## 作業記録

### 起動ブザーと追加仕様（2026-10-09）

- ユーザー指定でBATT_Vは10 kΩ/1 kΩ分圧の11倍換算、CM4とのSPIではSTM32側slave・CM4側masterと記録。BATT_V取得、基準電圧キャリブレーション、CM4通信処理は未実装。SPI生成設定は変更していない。
- 周辺機器と500 Hz制御IRQの開始後に2 kHz・100 msの起動音を追加。待機はせずmainの`buzzer_process()`で停止する。停止はPWM有効・CCR=0でLow出力。PA8の内部プルダウンをBoardが適用し、PWMの一時停止中も浮きを抑える。生成コード・`.ioc`は変更していない。
- Debug／Releaseビルドと既存HALモック試験成功。App試験に、起動時の2 kHz設定、99 msまではCCR非ゼロ、100 ms以降はCCR=0の確認を追加した。
- Debug Flash 61,204 byte、Release Flash 35,500 byte、RAMは両構成12,784 byte。同じST-Link SN `002D00373033510635393935`・SWD 1 MHzでDebug FWを書込み・照合・リセット成功。
- 実機ではTIM1 PSC=1・ARR=42499（170 MHz設定で計算上2 kHz）、停止後CCR1=0、CC1E=1、CEN=1を確認。PA8のプルダウン設定とGPIO入力Lowも確認した。
- リセット後のSWDポーリングでは初回取得が約1397 msまで遅れ、100 msの鳴動中は捕捉できなかった。`build/hardware/startup-buzzer.json`に停止状態を保存。音の聴取、実PWM周波数、厳密な鳴動時間、電源投入直後からの波形は未測定。100 ms停止にはmainの呼出し遅れが加わる。
