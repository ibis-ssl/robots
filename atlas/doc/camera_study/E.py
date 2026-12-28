"""ELP-USB3D1080P02-L180 の搭載検討用近似モデル。根拠と仮定は wide.md 参照。"""
from pathlib import Path

import cadquery as cq


def build():
    camera = cq.Assembly(name="ELP_USB3D1080P02_L180")
    black = (0.085, 0.092, 0.110)
    dark = (0.15, 0.16, 0.18)
    steel = (0.70, 0.72, 0.74)
    gold = (0.81, 0.63, 0.30)

    def add(name, part, rgb):
        camera.add(part, name=name, color=cq.Color(*rgb))

    def box(x, y, z, w, h, d):
        return cq.Workplane("XY").box(w, h, d).translate((x, y, z))

    def cylinder(x, z, radius, length):
        return cq.Workplane("XY", origin=(x, 0, z)).circle(radius).extrude(length)

    # 基板外形以外の板厚・取付穴・ランドは仮定。部品面が Z=0。
    holes = [(x, y) for x in (-38.5, 38.5) for y in (-6.75, 6.75)]
    pcb = box(0, 0, 0.8, 80, 16.5, 1.6).edges("|Z").fillet(0.8)
    pcb = pcb.faces(">Z").workplane().pushPoints(holes).hole(2)
    add("PCB", pcb, (0.065, 0.078, 0.085))
    pads = cq.Workplane("XY", origin=(0, 0, 1.6)).pushPoints(holes).circle(1.32).circle(1).extrude(0.035)
    add("Mount_pads", pads, gold)

    # 各鏡筒はホルダー、ねじ部、段付き外筒、ガラスに分ける。
    for side, x in (("L", 30), ("R", -30)):
        foot = box(x, 0, -1.8, 15, 15, 3.6).edges("|Z").fillet(0.65)
        add(side + "_holder", foot.faces("<Z").edges().chamfer(0.35), dark)
        add(side + "_collar", cylinder(x, -7, 7, 3.4), black)
        add(side + "_M12", cylinder(x, -9, 6, 2), dark)
        barrel = cylinder(x, -17, 9, 8)
        # 写真の縦溝と前端の段差。Z=-22 は仮定した凸面頂点。
        import math
        for i in range(24):
            a = i * math.pi / 12
            cut = cq.Workplane("XY", origin=(x + 9.3*math.cos(a),9.3*math.sin(a),-17.1)).circle(.65).extrude(8.2)
            barrel = barrel.cut(cut)
        add(side + "_barrel", barrel, dark)
        add(side + "_rim", cylinder(x,-18.5,9,1.5).faces("<Z").edges().chamfer(.45), black)
        ring = cq.Workplane("XY", origin=(x,0,-20)).circle(8).circle(5.5).extrude(1.5)
        add(side + "_retainer", ring.faces("<Z").edges().chamfer(.45), dark)
        glass = cq.Workplane("XY").sphere(5.5).translate((x,0,-16.5)).intersect(box(x,0,-21,12,12,5))
        add(side + "_fisheye", glass, (0.105,0.20,0.31))

    # 長辺の中央から +Y へ挿抜。金属シェルの開口と舌片のみ表現。
    shell = box(0, 4.5, -1.65, 9, 8, 3.3).edges("|Y").fillet(1.5)
    cavity = box(0, 5.5, -1.65, 8.35, 6.5, 2.56).edges("|Y").fillet(1.22)
    add("USB_C_shell", shell.cut(cavity), steel)
    add("USB_C_tongue", box(0, 5, -1.65, 6.6, 5.5, 0.62), black)
    for i in range(12):
        add(f"USB_pin_{i}", box((i - 5.5) * 0.5, 6.1, -1.98, 0.24, 2.5, 0.04), gold)

    # 周辺電子部品の外形と位置は写真に基づく概略。
    add("Processor", box(-12, 1.5, -0.7, 10, 10, 1.4).edges("|Z").fillet(0.3), dark)
    add("Flash", box(10, 3.5, -0.8, 4, 5, 1.6), black)
    add("Crystal", box(16.5, 3.5, -0.6, 4, 2.5, 1.2).edges("|Z").fillet(0.45), steel)
    for i, x in enumerate((-19, -16, -13, -9, -6, -3, 0, 3, 6, 9, 12, 15, 18)):
        add(f"SMD_{i}", box(x, -5.45, -0.4, 1.6, 0.9, 0.8),
            (0.53, 0.43, 0.32) if i % 3 else steel)
    return camera


if __name__ == "__main__":
    build().export(str(Path(__file__).with_suffix(".step")))
