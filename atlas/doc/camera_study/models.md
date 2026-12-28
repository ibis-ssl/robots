# Atlas搭載検討用カメラの形状根拠

2026-12-28。選択状態は作業PCのブラウザーで確認したもの。URLだけでは選択肢は固定されない。各候補は正面から見た写真と仕様に基づく検討用モデル。メーカー配布の完成品STEPは確認できなかった。取付用の穴加工・発注には図面照合が必要。

単位mm。全機種でXを基線、Yを上、−Zを光軸前方とし、原点は左右レンズ取付中心の中点、前面基板の部品面。正面から見て左が+X。機体のX回りに−25°回すと下向き25°。ケーブルは本体と別に検討する。

| ID | 商品・選択肢 | 仕様の根拠 | 仮定する主要寸法 |
|---|---|---|---|
| A | [1005009567122380](https://ja.aliexpress.com/item/1005009567122380.html) ELP-USB3D1080P02-V90 | [ELP](https://www.elpcctv.com/elp-4mp-3840x1080p-60fps-dual-lens-stereo-vision-usb-camera-with-m9-lens-117-degree-p-407.html) 80×16.5、M9、水平117°・垂直61° | [写真](https://www.elpcctv.com/bmz_cache/4/4c847db5d44217b4d82afbc45ba409ca.image.600x600.jpg)から基線60、ホルダー15角、鏡筒径11。突出19を仮定。USB-Cは上出し |
| B | [1005013428620476](https://ja.aliexpress.com/item/1005013428620476.html) ELP-U3GS0234C2L63-V100 | [ELP](https://www.elpcctv.com/elp-1200p-global-shutter-imu-stereo-usb30-camera-module-60fps-ar0234-no-distortion-lens-85-degree-p-797.html) 84.3×25、M12、水平85°・垂直60°。販売仕様表の大きい方85.2×25.4を使用 | 基線63、先端径16、突出25、基板2枚・間隔6、全厚約35を仮定。USB-Cは短辺横出し |
| C | [1005013598761212](https://ja.aliexpress.com/item/1005013598761212.html) ELP-USB3D1080P02-V83 | [ELP](https://www.elpcctv.com/elp-4mp-3840x1080p-60fps-synchronous-dual-lens-usb-camera-module-with-no-distortion-85-degree-lens-p-406.html) 80×16.5、水平80～85°。販売図の78×14は別仕様L180 | [写真](https://www.elpcctv.com/bmz_cache/e/e7cb24270424412061bb157158df19fb.image.600x600.jpg)から基線64、径15、突出15と仮定。USB-Cは上出し。Aとの基線差は未検証 |
| D | [TideSense Stereo](https://humpbacklab.com/en/tidesense.html) | [公式ストア](https://shop.humpbacklab.com/products/tidesense) OV9281モノクロ2眼、基線50、USB-C。[公開リポジトリ](https://github.com/HumpbackLab/tidesense)に機械CADは見当たらず、[公開ハード設計](https://oshwhub.com/brics-hospital-drone-team/project_hpetjiuj)は取得できず | [公式写真](https://raw.githubusercontent.com/HumpbackLab/tidesense/master/assets/tidesense-hardware.png)のレンズ中心間約890 pxを50として、遠近差を考慮して基板72×27、レンズ径22を想定。高さは不明のため突出22、背面部品を仮定。USB-CとmicroSDは上出し |

M12の規格だけでは外径・突出量は決まらない。Dは[EDATECの同系外形表](https://www.mouser.com/datasheet/2/1563/EDATEC_12_19_2024_ED_LENS_M12_230280_08_Datasheet-3537749.pdf)のED-LENS-M12-170183-08（φ21×21.97）を段付き鏡筒の寸法参考にした。実レンズ型番・取付規格・センサーからの距離を特定したものではない。AはM9のためM12で置換しない。
