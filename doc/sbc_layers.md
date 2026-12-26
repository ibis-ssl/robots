# Orion・AtlasのSBC全体構成と処理層

SBC内の処理を6層に分けて示します。指令は第1～3層から第4層のMain通信へ進みます。帰還は第4層から第5・6層へ渡され、次の制御にも使われます。

![PCと各機体のSBCではUDPで指令と帰還を送受信する。Mainとの通信にはOrionでUART、AtlasのCubie A7ZでSPIを使う。](figures/sbc-flow.svg)

[全体構成図をPDFで開く](sbc_layers.pdf)
