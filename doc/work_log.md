# 作業ログ

現行の開発や検証で再利用する記録を掲載します。仕様と操作手順は[全体構成](overview.md)から確認してください。

[記録と整理のルール](work_log_rules.md)・[保管一覧と移行元の記録](work_log/archive/README.md)

日付のない移行分は見出しが追加された日を掲載し、個別ログにその旨を記載しています。

| 日付 | 作業 |
| --- | --- |
| 2027-01-02 | [Atlas 0番のTX20UでUSB受信集約の待ち時間を短縮し、通信の安定性を検証](work_log/active/2027-01-02-atlas00-tx20u-latency.md) |
| 2027-01-02 | [Atlas 0番のTX20U単独運用でUDP往復を再測定し、前回の内蔵Wi-Fiと比較](work_log/active/2027-01-02-atlas00-usb-wifi-rtt.md) |
| 2027-01-02 | [Atlas 0番で起動時にTX20Uを優先し、接続失敗時の内蔵Wi-Fi復帰を確認](work_log/active/2027-01-02-atlas00-usb-wifi-first.md) |
| 2027-01-02 | [Atlas 0番のTX20U Nano/AをDKMSに登録して再起動後の自動ロードを確認](work_log/active/2027-01-02-atlas00-tx20u-dkms.md) |
| 2027-01-02 | [Atlas 0番でUSB 2.0のD+・D−を実測し、起動時の役割選択をMainから独立](work_log/active/2027-01-02-atlas00-usb-dpdm.md) |
| 2027-01-02 | [Atlas 0番のA7ZでMainに依存しないUSB給電判別の可否を確認](work_log/active/2027-01-02-atlas00-usb-power-path.md) |
| 2027-01-02 | [Atlas 0番のUSB 2.0再起動原因を調べ、機体給電時のHost自動選択を導入](work_log/active/2027-01-02-atlas00-usb-role.md) |
| 2027-01-02 | [Atlas 0番の内蔵Wi-FiとTX20U Nano/AのUDP往復を比較し、USBの自動判別を試験](work_log/active/2027-01-02-atlas00-wifi-compare.md) |
| 2027-01-02 | [Atlas 0番のCubie A7ZでUSB 2.0を一時的にHostに切り替えてTX20U Nano/Aを確認](work_log/active/2027-01-02-atlas00-tx20u.md) |
| 2027-01-02 | [Atlas・OrionのMain、ステア、BLDC、Sub、Powerの文書を点検し、specsの上流確認を追加](work_log/active/2027-01-02-board-document-audit.md) |
| 2027-01-02 | [開発ルールの適用範囲とGit手順、文書の更新先を整理](work_log/active/2027-01-02-development-docs.md) |
| 2027-01-02 | [Atlasステアv13で元の初期校正に電流指定と保護を適用](work_log/active/2027-01-02-atlas-original-homing.md) |
| 2027-01-02 | [Atlas 0番のv12接地校正で4軸完了](work_log/active/2027-01-02-atlas-ground-v12.md) |
| 2027-01-02 | [Atlas 0番の校正電流指定1.5 A・ADC保護1.8 A](work_log/active/2027-01-02-atlas-homing-trip1800.md) |
| 2027-01-02 | [Atlas 0番の初回Fault記録と1.8 A接地再試験](work_log/active/2027-01-02-atlas-fault-adc.md) |
| 2027-01-02 | [Atlas 0番の接地校正で電流設定を1.8 Aに変更](work_log/active/2027-01-02-atlas-seek1800.md) |
| 2027-01-02 | [Atlas 0番のCAN停止確認・校正中断検出と中立復帰の位置制御](work_log/active/2027-01-02-atlas-stop-center.md) |
| 2027-01-02 | [Atlas 0番の校正停止・再始動の切り分けと中立復帰の制御比較](work_log/active/2027-01-02-atlas-seek-isolation.md) |
| 2027-01-02 | [Atlas 0番の接地校正の再現性とメカ端への進入速度](work_log/active/2027-01-02-atlas-seek-repeat.md) |
| 2027-01-02 | [Atlas 0番の接地校正中に電流上限を1.5 Aに固定する試験](work_log/active/2027-01-02-atlas-seek-fixed-limit.md) |
| 2027-01-02 | [Atlas 0番の両方向の途中停止を考慮した初期校正](work_log/active/2027-01-02-atlas-both-ends.md) |
| 2027-01-02 | [Atlas 0番のG1再失速と角度ごとの負荷](work_log/active/2027-01-02-atlas-g1-stall.md) |
| 2027-01-02 | [Atlas 0番のRTT初期校正エラー音と通常更新手順](work_log/active/2027-01-02-atlas-rtt-quiet.md) |
| 2027-01-02 | [Atlas 0番の逆方向からの再探索と累積移動上限](work_log/active/2027-01-02-atlas-reseek-travel.md) |
| 2027-01-02 | [Atlas 0番の始動補助と逆方向からの再探索](work_log/active/2027-01-02-atlas-reseek.md) |
| 2027-01-02 | [Atlasの負荷追従式初期校正と0番機での検証](work_log/active/2027-01-02-atlas-seek.md) |
| 2027-01-02 | [Atlas 0番のステア受動負荷観測と浮上・接地比較](work_log/active/2027-01-02-atlas00-steer-load.md) |
| 2027-01-02 | [Atlasの初期角未知・多回転を維持する外乱推定式の接地校正案](work_log/active/2027-01-02-atlas-steer-observer.md) |
| 2027-01-02 | [Atlasの接地起動とステアの端探索を分離する案](work_log/active/2027-01-02-atlas-steer-ground.md) |
| 2027-01-02 | [MobileVisionの全件計測と最新位置優先の配信・GUI遅延補正](work_log/active/2027-01-02-mobilevision-delivery.md) |
| 2027-01-02 | [Atlas 0番の指令往復・発進応答とMobileVisionの遅延評価](work_log/active/2027-01-02-atlas00-latency.md) |
| 2027-01-02 | [Atlas 0番のMain v52でマウス距離と実加速度を再評価](work_log/active/2027-01-02-atlas00-v52-validation.md) |
| 2027-01-02 | [Atlas 0番のMain v52更新とMobileVisionへの改名・観測入力の自動選択](work_log/active/2027-01-02-atlas00-mobilevision.md) |
| 2027-01-02 | [Atlas 0番のMain v50・v51でマウス距離と実加速度を比較](work_log/active/2027-01-02-atlas00-mouse-validation.md) |
| 2027-01-02 | [Atlas 0番の加速度別手動走行とMain v51のマウス距離換算2倍補正](work_log/active/2027-01-02-atlas00-mouse-scale.md) |
| 2027-01-02 | [Atlas 0番のMain v50・Power v2更新と手動走行用Vision・マウス同時計測](work_log/active/2027-01-02-atlas00-manual-vision.md) |
| 2027-01-01 | [Orion 7番の0.36 m/sまでの直線往復と速度別の位置誤差](work_log/active/2027-01-01-orion7-speed36.md) |
| 2027-01-01 | [Orion 7番の倍速試験と1600 CPIマウス・車輪の速度別評価](work_log/active/2027-01-01-orion7-speed.md) |
| 2027-01-01 | [Orion 7番のPower v2更新と1600 CPIでのマウス再校正・4方位試験](work_log/active/2027-01-01-orion7-1600.md) |
| 2027-01-01 | [Orion 7番の光軸位置をCADで確認しMain v5の車輪・マウス補正を実機検証](work_log/active/2027-01-01-orion7-fw-odom.md) |
| 2027-01-01 | [Orion 7番の広域走行とマウス取付位置補正の検証](work_log/active/2027-01-01-orion7-wide.md) |
| 2027-01-01 | [Orion 7番の4方位で車輪 odom の補正を検証](work_log/active/2027-01-01-orion7-heading.md) |
| 2027-01-01 | [P20 Pro の縦横寸法補正と Orion 7番の Vision・マウス・車輪 odom 比較](work_log/active/2027-01-01-p20-odometry.md) |
| 2027-01-01 | [Pixel 8 Pro の縦横メジャーによる Y 方向の寸法補正](work_log/active/2027-01-01-pixel8-vertical.md) |
| 2027-01-01 | [Pixel 8 Pro のメジャーによる寸法補正と受信遅延の短縮](work_log/active/2027-01-01-pixel8-metrology.md) |
| 2027-01-01 | [Pixel 8 Pro の検出と通信復帰を安定化](work_log/active/2027-01-01-pixel8-stability.md) |
| 2027-01-01 | [Mobile Vision の Pixel 8 Pro 対応と実機試験](work_log/active/2027-01-01-pixel8-vision.md) |
| 2026-12-31 | [スマートフォン単眼の位置計測ツールを追加](work_log/active/2026-12-31-mobile-vision.md) |
| 2026-12-28 | [両機種のマウスとAtlas配置検討をmainに統合しOrion SubのESC設定経路を調査](work_log/active/2026-12-28-main-merge-esc.md) |
| 2026-12-28 | [Orion SubのCAN占有率削減とMainの通信監視を現作業ブランチに反映](work_log/active/2026-12-28-orion-sub-can.md) |
| 2026-12-28 | [Atlas L180の上部フレーム・回路台・天板の逃げ加工と開閉検証](work_log/active/2026-12-28-atlas-relief.md) |
| 2026-12-28 | [AtlasのA7Zを現行位置に固定したL180搭載案](work_log/active/2026-12-28-atlas-stack.md) |
| 2026-12-28 | [Atlas現行機でGNB 1700 mAhの出力側形状と交換軌跡を検討](work_log/active/2026-12-28-atlas-gnb.md) |
| 2026-12-28 | [Atlasのカメラ搭載前の電池交換と後退量の影響](work_log/active/2026-12-28-atlas-baseline.md) |
| 2026-12-28 | [Atlasのカメラを本体に固定しT3U Nano/Aで電池交換を再検証](work_log/active/2026-12-28-atlas-camera-fixed.md) |
| 2026-12-28 | [Atlasのカメラ側USB折り返しと電池交換経路の検証](work_log/active/2026-12-28-atlas-exchange.md) |
| 2026-12-28 | [L180のUSBを前向きにし電池交換用の空間を拡大](work_log/active/2026-12-28-atlas-usb-front.md) |
| 2026-12-28 | [Atlasの低位置L180とA7ZのUSB配線を仮配置](work_log/active/2026-12-28-atlas-usb.md) |
| 2026-12-28 | [Atlasの魚眼レンズ選定と電池クリアランスの再判定](work_log/active/2026-12-28-atlas-wide.md) |
| 2026-12-28 | [Atlasのステレオカメラ4候補をSTEP化して仮配置](work_log/active/2026-12-28-atlas-camera-models.md) |
| 2026-12-28 | [Atlasの前方カメラ搭載位置をOrionのFusionモデルと比較](work_log/active/2026-12-28-atlas-camera-fit.md) |
| 2026-12-28 | [Orion・AtlasのPowerとMainを1600 CPI・2 ms周期に変更しOrion SubのCAN通知を整理](work_log/active/2026-12-28-mouse-fw.md) |
| 2026-12-28 | [Orion・AtlasのマウスCAN周期と走行時の帯域余裕を試算](work_log/active/2026-12-28-mouse-can.md) |
| 2026-12-28 | [Orion Mainのマウス・車輪オドメトリと高速時の追跡限界を調査](work_log/active/2026-12-28-orion-mouse-odom.md) |
| 2026-12-28 | [Atlas・OrionのADNS-3080の分解能と距離比例性を調査](work_log/active/2026-12-28-adns3080.md) |
| 2026-12-27 | [Atlas 0番機の全5枚を日付・連番対応FWに更新し版を照合](work_log/active/2026-12-27-atlas-00-fw49.md) |
| 2026-12-27 | [Orion・AtlasのアプリFWにビルド日と基板別の連番を導入](work_log/active/2026-12-27-fw-version.md) |
| 2026-12-27 | [Atlas Mainのマウス表示をPowerへ移し分類7をCommandに変更](work_log/active/2026-12-27-atlas-main-oled-groups.md) |
| 2026-12-27 | [Atlas MainのOLEDにマウスオドメトリ、SPI異常累計、Subの版とCRCを追加](work_log/active/2026-12-27-atlas-main-oled.md) |
| 2026-12-27 | [Atlas SubからMainへESC温度と入力電圧を送信しOLEDに表示](work_log/active/2026-12-27-atlas-esc-display.md) |
| 2026-12-27 | [Atlas SubのCAN送信周期変更とボール・速度の再送確認](work_log/active/2026-12-27-atlas-sub-can-retry.md) |
| 2026-12-27 | [Atlas Mainの走行時CAN帯域とSubのボール通知を確認](work_log/active/2026-12-27-atlas-can-load.md) |
| 2026-12-27 | [Atlas Subの外光による誤検知対策と発光停止による応答試験](work_log/active/2026-12-27-atlas-sub-optics.md) |
| 2026-12-27 | [Atlas Subのボールなしでの誤検出を確認（ADC2のサンプリング時間比較を含む）](work_log/active/2026-12-27-atlas-sub-no-ball.md) |
| 2026-12-27 | [Atlas MainとステアのCAN更新時の再送処理を取り込み](work_log/active/2026-12-27-atlas-can-retry.md) |
| 2026-12-26 | [Atlasの基板設計元と統合後のFW参照先を更新](work_log/active/2026-12-26-atlas-paths.md) |
| 2026-12-26 | [Atlasの機構STEP追加と開発マスターからの共有手順](work_log/active/2026-12-26-github-push.md) |
| 2026-12-26 | [Orion_CM4の位置制御の改善の取り込み](work_log/active/2026-12-26-orion-position-control.md) |
| 2026-12-26 | [AtlasとOrionの基板プロジェクトの参照先を整備](work_log/active/2026-12-26-hardware-references.md) |
| 2026-12-26 | [旧リポジトリの開発終了とOrionのエンコーダー基板の確定](work_log/active/2026-12-26-legacy-archive.md) |
| 2026-12-26 | [球の色登録と背景色の除外](work_log/active/2026-12-26-background-colors.md) |
| 2026-12-26 | [PCライブ試行と共通座標の統一](work_log/active/2026-12-26-live-preview.md) |
| 2026-12-26 | [ビューワーの共通座標に合わせた表示](work_log/active/2026-12-26-viewer-scale.md) |
| 2026-12-26 | [Orion 7番機のUSBカメラの実解像度切り替え](work_log/active/2026-12-26-v4l2-switch.md) |
| 2026-12-26 | [Orion CM4の省電力設定を初期導入に追加](work_log/active/2026-12-26-cm4-install.md) |
| 2026-12-26 | [Orion 7番機のCM4電力試験](work_log/active/2026-12-26-cm4-power.md) |
| 2026-12-26 | [Atlas 0番機のカメラ処理と温度制御](work_log/active/2026-12-26-atlas-camera.md) |
| 2026-12-26 | [Orion 7番機の撮影範囲と速度比較](work_log/active/2026-12-26-camera-geometry.md) |
| 2026-12-26 | [Orion 7番機のCM4移行とMain更新](work_log/active/2026-12-26-orion-07.md) |
| 2026-12-26 | [Atlas 0番機のA7Z移行](work_log/active/2026-12-26-atlas-00.md) |
| 2026-12-26 | [機体統合後の通信仕様とcraneの参照確認](work_log/active/2026-12-26-specs-crane.md) |
| 2026-12-26 | [AtlasのSPI専用化と機体上の配置](work_log/active/2026-12-26-atlas-spi.md) |

## 基板別の記録

統合時に基板別に整理した記録です。新しい作業は基板に関するものもこのページの先頭の表に登録します。

| 日付 | 作業 |
| --- | --- |
| 2026-12-26 | [Atlas Subの単体起動確認](work_log/active/2026-12-26-atlas-sub-bringup.md) |
| 2026-12-26 | [Atlas MainのJ15更新と再転送](work_log/active/2026-12-26-atlas-main-j15-update.md) |
| 2026-12-26 | [Atlas MainのDualSenseの補機指令](work_log/active/2026-12-26-atlas-main-aux.md) |
| 2026-12-25 | [Atlas MainのSubのCAN更新](work_log/active/2026-12-25-atlas-main-sub-update.md) |
| 2026-12-25 | [Atlas MainのSPI2の接続と転送試験](work_log/active/2026-12-25-atlas-main-spi.md) |
| 2026-12-25 | [Atlas MainのJ15の指令・帰還とSubの応答](work_log/active/2026-12-25-atlas-main-j15-control.md) |
| 2026-12-20 | [Atlasステアの互換ブートとRESET応答](work_log/active/2026-12-20-atlas-steer-reset.md) |
| 2026-12-19 | [Atlasステアの温度・電圧帰還と校正通知](work_log/active/2026-12-19-atlas-steer-temp.md) |
| 2026-12-18 | [Atlasステアの操舵方向の確認](work_log/active/2026-12-18-atlas-steer-atlas-steer-direction.md) |
| 2026-12-17 | [Atlasステアの単体CANとID 1のLED・Duty](work_log/active/2026-12-17-atlas-steer-id1-duty.md) |
| 2026-12-17 | [Atlas Mainの公開コマンドの起動確認](work_log/active/2026-12-17-atlas-main-tools.md) |
| 2026-12-13 | [Atlas Mainの駆動状態通知](work_log/active/2026-12-13-atlas-main-drive-status.md) |
| 2026-12-04 | [Atlas Mainの診断ツールとセンサーの確認](work_log/active/2026-12-04-atlas-main-dualsense-dpad.md) |
| 2026-12-04 | [Atlas MainのRTTによる駆動・操作試験](work_log/active/2026-12-04-atlas-main-main-rtt-10a.md) |
| 2026-12-03 | [Atlasステアの初期化上限と中立移動PID](work_log/active/2026-12-03-atlas-steer-atlas-init-limits.md) |
| 2026-11-22 | [Atlas MainのRTTによる駆動・操作試験](work_log/active/2026-11-22-atlas-main-main-rtt-accel-ff.md) |
| 2026-11-22 | [Atlas MainのC610とモーターの駆動評価](work_log/active/2026-11-22-atlas-main-c610-500hz.md) |
| 2026-11-21 | [Atlas Mainの診断ツールとセンサーの確認](work_log/active/2026-11-21-atlas-main-boot-board-reset.md) |
| 2026-11-21 | [Atlas MainのデバッグUARTの表示](work_log/active/2026-11-21-atlas-main-debug-uart.md) |
| 2026-11-21 | [Atlas MainのステアのFault調査と更新](work_log/active/2026-11-21-atlas-main-steer-fault-capture.md) |
| 2026-11-21 | [Atlas MainのRTTによる駆動・操作試験](work_log/active/2026-11-21-atlas-main-main-rtt-gui.md) |
| 2026-11-21 | [Atlas MainのCAN2での電源接続](work_log/active/2026-11-21-atlas-main-power-on-can2.md) |
| 2026-11-21 | [Atlas MainのC610とモーターの駆動評価](work_log/active/2026-11-21-atlas-main-c610-baseline.md) |
| 2026-11-20 | [AtlasステアのC610の通信と速度表示](work_log/active/2026-11-20-atlas-steer-c610-can-timing.md) |
| 2026-11-19 | [Atlasステアの操舵ゲインとパラメーター](work_log/active/2026-11-19-atlas-steer-steering-gain-live.md) |
| 2026-11-19 | [AtlasステアのC610の通信と速度表示](work_log/active/2026-11-19-atlas-steer-c610-gui-speed.md) |
| 2026-11-18 | [Atlasステアの初回書き込みと2基板のCAN接続](work_log/active/2026-11-18-atlas-steer-atlas-can-fw.md) |
| 2026-11-14 | [Atlasステアの電流計測と電流制限](work_log/active/2026-11-14-atlas-steer-drv8231a-current-regulation-review.md) |
| 2026-10-10 | [Orion BLDCのビルドと解析DB](work_log/active/2026-10-10-orion-bldc-build.md) |
| 2026-08-27 | [Orion電源基板の昇圧中のOTAと復帰](work_log/active/2026-08-27-orion-power-ota.md) |
| 2026-08-27 | [Orion Subのブート書き込みと更新照合](work_log/active/2026-08-27-orion-sub-ota.md) |
| 2026-08-27 | [Orion BLDCのブート書き込みと更新照合](work_log/active/2026-08-27-orion-bldc-ota.md) |
