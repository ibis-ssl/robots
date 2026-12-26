# SKYSTARS SL40A Butter 128K の AM32 移行評価

## 判断

現行のBLHeli_32 Rev.32.9を維持する。PWM＋別線TLMで回転情報が取得できた。AM32に変更する場合は、先にESC側のMCU刻印と各ピンの配線を照合する。今回の調査ではESCとAtlasのどちらも書き換えていない。

### 実機と候補の照合

|項目|確認内容|
|---|---|
|現物|Suite表示はSKYSTARS SL40A Butter 128K、Rev.32.9。4wayの応答は06 37 6D 04。これだけではMCU型番と基板リビジョンを確定できない。|
|AM32候補|[v2.22の配布物](https://github.com/am32-firmware/AM32/releases/tag/v2.22) に AM32_SKYSTARS_SL40_E230_2.22.hex がある。GD32E230向け。STM32F3や異なるGD32への適合は確認できていない。|
|信号|[ターゲット定義](https://github.com/am32-firmware/AM32/blob/v2.22/Inc/targets.h#L704-L718) は HARDWARE_GROUP_GD_A、DEAD_TIME 40、シリアルテレメトリ有効。[入出力](https://github.com/am32-firmware/AM32/blob/v2.22/Inc/targets.h#L5084-L5117) はPWM入力PB4。TLM送信はPB6。いずれもESC側の端子。|
|駆動回路|上側A/B/CはPA10/PA9/PA8、下側A/B/CはPB1/PB0/PA7。逆起電力入力はPA0/PA4/PA5。現物の結線、ゲートドライバの極性・デッドタイム、電圧分圧・電流検出回路も確認が必要。|
|初回導入|[公式手順](https://github.com/am32-firmware/AM32#installation--bootloader) と [BLHeli_32からの移行例](https://oscarliang.com/flash-am32-blheli32-esc/) ではESC本体のデバッグ端子に対応プローブを接続してブートローダーを導入する。対応候補は [AM32_E230_BOOTLOADER_PB4_V20.hex](https://github.com/am32-firmware/AM32-bootloader/releases/tag/v20.0.0)。AtlasのP1はG4用で、ESCへのSWD配線はない。既存FWが消えるとBLHeli_32へ復元できる保証はない。|
|4way|[Atlasの実装](../Core/Src/esc_service.c) は現在の署名0x3706の設定ページ（0x7C00、256 B）の読取後に限って同じページの書き込み・照合を許可する。消去コマンドにも非対応。AM32の[該当機種の領域定義](https://github.com/am32-firmware/AM32/blob/v2.22/Inc/targets.h#L5985-L6008) ではアプリ開始0x08001000。ブート導入後は対応するパススルー機器を使うか、Atlas側の対象識別、領域、消去、書き込み、照合、タイムアウトをAM32向けに実装・試験する必要がある。|

## 現行FWの実測

UARTの原記録 ／ 測定CSV ／ 停止試験

!手動指令とeRPM

USER_0を人が3回操作。PCは駆動指令を送信していない。G4の診断ログの表示間隔は約100 msなので、図の横軸はサンプル順から求めた概算。立ち上がり時間の精密測定には使えない。eRPMは電気回転数で、機械回転数は極対数で割る。PWMはタイマへの指令値。

- 記録約86秒、859サンプル。G4の有効フレームカウンタは3,727から6,408へ増加。全サンプルでfresh=1、CRCエラー増加0、直近フレーム間隔32〜33 ms。
- PWM 1,800 µsで各回の観測ピークは60,900 / 61,100 / 61,300 eRPM。最終値は1,500 µs、0 eRPM。温度38〜39 ℃、電圧25.11〜25.17 V。温度・電圧はESCの報告値であり校正精度は未検証。
- 電流と積算容量は回転中も0表示。測定回路の有無や精度はこの試験では判断できない。AM32に替えても電流検出回路がなければ測定できない。
- COM12のCAN受信は0件、G4のTECは128、バスオフ表示0。CAN出力の実測検証はできていない。上記はST-Link VCP（COM167）から読み出した。再測定には通常起動で `python Script/esc.py monitor --seconds 10` を使う。

## AM32の受信互換性

[サーボPWMの処理](https://github.com/am32-firmware/AM32/blob/v2.22/Src/signal.c#L49-L104) と [周期送信](https://github.com/am32-firmware/AM32/blob/v2.22/Src/main.c#L1571-L1579) は別に動く。双方向、900/1500/2100 µs、回転方向を実機に合わせる。telemetry_on_interval=1で約30 msごとに送信を要求する。DShotの返信機能は必要ない。[E230 USART0](https://github.com/am32-firmware/AM32/blob/v2.22/Mcu/e230/Src/serial_telemetry.c#L15-L50) はPB6、115200 bps。この出力が実機のTLM線につながっていることが前提。AtlasはJ1-2、PA10で受信する。

[AM32のKISS送信関数](https://github.com/am32-firmware/AM32/blob/v2.22/Src/kiss_telemetry.c#L9-L32) と [CRC関数](https://github.com/am32-firmware/AM32/blob/v2.22/Src/functions.c#L109-L127) をAtlasの [telemetry関数](../Core/Src/atlas.c) とPC上で組み合わせた。試験結果 は正常128件受理、1ビット破損128件拒否。10バイト、電圧・電流は0.01単位、容量mAh、回転数100 eRPM単位。試験当時はAM32の符号付き8ビット温度をAtlasが符号なしで読み、−5 ℃が251 ℃になった。2026-12-27に[符号付き受信と表示](../../../doc/work_log/active/2026-12-27-atlas-esc-display.md)へ変更した。AM32実機での試験は未実施。
