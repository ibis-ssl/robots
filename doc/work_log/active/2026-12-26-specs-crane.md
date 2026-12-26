# 機体統合後の通信仕様とcraneの参照確認

- 作業日　2026-12-26
- セットアップ　robots、specs、craneの通信定義とヘッダー
- 記録元　[5ba59006](https://github.com/ibis-ssl/robots/commit/5ba590067e01c8f876e40065c033d4a671055ecd)

[作業ログ一覧](../../work_log.md)

## 作業記録

[specs #39](https://github.com/ibis-ssl/specs/pull/39)をマージし、参照を `e488e3e` に更新した。AtlasのMain接続はCubie A7ZとMainのJ15をSPI2で結ぶ構成に統一した。通信識別子 `ATLASJ13` は維持した。Orionの位置目標はCM4で、Atlasの位置目標はcraneで速度指令へ変換する。設定パケットのv2とv3の説明も実装に合わせた。

[crane #1694](https://github.com/ibis-ssl/crane/pull/1694)では同じspecsを参照し、仕様差分の確認手順を追加した。craneとSBCとOrion Mainで指令の先頭25項目の列挙定義が一致し、craneとSBCでは続く位置目標など6項目も一致した。拡張フラグの定義範囲は異なるため、ヘッダー全体の一致は前提にしない。

WSLで `cm4/build.sh` と配備・更新関連のテスト、Windowsで帰還・機体設定の19件、craneのレイアウト生成の3件が通った。実機とROS 2を組み合わせた試験は実施していない。craneのシミュレータの固定タグは変更していない。

単独版robot-managerと専用のComposeファイルを削除した。crane内蔵版の動作は変更していない。
