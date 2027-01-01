# Atlas 0番のRTT初期校正エラー音と通常更新手順

- 作業日　2027-01-02
- セットアップ　Windows、robots eaec1b2から変更、STM32CubeCLT 1.21、ホストClang、uv、OpenOCD、A7Z atlas-00、J15、Atlas 0番MainにST-Link、ステア2枚v5（0F075B4D）、Power v2（8C50D327）、SW7=0。
- [一覧](../../work_log.md)・[直前の接地試験](2027-01-02-atlas-reseek-travel.md)・[ブザー仕様](../../../atlas/main/doc/drivers.md#ブザー)・[更新手順](../../firmware_update.md#cubie-a7zから全基板をspiで更新する)

## 変更

- Atlas MainのRTT `init` 中にステアが原点探索失敗を通知した場合、停止後のログ回収中にも2200 Hzの連続警報が鳴っていた。v54ではステアのバスと軸番号、共通エラーのコード4を照合して、この経路の警報を抑える。停止で周辺給電を切った後のCAN未受信などでも鳴らさない。Faultラッチ、走行禁止、表示と停止指令の処理を維持。原因不明の異常や通常操作時の警報を一括消音しない。AtlasのステアとRTT校正に固有のため、Orionは変更していない。
- 利用者の指定により、対応ブート導入済みのAtlasの通常のA7Z／J15更新は、PCから停止と給電を確認できれば毎回の浮上固定や確認操作を依頼しない。初回導入や実際の駆動確認は別の手順を維持する。Mainの更新受付条件は変更していない。
- ドライバー仕様、実機確認手順、実装計画、共通の更新手順を更新。従来の校正・ブザー試験記録は当時の版の比較に用いる。保管移動なし。

## 確認

- `uv run --locked python Script/test_drivers.py` 合格。CANの原点探索失敗を模擬し、RTT操舵校正中のみ両バス停止とFault保持、PWM消音を確認。停止指令後・帰還途絶後も500 ms無音、低電圧音と別のセンサー異常による警報、RTT外の通常の原点探索失敗警報を確認。実機で故意にFaultを起こす試験はしていない。
- `Script/build_atlas.ps1` でMain v54のA/Bをビルド。RTTで入力元なし、ボタンなし、SW7=0、4輪の新しい帰還と停止、電流指令ゼロ、約24.7 Vを確認。OpenOCD終了後に対象Mainのみで版照合・更新。B（v53、2AE11CAC）からA（v54、0CDA5DAC、119984 bytes）へ移行し、仮起動後の確定、再照合のSAME、停止応答10件を確認。
- 最後にST-Link経由で両ステア起動、state=0、cal=0、range=0、esc=F、全輪0 rpm・電流指令ゼロを確認。OpenOCD終了。更新後に駆動はしていない。更新記録は `runtime/2027-01-02/atlas00/observer/seek/v5/main54-*.log`。ホスト試験は `atlas/main/build/test54.log`。
