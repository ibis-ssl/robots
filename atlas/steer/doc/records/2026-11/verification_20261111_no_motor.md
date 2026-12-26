> **履歴記録**：本文中の「現在」・数値・未対応事項は記録当時のもの。現行の条件は [FW仕様](../../fw_spec.md)、次回の課題は [実装・検証計画](../../implementation_plan.md) を参照。

# V4 モーターなしFW 実機書込記録（2026-11-11）

ST-Linkによる実機書込を実施した。途中のユーザー指定を反映し、最終FWはCANを個別表示せず、1秒ごとの受信数・累計数だけをUARTへ出す。

| 項目 | 結果 |
|---|---|
| ST-Link | STLINK-V3MINIE、serial `002D00373033510635393935` |
| MCU | Device ID 0x469、STM32G47x/G48x/G414、Flash size register=128 KiB |
| 電圧 | Programmer表示 約3.27 V |
| 最終アプリ | Release / DUAL_NO_MOTOR_TEST=ON、35,744 byte、CRC32 `0xF020394E` |
| ブート | V4専用ブートを初回導入。以後のアプリ更新では保持 |
| 照合 | ブート・アプリ・メタデータをFlash読戻しで比較。設定/旧キャリブレーション12 KiBは更新前後で一致 |
| 起動 | ST-Linkからソフトウェアリセット。RAM上で制御tickの増加、mode=0、error=0を確認 |
| 出力 | モーターPWM/DACはビルドで抑止。CANは監視専用 |

## 初回のFlash・起動設定

初期値はDBANK=1、nSWBOOT0=1、nBOOT0=1、FLASH_OPTR=`0xFFEFF8AA`。128 KiB品のデュアルバンクではBank1は下位64 KiB、Bank2は0x08040000からであり、既存FWの連続128 KiB配置と合わなかった。Programmerが0x0801C008の消去を範囲外として拒否したため、そのまま再試行せず配置を調査した。

Bank1/Bank2とも全FFであることを確認し、物理両バンクとオプションレジスターを保存した。DBANK=0へ変更して連続128 KiBの配置を有効化した。さらにPB8のI2CプルアップでSystem Memory起動しないよう、nSWBOOT0=0 / nBOOT0=1とした。最終FLASH_OPTRは`0xFBAFF8AA`。RDP=0xAA等の他設定は維持した。

配置とBOOT0選択の根拠は[ST RM0440](https://www.st.com/resource/en/reference_manual/dm00355726-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf)およびインストール済みCubeProgrammerの0x469デバイス定義。今回の未書込基板に対する変更であり、既存データを持つ別基板のバンク設定を無条件に変更する手順ではない。

## 保存したバックアップ・ログ

`Script/log/flash_backup/v4_no_motor_20261111_020802/`

- `full_flash_before.bin`：初期のアドレス0x08000000から128 KiB。デュアルバンク時の空白領域を含む。
- `bank2_before.bin`：初期Bank2の実体64 KiB。
- `physical_flash_before.bin`：物理Bank1＋Bank2、合計128 KiB。
- `option_registers_before.bin` / `option_change.log`：変更前の設定と変更結果。
- `update_singlebank/`：初回ブート・アプリ導入の設定保持バックアップ。
- `update_counts_only/` / `update_final/`：CAN集計表示への更新、取得時刻表示の修正後の最終更新。
- `full_flash_final.bin` / `verification_final.json`：最終読戻し・起動確認結果。
- `uart_ram_final.txt`：UART送信リングをSWD経由で取得した診断ログ。

## 観測範囲

最終更新後、CAN受信4,057件/1,000 ms、FIFOあふれ0、LP5814初期化成功（led_status=3）、モーターcount=0、要求duty=0、SPIエラー0、磁気取得age=1 msを観測した。制御tickは6,000→8,874、受信累計は12,172→18,000へ増加し、mode=0 / error=0を維持した。最大ISRは3,402 cycle、168 MHz換算で約20.3 µs。UART送信リングに個別CANログがなく、区間/累計カウントがあることも確認した。

UART送信内容はRAM上の送信リングで確認したもので、外部USB-UARTによる端子受信を確認したものではない。LEDの目視、SPI/ADC/PWMの波形、磁気センサーの軸対応・角度精度、モーター動作は今回の書込確認に含めない。CANの能動送信は行っていない。

## 200 ms・固定桁版への更新

ユーザー指定を反映し、200 ms周期・数値固定幅のReleaseへ再更新した。サイズ35,824 byte、CRC32 `0x76C65C98`。ブート・アプリ・メタデータの読戻し照合、設定領域の保持、リセットに成功した。

RAM送信ログで4回分のSTATUSを確認し、interval_ms=0000000200、区間CAN受信813～814件、FIFOあふれ0、mode=0/error=0を観測した。STATUSは300文字、AXISは274文字で桁数が一定（CRLFを除く）。符号付き値も符号＋10桁へ固定している。

追加ログは同じバックアップディレクトリーの`update_200ms_fixedwidth/`、`verification_200ms_fixedwidth.json`、`uart_ram_200ms_fixedwidth.txt`。UART端子の外部受信は未確認。
