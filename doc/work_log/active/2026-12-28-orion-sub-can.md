# Orion SubのCAN占有率削減とMainの通信監視を現作業ブランチに反映

統合前の比較・試験記録。現在の組み合わせは[main統合時の版とCRC](2026-12-28-main-merge-esc.md)を参照。

- 作業日　2026-12-28
- セットアップ　Windows開発PC、study/atlas-camera-fit の e36ca1c、STM32CubeCLT 1.21.0、Python 3.13、Clang、WSL。実機接続・書き込み・駆動なし。

[作業ログ一覧](../../work_log.md)・[Sub仕様](../../../orion/sub/doc/overview.md)・[Main監視](../../../orion/main/doc/hw_control.md)・[Atlasの比較条件](2026-12-27-atlas-sub-can-retry.md)

## 反映範囲

study/adns3080 の3b32c4dからOrion SubとMainのSub通信監視を反映。マウス、Power、Atlasは変更なし。Mainは既発行のv2（1600 CPI対応）との混同を防ぐため次のv3とし、このブランチでは旧マウス換算を維持する。Mainを先に更新する。Subのコードと版は3b32c4dと同一。再ビルドでCRCが変わるため今回のBINで照合する。

AtlasのFDCANに対しOrionはbxCANのため固定メールボックスとTXOKを使う。ボールは15 ms周期と検出・位置変化時、速度はESC電文完了時と100 ms途絶時にゼロを1回。初回を含めTIM17の4割り込み以内で再試行する。電圧は100 ms周期で再送なし。OrionのESC解析・検出・PWM制御とデータ形式は維持。Mainでは0x240でも通信監視を更新する。

## 試験

- DebugのScript/build_application.ps1 -Rebuild（Sub v2、CRC32C 9675775A）、Script/build_slot_b.ps1 -Rebuild（Main v3、A 87D62134、B C514FF0B）が成功。各DebugのBINを別計算し一致。いずれもLOADセグメントのRWX警告あり。リンカ設定変更なし。
- python tools/test_orion_sub_can.pyで未送信再試行、成功時の停止、位置変化、最新値優先、再試行打ち切り、速度タイムアウトと電圧非再送を確認。WSLでOrion MainのScript/test_fw_confirm.pyも合格。
- 模擬12秒、ESC周期32 ms、状態変化・再送なしで800＋375＋120件。1 Mbps、DLC8、IFSとスタッフ上限込み135 µs換算でSubの3通知は旧72 MHz÷73÷501の26.58%から1.46%へ低下。実機のESC周期や通信エラーで変動する。実機起動、CAN占有率・通知遅延・版照会、PWMと停止復帰は未確認。
- Atlas Subの試験ログとOrion Subの旧更新ログは当時の測定・導入の記録として維持し、保管移動なし。
