# 現行2ステアFWの開発・更新

[基板別の開発ルール](../../../../doc/board_rules.md)・[記録と整理](../../../../doc/work_log_rules.md)・[作業ログ](../../../../doc/work_log.md)

リポジトリルートのPowerShellで実行する。FWはC11、CMake/Ninja/Arm GCC。GUI/CLIはPython、`uv run`を使う。
旧1ステアの[開発記録](../archive/single_axis/development.md)は参考専用。現行コードは`Core/Dual/`とV4用`Boot/`。

## ビルド条件を明示する

Debug／Releaseプリセットの既定は通常FW（`DUAL_NO_MOTOR_TEST=OFF`）。モーター出力とCAN経由のFW更新に対応する。既存ビルドに監視用の設定が残っている場合は、ビルド前にプリセットで再構成する。
監視用FWは構成時に明示的に`-DDUAL_NO_MOTOR_TEST=ON`を渡す。この場合はモーター出力を抑止し、CANは監視専用になるため接続診断はRTTを使う。

```powershell
# モーター出力を抑止する確認用
cmake --preset Debug -DDUAL_NO_MOTOR_TEST=ON
powershell -NoProfile -ExecutionPolicy Bypass -File Script/build.ps1 -Configuration Debug

# モーター駆動に対応する2ステアFW
cmake --preset Release
powershell -NoProfile -ExecutionPolicy Bypass -File Script/build.ps1 -Configuration Release
```

アプリは`build/<構成>/G474_SWCLDvier.elf/.bin`、独立ブートは`build/<構成>/Boot/G474_Boot.elf/.bin`。
旧1ステアのELF・ブート・設定をV4用として使わない。`.ioc`再生成で固定ピン、割込、CMake、リンカ、ハード識別子を上書きしない。

## 負荷追従式初期校正の試験ビルド

標準プリセットは `DUAL_SEEK_WIDTH_DEG=0`。試験版は[FW仕様](../fw_spec.md#試験用の負荷追従式初期校正アプリv6)を確認し、機構の左右端間の公称全幅を整数度で指定する。Atlas 0番は浮上実測に基づき1015を使用。下記は `atlas/steer/` での例。通常のRelease成果物とは分ける。

~~~powershell
cmake --preset Release -B build/Seek -DDUAL_SEEK_WIDTH_DEG=1015
cmake --build build/Seek
~~~

[v9の整定判定](../fw_spec.md#中立の整定判定アプリv9)で[v7の1.5 A固定試験](../fw_spec.md#初期校正中の電流上限固定試験アプリv7)を続ける場合は別ディレクトリを使う。段階式は `DUAL_SEEK_FIXED_MA=0`、`DUAL_SEEK_FIXED_1500=OFF`（ともに既定）。[v10の固定電流](../fw_spec.md#固定電流18-aの試験アプリv10)は1500または1800を指定する。旧オプション `DUAL_SEEK_FIXED_1500=ON` と併用しない。

~~~powershell
cmake --preset Release -B build/Seek1500 -DDUAL_SEEK_WIDTH_DEG=1015 -DDUAL_SEEK_FIXED_1500=ON
cmake --build build/Seek1500
cmake --preset Release -B build/Seek1800 -DDUAL_SEEK_WIDTH_DEG=1015 -DDUAL_SEEK_FIXED_MA=1800
cmake --build build/Seek1800
~~~

上記の構成はADC保護閾値が既定の1000 mA。[v12の指定1.5 A・保護1.8 A](../fw_spec.md#校正の電流指定と過電流停止アプリv12)は専用ディレクトリで次のように作る。ビルド時に fixed=1500 mA、ADC cutoff=1800 mA が表示されることを確認する。

~~~powershell
cmake --preset Release -B build/Seek1500Trip1800 -DDUAL_SEEK_WIDTH_DEG=1015 -DDUAL_SEEK_FIXED_MA=1500 -DDUAL_SEEK_TRIP_MA=1800
cmake --build build/Seek1500Trip1800
~~~

機構の幅が不明な場合は標準版で浮上測定する。試験版は `build/Seek/G474_SWCLDvier.bin`（固定試験は `build/Seek1500/`、`build/Seek1800/`、`build/Seek1500Trip1800/` の選択した構成の同名ファイル） を専用の作業用ディレクトリの `build/Release/` に複製し、[更新手順](../../../../doc/firmware_update.md)の `--steer-repo` にその作業用ディレクトリを指定する。試験版の更新に `--build` は付けない。同一バージョンでも構成によりCRC32Cが異なるため両基板を照合する。最初は全輪を浮かせて確認する。

## ホスト検証・GUI

```powershell
uv run powershell -NoProfile -ExecutionPolicy Bypass -File Script/test_dual.ps1
uv run dual-debug --transport mock demo
uv run dual-debug-gui --snapshot build/gui-preview.png
uv run dual-debug-gui
```

`test_dual.ps1`は2ステアC制御/出力境界/更新とPythonツールを検証する。その他の`test_*.ps1`には旧1ステアの互換・履歴用テストもあり、現行の受入試験と混同しない。
現行GUIの自動接続・約10 Hz・両軸操作は[操作手順](debug_gui_cli.md)。旧診断GUIを標準起動経路として案内しない。

## ST-Link書込

```powershell
# 新しい基板への初回導入。ビルド＋V4ブート＋アプリ書込
powershell -NoProfile -ExecutionPolicy Bypass -File Script/initial_flash.ps1

# 通常更新。STLINK_SERIALを対象の値へ置き換える
powershell -NoProfile -ExecutionPolicy Bypass -File Script/flash.ps1 -Configuration Release -Serial STLINK_SERIAL
```

`initial_flash.ps1`はReleaseを既定とし、既存のビルド・設定保持書込へ`-Provision`を必ず渡してブートとアプリを導入する。
ST-Linkが1台のときはシリアル指定なしで使用できる。複数台の場合だけ`-Serial STLINK_SERIAL`で対象を明示する。
初回導入時はMCU・Flash容量・オプションレジスターを退避する。128 KiB品では物理Bank1/Bank2も各64 KiB保存し、
両方が全FFと確認できた場合だけ`DBANK=0 / nSWBOOT0=0 / nBOOT0=1`へ変更・照合する。
これにより連続128 KiB配置と、PB8の状態に依存しないFlash起動を設定する。
既存データがある128 KiBデュアルバンク基板は配置変換せず停止する。通常更新ではオプション設定を変更しない。
ブート領域が空の基板や、実機のブートが今回のビルドと異なる基板では、通常更新が消去前に停止する。
この場合は同じビルド構成で `initial_flash.ps1` を実行してブートとアプリをそろえる。以後は同じブートで通常更新できる。
`build_and_flash.ps1`/`flash.ps1`を直接使う場合は初回導入とブート更新で`-Provision`を追加し、通常更新では省略する。
初回専用スクリプトは既存のCMakeキャッシュを再構成しない。監視用から通常FWへ戻すときは、先に対象のプリセットで再構成する。
接続モードはV4のNRST結線条件に合わせたNORMALを使う。検証省略`-NoVerify`は受け付けない。
ブート/設定領域のバックアップ、アプリ/メタデータ更新、設定保持比較、起動許可の確定を行う。
GUIはFW書込にST-Linkを譲り、完了後は診断だけを復帰する。運転や初期化を自動再開しない。
メタデータを更新しない旧ELF直接書込や、旧キャリブレーションページの直接復元は通常更新手順にしない。

## FW変更時のFlashツール確認

次の変更ではFWと書込ツールを同じ変更で確認し、必要なコード・テスト・手順を一緒に更新する。

| 変更する箇所 | 合わせて確認する箇所 |
|---|---|
| Flash/RAM配置、ベクタ位置、イメージ識別子、起動メタデータ、CRCや確定語 | [アプリリンカ](../../STM32G474XX_FLASH.ld)、[ブートリンカ](../../Boot/boot.ld)、[更新契約](../../Boot/update_protocol.h)と[実装](../../Boot/update_protocol.c)、[イメージ検査](../../Script/fw_image.py)、[ST-Link書込](../../Script/flash_firmware.py)。配置変更時はアプリのVTOR設定、ELFロード範囲、ページ消去境界も確認する |
| ブート本体、ブートが共有する設定などのソース、コンパイラ・リンク条件 | [ブートビルド](../../Boot/CMakeLists.txt)の成果物を配布済みブートとバイト比較する。通常更新は実機ブートと同じバイナリを要求するため、差があれば対象構成の`initial_flash.ps1`でブートとアプリをそろえる手順を変更内容に明記する |
| 設定領域の位置・サイズ、設定レコード形式・移行 | [設定定義](../../Core/Dual/dual_settings.h)と[読込み・保存](../../Core/Dual/dual_settings.c)、ブート側の設定読込み、書込ツールのバックアップ範囲を確認する。書込前後のバイト一致と、新FWでの旧設定読込み・移行をそれぞれ検証する |
| MCU容量、バンク構成、起動オプション、ST-Link結線や接続方法 | [初回基板準備](../../Script/firmware_tools/initial_board.py)、[書込入口](../../Script/flash.ps1)、[プローブ排他](../../Script/firmware_tools/probe_access.py)を確認する。対象基板で物理バンクの読出し、退避、設定照合を確認する |
| ビルド成果物の名前・出力先・構成 | [CMake](../../CMakeLists.txt)、[ビルド](../../Script/build.ps1)、[書込入口](../../Script/flash.ps1)、[初回入口](../../Script/initial_flash.ps1)の組合せを確認する |
| CAN更新のID・フレーム形式・状態遷移 | [ブート側の更新処理](../../Boot/boot_main.c)と[更新契約](../../Boot/update_protocol.h)、[CAN更新ツール](../../Script/can_fw_update.py)、[CAN仕様](../can_protocol.md)を確認する |

ホストでは対象構成をビルドし、`uv run powershell -NoProfile -ExecutionPolicy Bypass -File Script/test_fw_update.ps1` で更新契約とイメージ検査を確認する。初回導入の変更では `uv run python -m unittest discover -s tests -p 'test_initial*.py'` も実行する。

ステア制御設定の形式・既定値・検証範囲はブートとアプリで共有する。設定コードを変更したときはブートBINも確認する。配布済みブートと一致しない基板は `Script/initial_flash.ps1 -Configuration Release` でブートとアプリをそろえる。書込ツールの設定退避範囲 `0x0801D000` から12 KiBには旧形式とV6のA/Bレコードが収まる。

書込経路やブートとの互換性に影響する変更は、対象実機で影響する入口を検証する。ST-Linkでは初回導入またはブート更新、同じブートでの通常更新、書込照合、設定保持、リセット後の起動を確認し、結果を記録する。ブート不一致の拒否と復旧の例は[実機確認記録](../records/2026-11/initial_flash_20261118.md)を参照。

## 通信とログ

標準の更新入口は上記ST-Link方式。CAN更新はV4用`Script/can_fw_update.py`を使い、対象を対応する更新モードへ移してhardware/V3/TARGETを確認する。通常CAN無効・監視状態のままで更新要求を受け付けるとは扱わない。アダプターの競合、CANRushの接続・初期化と混在バス条件を確認してから使用する。
OFW対応ブートを導入する場合は基板ごとにST-Linkで `Script/initial_flash.ps1 -Configuration Release` を実行する。ブートの+0x20Cに `OFW2` があると、アプリの版照会で能力bit 0が返る。未対応のブートでも新版アプリはV4方式で更新できる。アプリの+0x400に `FWVR` と[リンク時の日付と版](../../../../doc/firmware_update.md#fwバージョンの更新)を記録する。CRC32Cは起動時に一度だけアプリ全体から計算される。ブート更新後は設定の一致、起動、版照会、CAN更新後のCRCを確認する。

詳細は[通信](../can_protocol.md)。旧1ステア更新文書のnode・形式を現行契約として採用しない。

GUI/CLIの永続ログは既定で `%LOCALAPPDATA%/dual-debug/logs/`、UART別受信は指定先へ保存する。[ログ手順](logging.md)を参照。
FWバックアップ・ST-Link排他/所有記録は`Script/log/`、補助ツールの従来ログは`Tool/log/`等に残る。
既存の測定記録は元の場所に保全する。配置は[Script](../../Script/README.md)と[Tool](../../Tool/README.md)を参照。
実機試験にはFWコミット、ビルド条件、対象軸、設定、ログ、結果、残課題を残す。

文書の更新時は `uv run python Script/check_docs.py` でリンクと主要なプロトコル値を確認する。
