"""ELP-U3GS0234C2L63-V186。検討用の写真推定寸法は wide.md を参照。"""
from pathlib import Path
import cadquery as cq


def build():
    a = cq.Assembly(name="ELP-U3GS0234C2L63-V186")
    pcb, polymer, metal = "212026", "34353B", "ACB0B5"
    black, brass, glass = "19191E", "C49651", "254782"
    wp = cq.Workplane

    def add(name, obj, rgb):
        a.add(obj, name=name, color=cq.Color("#" + rgb))

    def block(x, y, z, w, h, t, r=0):
        obj = wp("XY").box(w, h, t, centered=(True, True, False))
        if r:
            obj = obj.edges("|Z").fillet(r)
        return obj.translate((x, y, z))

    def cyl(x, y, z, d, t):
        return wp("XY", origin=(x, y, z)).circle(d / 2).extrude(t)

    # 正面から左が +X。背面基板端の張り出しに USB-C を載せる。
    front = block(0, 0, 0, 83, 25.4, 1.5, 1)
    rear = block(-0.5, 0, 7.5, 79, 25.4, 1.5, 1)
    rear = rear.union(block(40.7, 0, 7.5, 5, 16, 1.5, 0.6))
    for i, x in enumerate((-36.5, 36.5)):
        for j, y in enumerate((-10.5, 10.5)):
            key = f"{i}_{j}"
            bore = cyl(x, y, -1, 2.1, 11)
            front = front.cut(bore)
            rear = rear.cut(bore)
            add("Spacer_" + key, cyl(x, y, 1.5, 3.6, 6).cut(bore), brass)
            for face, z in (("Front", -1), ("Back", 9)):
                cap = cyl(x, y, z, 3.5, 1).edges().fillet(0.15)
                add(face + "Screw_" + key, cap, black)
    add("SensorPCB", front, pcb)
    add("ControllerPCB", rear, pcb)

    # 正面のレンズ台座と上下の耳。ねじ山は外径、ガラスは凸球面で近似。
    for side, x in (("Right", -31.5), ("Left", 31.5)):
        mount = block(x, 0, -5.5, 18, 17, 5.5, 0.7)
        for y in (-10, 10):
            mount = mount.union(block(x, y * 0.9, -5.5, 4.4, 6.4, 5.5, 2.1))
            mount = mount.cut(cyl(x, y, -6, 1.6, 7))
        add(side + "Holder", mount, polymer)
        add(side + "Collar", cyl(x, 0, -11, 15.6, 5.5), polymer)
        add(side + "M12", cyl(x, 0, -14, 12, 3), black)
        add(side + "Barrel", cyl(x, 0, -19, 18, 5).edges("<Z").chamfer(.5), polymer)
        rim = cyl(x, 0, -23, 14, 4).edges("<Z").chamfer(.5)
        add(side + "Rim", rim.cut(cyl(x, 0, -24, 11, 5)), black)
        lens = wp("XY").sphere(5).translate((x,0,-20)).intersect(block(x,0,-26,12,12,7))
        add(side + "Glass", lens, glass)
        add(side + "Sensor", block(x, 0, 1.5, 10, 8, 1.2), black)

    # 横出しの端子。ケーブルの占有領域は別途扱う。
    shell = block(39.2, 0, 4.2, 9, 9.4, 3.3).edges("|X").fillet(1.55)
    slot = block(40.8, 0, 4.5, 7, 8.8, 2.7).edges("|X").fillet(1.3)
    add("USB_C", shell.cut(slot), metal)
    add("Tongue", block(40.05, 0, 5.55, 5.5, 6.7, 0.6), black)
    add("Processor", block(0, 0, 5.9, 12, 12, 1.6), black)
    add("Interconnect", block(0, -9, 1.5, 19, 3, 6), polymer)
    for i, x in enumerate((-20, 20)):
        add(f"IC_{i}", block(x, 1, 6.3, 7, 6, 1.2), black)
        for j in range(4):
            add(f"Pad_{i}_{j}", block(x + j % 2 * 2, 7 + j // 2 * 2,
                                         -0.05, 0.9, 1.1, 0.05), metal)
    return a


if __name__ == "__main__":
    build().export(str(Path(__file__).with_suffix(".step")))
