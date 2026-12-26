> **履歴記録**：現行条件は [FW仕様](../../fw_spec.md)、未解決事項は [実装・検証計画](../../implementation_plan.md) を参照。

# 初回Flashスクリプトの実機確認（2026-11-18）

新規基板への初回導入を、シリアル指定なしで実行した。初回の失敗原因を修正し、ブート・アプリ・メタデータの書込照合、設定保持、リセット後のRTT診断まで成立した。モーター駆動、設定保存、CAN能動化は行っていない。

## 対象と実行条件

- DualDCMotorDriver_V4、M0/M1、STLINK-V3MINIE 1台。接続コマンドに`sn=`を付けず、RTTも`DebugProbe()`で接続。
- STM32 Device ID `0x469`、Rev X、Flash 128 KiB、ST-Link給電電圧表示3.27 V。
- FWソースは`43e8d87`時点、修正した導入処理は`5165b6c`。FW本体の変更なし。
- Release、`DUAL_NO_MOTOR_TEST=OFF`、アプリ48,936 byte、CRC32 `8353F657`。ブート10,684 byte。
- 初期設定領域は全FF。起動後は`stored=0 / commissioned=0 / enabled_mask=0`。

実行コマンドは次のとおり。初回の失敗時も同じコマンドを使用した。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File Script/initial_flash.ps1
```

## 失敗原因と対応

最初は`0x0801C008`のメタデータ消去で`Operation exceeds memory limits`となった。初期`FLASH_OPTR=FFEFF8AA`、`DBANK=1`だったため、128 KiBの物理Flashは下位64 KiBと`0x08040000`からの64 KiBに分かれ、本FWの連続128 KiB配置と不一致だった。

初回導入処理にMCU・容量・オプションレジスター・物理両バンクの退避を追加した。今回の両バンク各64 KiBは全FFと確認できたため、`DBANK=0 / nSWBOOT0=0 / nBOOT0=1`へ変更した。変更後の`FLASH_OPTR=FBAFF8AA`が期待値と完全一致し、RDP等の他ビットは維持された。PB8の状態に依存せずFlash起動する設定もここで適用した。

データを持つ128 KiBデュアルバンク基板は自動変換を拒否する。通常更新はオプション変更を行わない。実行手順は [開発ガイド](../../guides/development.md) を参照。

## 確認結果

| 確認 | 結果 |
|---|---|
| ビルド・書込 | Releaseビルド成功。ブート・アプリ・起動許可メタデータをProgrammerで書込・照合 |
| 独立した読戻し | 書込完了後、Hot Plugで連続128 KiBを取得。ブート・アプリ・メタデータが各入力と完全一致 |
| 設定保持 | 設定等12 KiBは書込前・書込後・独立した読戻しの3つが完全一致（全FF） |
| 起動 | ST-Linkソフトウェアリセット後、RTT/V3/2軸応答。HCLK 168 MHz、制御2 kHz |
| 継続動作 | 3回の取得でtickが32,133→32,754→33,376。error=0、overruns=0、ISR最大18.93 µs未満 |
| 無出力状態 | 全取得で両軸duty=0、reference=0、limit_mA=0、current_raw=0。CAN能動化なし |
| センサー | 両軸SPI errors=0、sensor age=0～1 ms。電源電圧はFW値約24.91 V |
| 終了処理 | RTTを閉じ、管理下OpenOCDを終了。残留OpenOCD/Programmerプロセスなし |
| ホスト検証 | 初回基板準備6件、PowerShell入口3件、FW更新関連8件、計17件成功。文書検査成功 |

無出力はFW診断値による確認で、端子波形・外部電流計測による確認ではない。SPIの角度精度・軸対応、ABの動作、モーター動作、CAN通信の成立は今回の判定範囲に含めない。既存の機構摩擦・キャリブレーション・通信課題の合格を意味しない。

## 根拠

- 初回失敗ログ：`Script/log/initial_flash_20261117_235951/flash.txt`
- 成功ログ・起動診断・独立読戻し：`Script/log/initial_flash_20261118_000113/`の`flash.txt`、`startup.json`、`readback.txt`、`full_flash_after.bin`
- 変更前後のオプション・物理バンク・設定・メタデータ：`Script/log/flash_backup/20261118_000113_932950/`
- Git管理のハッシュ・診断要約：[検証要約](../../validation/20261118_initial_flash.json)

## 旧ブート搭載基板での再確認（2026-11-18 20:44 JST）

FW `71ba063` のRelease（`DUAL_NO_MOTOR_TEST=OFF`）で検証した。ST-Linkは1台接続し、各工程でシリアル指定を省略した。通常更新は実機の旧ブートとビルドしたブートの不一致により、事前バックアップ後に停止した。エラーには空のブートと不一致を区別して表示し、初回スクリプトへの案内を追加した。

`initial_flash.ps1` でブートとアプリを更新した後、同じ `build_and_flash.ps1 -Configuration Release` を再実行し、通常更新とリセットにも成功した。独立したFlash全128 KiBの読戻しで、ブート10,964 byte、アプリ45,960 byte（CRC32 `8ED14C94`）、起動メタデータ、更新前の設定領域12 KiBが一致した。

読出し専用RTTは2軸、設定V4、`board_id` 未割当、制御2 kHzと応答した。制御tickは47,005から47,514へ進み、両取得時のerrorは0。モーター駆動試験は対象外。

生ログ・独立読戻し・RTT応答は `Script/log/flash_recheck_20261118_204437/`。設定バックアップは `Script/log/flash_backup/` の `20261118_204438_014130`、`20261118_204501_697684`、`20261118_204532_768850`。
