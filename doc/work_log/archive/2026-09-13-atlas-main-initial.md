# Atlas Mainの初期構成とドライバ

- 作業日　2026-09-13
- セットアップ　4WS_MainFW、STM32G474、初期構成とドライバ
- 保管理由　基板統合前の構成・手順の記録

[保管一覧](README.md)

## 作業記録

### CAN・UART4・ブザー・ADCユーザーSW（2026-09-13）

- Debug／Releaseとも`build.ps1`の`-Rebuild`付きでクリーンビルド成功。
- 新規の`build/drivers-check/Debug`と`build/drivers-check/Release`でCMake構成からビルド、bin／hex生成まで成功。
- Debug: Flash 48,080 byte、RAM 9,232 byte。Release: Flash 27,532 byte、RAM 9,224 byte。
- `python ./Script/test_drivers.py`がClang 17.0.6で成功。CANの満杯・順序・2バス・受信長、UARTのバッファ保持・容量・エラー復帰、ADC有効性、SW境界、全1～20000 Hz、時刻周回、電源形式・片側受理を検証。
- `.ioc`とADC/FDCAN生成初期値、UART4 baudrate、追加IRQ入口6個の単一定義をソース照合で確認。
- CubeMX本体による再生成、ST-Link接続・書き込み、実機の波形・通信・ボタン操作は未実施。

### ユーザーコード配置名の見直し（2026-09-13）

`Application/`への配置変更後、`build.ps1 -Configuration Debug -Rebuild`と`build.ps1 -Configuration Release -Rebuild`が成功しました。新規の`build/application-check/Debug`と`build/application-check/Release`でも構成からビルド、bin／hex生成まで確認しました。ソースの処理内容と生成コード・`.ioc`は変更していません。実機検証は未実施です。

### コード階層・GPIO APIの追加（2026-09-13）

- `build.ps1 -Configuration Debug -Rebuild`と`build.ps1 -Configuration Release -Rebuild`が成功。
- 新規の`build/architecture-check/Debug`と`build/architecture-check/Release`でもCMake構成からビルド、bin／hex生成まで成功。
- `board_gpio.c`のコンパイルを両構成で確認。未使用関数はリンク時に除去されるため、使用量はDebugがFlash 24,868 byte、ReleaseがFlash 14,180 byte、RAMは両構成2,744 byteのまま。
- 新規構成時には、検証コマンドで指定した`CMAKE_SIZE`がプロジェクトで未使用とのCMake警告あり。ビルドは成功。
- GPIOの有効極性、実端子の入力・出力、LED点灯は未検証。基板への書き込み・接続・動作試験は未実施。
- CubeMX生成コードと`.ioc`は変更していない。

### 初期プロジェクトの確認

2026-09-13にWindows PowerShell 5.1で次を確認しました。

- Debugビルド成功: Flash 24,868 byte、RAM 2,744 byte
- Releaseクリーン再ビルド成功: Flash 14,180 byte、RAM 2,744 byte
- `build_and_flash.ps1`のRelease／`-DryRun`／`-Serial`実行成功
- `flash.ps1`の`-List`、`-ConnectOnly`、`-NoReset`を`-DryRun`で確認

この確認ではST-Linkへの接続、実機書き込み、周辺機能の動作試験は行っていません。現在は`.gitignore`を用意し、ローカルGitリポジトリを初期化済みです。ブランチは`main`、リモート`origin`は`https://github.com/ibis-ssl/4WS_MainFW.git`に設定しています。
