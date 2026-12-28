"""ELP-USB3D1080P02-V90 の搭載検討用近似モデル。根拠と仮定は models.md 参照。"""
from pathlib import Path

import cadquery as cq


def build():
    camera = cq.Assembly(name="ELP_USB3D1080P02_V90")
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
        add(side + "_collar", cylinder(x, -9, 6.15, 5.4), black)
        add(side + "_M9", cylinder(x, -11, 4.5, 2), dark)
        barrel = cylinder(x, -19, 5.5, 8).faces("<Z").edges().chamfer(0.24)
        barrel = barrel.cut(cylinder(x, -19.1, 3.8, 1.5))
        add(side + "_barrel", barrel, black)
        add(side + "_retainer", cq.Workplane("XY", origin=(x, 0, -18.25))
            .circle(3.8).circle(2.75).extrude(0.65), dark)
        add(side + "_glass", cylinder(x, -18.12, 2.75, 0.52), (0.12, 0.24, 0.32))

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
