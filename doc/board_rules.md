# 基板別の開発ルール

[共通の開発手順](development.md)・[作業ログの記録と整理](work_log_rules.md)・[作業ログ一覧](work_log.md)・[保管一覧](work_log/archive/README.md)

## 全基板

- 作業開始時にrobotsのルートで `git status --short --branch` を確認し、他の作業の差分を保持する。各基板のビルド・書き込みコマンドは、特記がなければ対象基板のフォルダで実行する。Gitとspecsの操作はrobotsのルートで実行する。
- 対象MCUの処理周期を優先する。ソースの冒頭に機能と責務を記し、文書と説明コメントは日本語・UTF-8で書く。CubeMX生成ファイルは原則として `USER CODE BEGIN` と `USER CODE END` の間を編集する。再生成後は設定ファイル、ピン、クロック、DMA、割り込み、周辺機能と生成差分を照合する。
- コード・ビルド設定・リンカを変更したら対象を[ビルド](overview.md)して成功を確認する。PowerShellの変更は構文検査も実施する。Flash配置・更新経路の変更では、ブート、アプリ、メタデータ、設定保持、復旧手順を合わせて確認する。
- 実機試験では対象基板・プローブ・接続・指令元・停止方法を確認する。駆動指令の送信元は一つに絞る。CPUを止めるSWD読み取りは駆動・周期計測の終了後に限る。
- 現行仕様と手順は基板側で更新し、新規作業は[共通の個別ログ](work_log_rules.md)へ記録する。機種・基板・号機・軸・バス・指令元、FWの版と未コミット差分、ビルド構成、成果物、設定、試験方法、停止・復帰後の状態を該当範囲で残す。実駆動、無出力試験、モック、利用者の報告を区別する。測定値には単位と条件を付ける。生データ・波形・バックアップは取得場所を保ち、必要な抜粋・保存先・ハッシュを記録する。
- 過去の報告は測定時の条件を保つ。仕様変更時は個別ログと基板側の参照先を点検し、前提が変わったものを保管に移す。課題は機種側の実装・検証計画があればそこにも反映する。

## Atlas Main

[開発手順](../atlas/main/doc/development.md)・[文書管理](../atlas/main/doc/README.md)・[実装と検証計画](../atlas/main/doc/implementation_plan.md)

- STM32G474のユーザーコードは `Application/` に置き、基板直下のCMakeに登録する。CubeMX管理のCMakeと生成コメントを維持する。TIM6の500 Hz割り込みにはメインループ専用APIや同期待ちを持ち込まない。[割り込みの分担](../atlas/main/doc/drivers.md)と[Atlas CAN](../atlas/main/doc/design/atlas_can.md)を確認する。
- CMakeやツールチェーンを変えたらDebug・Releaseをクリーンな構成でも確認する。通信・停止処理はホスト試験も実施する。開発用コマンドは `Script/`、診断GUI・解析は `Tool/` に置く。公開コマンドの起動、引数、ロックファイルと依存関係を確認する。

## Atlasステア

[開発・更新](../atlas/steer/doc/guides/development.md)・[文書管理](../atlas/steer/doc/README.md)・[実装と検証計画](../atlas/steer/doc/implementation_plan.md)

- DualDCMotorDriver_V4のM0・M1を対象にする。旧1軸の配線・CAN・設定値を流用しない。制御処理の追加時は割り込み時間を確認する。Flashや設定の変更では[書き込みツールの確認項目](../atlas/steer/doc/guides/development.md#fw変更時のflashツール確認)に従う。
- AIによる実駆動試験では[操作手順](../atlas/steer/doc/guides/debug_gui_cli.md)に従い、CLIに `--automatic-test`、Pythonに `LiveBackend(..., automatic_test=True)` を指定する。30秒の冷却待ちは自動試験ツールで管理し、通常CLI・GUI・FWには追加しない。
- GUIは両軸の状態と操作の対応を優先し、同時に比較する項目を近くに置く。機能の確認と精度・温度・耐久の評価を区別する。

## Atlas Sub

[開発環境](../atlas/sub/README.md)・[起動確認](../atlas/sub/doc/bringup.md)・[更新と復旧](../atlas/sub/doc/can-update.md)

単体試験用と通常運用のビルド、初回導入とアプリ更新を区別する。通常の転送経路はA7ZからMainのSPI2を経由する。CANの停止指令、タイムアウト、PWM出力、ESCの実回転は個別に確認し、テレメトリー未受信時のゼロを停止の実測値にしない。

## Orion Main

[Mainの開発文書](../orion/main/doc/overview.md)・[仕様の管理](../orion/main/doc/specs.md)・[ブート](../orion/main/doc/bootloader.md)

Cortex-M4Fの制御周期を優先し、同じ状態を複数のフラグで管理しない。[制御処理](../orion/main/doc/hw_control.md)と[UART](../orion/main/doc/uart_cm4.md)の変更は対応する内部仕様と一緒に更新する。実機では対象スロット、書き込み後の起動、周辺基板の応答を区別する。

## Orion BLDC

[制御・ビルド・検証](../orion/bldc/doc/overview.md)・[基板仕様](../orion/bldc/doc/hardware_spec.md)

組み込みCで実装し、C++固有の機能を混在させない。左右の基板IDとCAN接続を区別する。非回転I/O、起動、校正、保護動作、制御と通信の周期を該当範囲で確認する。

## Orion Sub

[実装とCubeMX再生成](../orion/sub/doc/overview.md)・[ブートと更新](../orion/sub/doc/bootloader.md)

対象MCUとFlash配置を確認し、初回導入と通常更新を区別する。リセット後の起動、CAN受信、ドリブラー・サーボの出力を確認し、未確認の項目を記録する。

## Atlas・Orionの電源とキッカー

[Atlasの実装](../atlas/power/doc/overview.md)・[Orionの実装](../orion/power/doc/overview.md)・[Atlasの基板仕様](../atlas/power/doc/hardware_spec.md)・[Orionの基板仕様](../orion/power/doc/hardware_spec.md)

- 両機種の変更を照合し、両方で確認する。STM32F303CBT6向けの組み込みCで実装し、C++固有の機能を混在させない。`orion_F303_boost_v3.ioc` と生成コードを照合する。
- メインループ、CAN割り込み、保護処理の実行時間を確認する。保護判定、PWM停止、電源出力無効化、IWDGを弱めない。保護動作を変更する場合は理由・故障時の挙動・検証方法を明記する。
- 各電源基板のフォルダで `powershell -NoProfile -ExecutionPolicy Bypass -File .\Script\build.ps1 -Configuration Debug` を実行する。実機のFlash書き込み、CAN送信、昇圧、キックなど実機状態を変える操作は利用者から明示的に依頼された場合だけ実施する。
- 制御・保護仕様は各基板の `doc/overview.md`、ピン・計測対象は `doc/hardware_spec.md`、操作とツールは各READMEに反映する。
