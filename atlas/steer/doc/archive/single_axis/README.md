# 旧1ステア駆動の参考資料

**現在の正はDualDCMotorDriver_V4の1基板2ステア（M0/M1）。**
以下は旧1ステア前提の仕様・設計・手順を、調査と経緯比較のためだけに保存したもの。
本文の「現行」「確定」「通常」は当時の構成を指し、現在の運転条件や書込手順を定義しない。
旧配線、単軸状態、設定形式、CAN ID/更新形式、電流・時間・角度の値をV4へそのまま適用しない。

現行の[文書一覧](../../overview.md)、[FW仕様](../../fw_spec.md)、[開発手順](../../guides/development.md)を使用する。
保存した本文は新仕様に置き換えず、参考注記と移動に伴うリンクだけを整える。

| 参考資料 | 当時の対象 |
|---|---|
| [全体像](overview.md) | 旧1軸全体像と2軸移行時の追補が混在した旧入口 |
| [FW仕様](fw_spec.md) | 1基板1ステアの目標仕様 |
| [アーキテクチャ](architecture.md) | 旧タイマー・SPI・ピン・単軸状態 |
| [CAN](can_protocol.md) | 旧単軸ID・payload |
| [機構パラメーター](mechanical_parameters.md) | 旧探索・角度・キャリブレーション条件 |
| [保守GUI](maintenance.md) | 旧個体設定とRTT形式 |
| [実装計画](implementation_plan.md) | 旧1軸の実装・統合作業 |
| [開発手順](development.md) | 旧ツール・旧設定・旧試験条件 |
| [自動キャリブレーション仕様](design/encoder_calibration.md) | 旧単軸専用GUIとRTT |
| [キャリブレーション実装手順](design/encoder_calibration_implementation.md) | 旧単軸キャリブレーション工程 |
| [更新設計](design/fw_update.md) | 旧更新形式・対象識別 |
| [1輪実機ブリッジ](design/chassis_sim_hardware_bridge.md) | 旧操舵基板1台＝1軸を前提とする案 |

さらに初期の調査・動作確認は[保存記録一覧](../README.md)。実機の履歴ログは元の保存場所を維持する。
