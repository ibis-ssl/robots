# F303 sub アプリケーションブートローダー

## 目的

STM32内蔵System Memory bootloaderを使わず、基板固有の安全IOを維持したままCAN経由更新できる常駐bootloaderを置く。安全IO、metadata、CRC32C、通常アプリへのjump、OFW-CAN v2受信とFlash更新を実装している。

## OFW-CAN v2

- command ID: `0x610`
- data ID: `0x480`～`0x4FF`（下位7 bitをsequenceとして使用）
- Sub response ID: `0x654`、node ID: `4`
- 1 chunk: 最大896 byte（128 frame × 7 byte）
- payload byte 0: chunk token、byte 1～7: image data
- 896 byte固定bufferと128 bit bitmapで順不同格納し、重複frameは無視する
- bxCAN hardware FIFO0を空になるまでdrainし、32 frame software ring FIFOへ格納する
- hardware overrunまたはsoftware FIFO overflow時はchunkを破棄してsequence errorを返す
- chunk CRC32C一致後だけFlashへ書込み、全体CRC32C一致後だけmetadataをconfirmedにする
- 同一session、sizeの`BEGIN`と同一offsetの照会は冪等に処理する

## Flash配置

| 領域 | アドレス | サイズ |
| --- | --- | ---: |
| Bootloader | `0x08000000`～`0x08003FFF` | 16 KB |
| Application | `0x08004000`～`0x0801F7FF` | 110 KB |
| Metadata | `0x0801F800`～`0x0801FFFF` | 2 KB |

通常アプリのVTORは`0x08004000`。metadataのmagic、形式、状態、base、size、metadata CRC32C、初期MSP、Reset_Handler、application CRC32Cが全て正常な場合だけjumpする。

## 更新中の安全IO

- TIM3をperipheral resetしclock disableする。
- PB0（dribbler ESC）とPB1（servo）をGPIO Output Lowへ固定し、PWM pulseを出さない。
- PC13～PC15、PA0/PA6/PA7、PB6/PB13/PB14は現行`MX_GPIO_Init()`と同じOutput Low。
- PA3/PA8、PB12/PB15は現行どおりInput pull-up。
- PA13/PA14はSWDを維持する。
- その他のbonding済みpinはAnalog no-pullに設定する。通常起動と更新待ちの分岐は[ブート時の更新判定](overview.md#ブート時の更新判定)を参照する。

## ビルド

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Script\build_bootloader.ps1 -Rebuild
powershell -NoProfile -ExecutionPolicy Bypass -File .\Script\build_application.ps1 -Configuration Debug -Rebuild
```

## 初回導入

対象のSub側ST-Linkのシリアル番号を `$subProbeSerial` に設定し、接続先と照合する。2台接続時は必ず指定する。最初は`-Execute`なしで128 KB FlashとOption Bytesを退避する。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Script\install_sub_bootloader.ps1 `
  -Configuration Debug `
  -ProbeSerial $subProbeSerial
```

backup確認後だけ`-Execute`を付ける。Device IDがF303xB/Cの`0x422`でなければ書込み前に中止する。

## 書き込み時の注意

STM32CubeProgrammer 2.22.0ではF303の複数page範囲消去が失敗し、全消去直後の大容量programでもbit不一致が発生した。通常更新と初回導入の両方で、applicationサイズから使用pageを算出し、page番号を列挙した1回の消去後にapplicationをprogramする。列挙消去が失敗した場合のみ個別消去へfallbackする。128 KB統合BINはアドレス誤配置も確認されたため使用禁止とする。

[Orion Subの初回導入と故障注入](../../../doc/work_log/archive/2026-08-25-orion-sub-boot.md)
