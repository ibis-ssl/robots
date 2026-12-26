# Atlas ESC Duty

Motor 試験版専用。Atlas ESC PWM.lnk を開き、−100～+100 の整数を入力して適用する。0% は1500 µs、1% は6 µs。指令を保持するため、終了前に停止する。逆転は一度0%で停止を確認してから操作する。Escキーでも停止。通信断150 msで基板が中立に戻る。表示値は基板の指令応答。実回転数ではない。

COM167、115200 bps。ポート変更例は `pythonw Script/motor_gui.py COM168`。通常運用にはReleaseを書き戻す。
