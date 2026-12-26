# Atlas Mainの走行時CAN帯域とSubのボール通知を確認

[CAN周期変更と再送導入](2026-12-27-atlas-sub-can-retry.md)前の記録。旧構成の帯域と光学試験の比較に用いる。

- 作業日　2026-12-27
- セットアップ　Windows開発PC、robots 4515e49、Atlas 0番機の構成、Sub通常版1798302977。COM167のみでUSB-CANなし。現行ソースと過去の受信ログから計算。今回の駆動、書き込み、設定変更なし。

[作業ログ一覧](../../work_log.md)・[CAN仕様](../../../atlas/main/doc/design/atlas_can.md)・[Subの判定試験](2026-12-27-atlas-sub-optics.md)

## 走行・操舵・ドリブラー動作の試算

各バス独立にClassic CAN、標準ID、1 Mbps。[既存の計算](../../../atlas/main/Tool/diagnostics/estimate_atlas_can.py)の classic_us に合わせ、IFSと最大スタッフ込みでDLC 2/4/6/8に75/95/115/135 µsを割り当てる。周波数×時間を10000で割ると使用率（%）。エラー、保守、キック、状態変更、追加再送は別枠。平均の空き時間から個々の遅延上限は決まらない。

| 内訳 | CAN1 | CAN2 |
| --- | ---: | ---: |
| C610帰還各1016 Hz×2、指令500 Hz（DLC8） | 34.182% | 34.182% |
| ステア指令・帰還各500 Hz（DLC8） | 13.500% | 13.500% |
| 基板制御10 Hz（DLC2）、温度1 Hz＋再試行2回（DLC6）、校正199 ms（DLC8） | 0.177% | 0.177% |
| Sub 0x204、0x214、0x240各1.5 ms（DLC8） | 27.000% | — |
| ドリブラー0x104、20 ms（DLC8） | 0.675% | — |
| 電源、マウス、給電指令 | — | 10.829% |
| 合計 | 75.53% | 58.69% |
| 余裕 | 24.47% | 41.31% |

[11月22日の独立採取](../../../atlas/main/doc/records/2026-11/c610_500hz_20261122.md)の Documents/CubeProjects/archive/4WS_MainFW/build/hardware/c610-500hz-20261122/can1.csv と can2.csv を全区間約13秒で再集計。C610帰還は各1012.9～1018.3 Hz、電源5種各164.3 Hz、マウス89.6 Hz、給電49.9 Hz。当時のCAN1にはSubの帰還がなく、停止区間も含むため実測合計は流用しない。現行電源のTIM1は72 MHz÷73、ループ当たり1000カウント。毎6ループに0x215/216/234各DLC4と0x224/244各DLC8、11ループに0x241 DLC6、Mainから0x010 DLC8を50 Hzで計上。

## 0x240を遅くする条件

[Subの送信](../../../atlas/sub/Core/Src/board.c)はAutoRetransmission無効で、can_sendはFIFOへの登録だけを確認する。[ST RM0440のDAR](https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=1963)では調停負けでも送信が取り消される。txdrop=0でも到達保証はない。IR0検出開始の500 µs後には定期枠があるが、IR1初報を失うと次は1.5 ms後。Mainの鮮度期限は200 msで、解除を落とすと古い検出状態が残る。

0x240のみ定期周期を6/10.5/15 msにするとCAN1は68.78/67.82/67.43%。イベント送信と再試行が合計毎秒N本なら別途最大0.0135×Nポイント。検出・解除・位置変更を即時通知し、保留中と完了をTXBRP/TXBTOで区別し、失敗時に古い状態を破棄して最新状態を期限付きで再送することを先に検討する。混在負荷で到着を検証するまでは現行周期を維持。既存の帯域設計比較と旧実測は当時の条件の記録として維持した。
