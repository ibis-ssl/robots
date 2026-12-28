"""TideSense Stereo 搭載検討モデル。基線以外の寸法は仮定。models.md 参照。"""
from pathlib import Path

import cadquery as cq


def build():
    camera = cq.Assembly(name="TideSense_Stereo")
    black = (0.058, 0.061, 0.078)
    dark = (0.14, 0.15, 0.18)
    steel = (0.76, 0.75, 0.74)
    gold = (0.86, 0.64, 0.26)

    def add(name, part, rgb):
        camera.add(part, name=name, color=cq.Color(*rgb))

    def box(x, y, z, w, h, d):
        return cq.Workplane("XY").box(w, h, d).translate((x, y, z))

    def cylinder(x, z, radius, length):
        return cq.Workplane("XY", origin=(x, 0, z)).circle(radius).extrude(length)

    # +X は正面から左。取付穴径・位置は写真から推定、カードとケーブルは別扱い。
    holes = [(x, y) for x in (-33.3, 33.3) for y in (-10.8, 10.8)]
    pcb = box(0, 0, 0.8, 72, 27, 1.6).edges("|Z").fillet(2.5)
    add("PCB", pcb.faces(">Z").workplane().pushPoints(holes).hole(2.3),
        (0.025, 0.42, 0.29))
    pads = cq.Workplane("XY").pushPoints(holes).circle(1.85).circle(1.15).extrude(-0.04)
    add("Mount_pads", pads, gold)

    # 固定耳と鏡筒を簡略化。ガラスは球面の一部とし、先端を Z=-22 に合わせる。
    for side, x in (("L", 25), ("R", -25)):
        sign = 1 if x > 0 else -1
        foot = box(x, 0, -2.2, 16, 16, 4.4).edges("|Z").fillet(0.5)
        tab = box(x - sign * 9.5, 0, -2.2, 6, 3.6, 4.4)
        tab = tab.edges("|Z").fillet(1.79)
        foot = foot.union(tab).cut(cylinder(x - sign * 10.7, -5, 0.72, 6))
        add(side + "_holder", foot, black)
        add(side + "_socket", cylinder(x, -10.5, 7.6, 6.1), dark)
        add(side + "_neck", cylinder(x, -12, 6, 1.5), black)
        add(side + "_flange", cylinder(x, -13.5, 10.9, 1.5), dark)
        barrel = cylinder(x, -21.5, 11, 8).faces("<Z").edges().chamfer(0.25)
        barrel = barrel.cut(cylinder(x, -22, 9.6, 3.5))
        add(side + "_barrel", barrel, black)
        ring = cq.Workplane("XY", origin=(x, 0, -20)).circle(9.6).circle(8.5).extrude(1.5)
        add(side + "_bezel", ring, dark)
        # 円半径8.5、矢高3.5の球冠。
        radius = (8.5**2 + 3.5**2) / 7
        sphere = cq.Workplane("XY", origin=(x, 0, radius - 22)).sphere(radius)
        add(side + "_glass", sphere.intersect(cylinder(x, -23, 9, 4.5)), (0.09, 0.10, 0.24))

    # 上辺に USB-C と microSD スロット。開口は挿抜方向を示すための近似。
    usb = box(-3.5, 9.8, -1.65, 9, 8, 3.3).edges("|Y").fillet(1.5)
    hollow = box(-3.5, 10.8, -1.65, 8.35, 6.5, 2.56).edges("|Y").fillet(1.22)
    add("USB_C_shell", usb.cut(hollow), steel)
    add("USB_C_tongue", box(-3.5, 10.3, -1.65, 6.6, 5.5, 0.62), black)
    slot = box(8.1, 9.1, -0.85, 12.8, 8.8, 1.7).edges("|Y").fillet(0.2)
    add("microSD_shell", slot.cut(box(8.1, 10, -0.85, 11.4, 8, 1.2)), steel)
    for i in range(8):
        add(f"SD_pad_{i}", box(4.25 + i * 1.1, 8, -0.3, 0.5, 4, 0.1), gold)

    add("Processor", box(0, 0, -0.65, 8, 8, 1.3).edges("|Z").fillet(0.2), dark)
    add("Crystal", box(-7, -3, -0.6, 2, 2.5, 1.2).edges("|Z").fillet(0.2), steel)
    add("Regulator", box(-7, 1.5, -0.6, 2.9, 2.2, 1.2), black)
    for i, (x, y) in enumerate([(7, 0), (8.5, 0), (10, 0), (7, -5), (8.5, -5),
                                (-8, 5), (-9.5, 5), (-8, -8), (-6.5, -8), (-5, -8)]):
        add(f"SMD_{i}", box(x, y, -0.45, 0.9, 1.6, 0.9), (0.68, 0.49, 0.31))

    # 下辺の4極コネクタ。ピンと開口は概略。
    for i, x in enumerate((3, 9.5)):
        socket = box(x, -11, -1.45, 5.5, 4, 2.9)
        add(f"Serial_{i}", socket.cut(box(x, -12, -1.45, 4.7, 3, 2.1)), steel)
        for pin in range(4):
            add(f"Contact_{i}_{pin}", box(x - 1.5 + pin, -11.4, -1.45, 0.32, 1.8, 0.32), gold)

    # 背面実装は未確認。干渉確認用に高さ2.5mmと1.5mmの占有領域を設ける。
    add("Assumed_rear_IC", box(0, 0, 2.85, 18, 14, 2.5), dark)
    for i, x in enumerate((-21, 21)):
        add(f"Assumed_rear_parts_{i}", box(x, 0, 2.35, 12, 10, 1.5), dark)
    return camera


if __name__ == "__main__":
    build().export(str(Path(__file__).with_suffix(".step")))
