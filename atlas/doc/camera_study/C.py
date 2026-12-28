"""ELP-USB3D1080P02-V83 の干渉検討用モデル。根拠・未確定寸法は models.md 参照。"""
from pathlib import Path
from math import sin, cos, tau
import cadquery as cq


def build():
    a = cq.Assembly(name="ELP-USB3D1080P02-V83")
    pcb = "#191923"
    black = "#24242C"
    dark = "#10121A"
    holder = "#43434C"
    silver = "#C1C4CA"
    gold = "#D5A252"

    def add(name, part, color, x=0, y=0, z=0):
        a.add(part, name=name, loc=cq.Location(cq.Vector(x, y, z)),
              color=cq.Color(*[int(color[i:i+2], 16)/255 for i in (1, 3, 5)]))

    def box(w, h, d, r=0):
        p = cq.Workplane("XY").box(w, h, d)
        return p.edges("|Z").fillet(r) if r else p

    def disk(r, h, bore=0):
        p = cq.Workplane("XY").circle(r)
        return (p.circle(bore) if bore else p).extrude(h)

    # 基板表面は Z=0。取付穴は正面写真から推定。銅箔は基板の外に配置。
    holes = [(u*38.25, v*6.5) for u in (-1, 1) for v in (-1, 1)]
    board = box(80, 16.5, 1.6, 1.5).faces(">Z").workplane().pushPoints(holes).hole(2.1)
    add("PCB", board, pcb, z=.8)
    for i, (x, y) in enumerate(holes):
        add(f"Pad_{i}", disk(1.45, .03, 1.05), gold, x, y, -.03)

    # ホルダーの四隅を切り、取付穴と工具の逃げを設ける。
    base = box(14.4, 14.4, 2.3).edges("|Z").chamfer(4.0)
    grooves = [(7.55*cos(tau*i/20), 7.55*sin(tau*i/20)) for i in range(20)]
    tube = disk(7.05, 7.3).faces(">Z").workplane().pushPoints(grooves).hole(1.6)
    rim = (cq.Workplane("XZ").polyline([
        (0,-10.1), (7.25,-10.1), (7.5,-10.35), (7.5,-14.75),
        (7.25,-15), (5.2,-15), (4.1,-14.4), (3.5,-14.4),
        (3.5,-14.1), (0,-14.1)]).close().revolve())
    glass = (cq.Workplane("XZ").moveTo(0,-14.1).lineTo(3.5,-14.1)
             .lineTo(3.5,-14.38).threePointArc((1.8,-2.38-(12.5**2-1.8**2)**.5),(0,-14.88))
             .close().revolve())
    for label, x in (("Left",32), ("Right",-32)):
        add(label+"_Base", base, black, x, 0, -1.15)
        add(label+"_Holder", tube, holder, x, 0, -9.6)
        add(label+"_Thread", disk(6, .5), dark, x, 0, -10.1)
        add(label+"_Rim", rim, black, x)
        add(label+"_Glass", glass, "#26578E", x)

    # Type-Cの差込口を上辺側に開け、舌片と接点を表現。ケーブルは含めない。
    shell = box(9,7.5,3.2).edges("|Y").fillet(1.5)
    cavity = box(8.5,6.8,2.7).edges("|Y").fillet(1.3).translate((0,.65,0))
    add("USB_C", shell.cut(cavity), silver, 0, 5.45, -1.6)
    add("Tongue", box(6.6,5.6,.6,.25), dark, 0,5.5,-1.6)
    for i in range(12):
        add(f"Contact_{i}",box(.24,2.6,.035),gold,(i-5.5)*.5,6.6,-1.9175)
    # 正面のプロセッサ、発振子、電源部と背面の部品は外形を簡略化。
    add("Processor",box(10,10,1.1,.25),black,-13.5,0,-.55)
    for i in range(16):
        p = (i-7.5)*.55
        for j,(x,y,w,h) in enumerate(((5.3,p,.6,.22),(-5.3,p,.6,.22),
                                       (p,5.3,.22,.6),(p,-5.3,.22,.6))):
            add(f"Lead_{i}_{j}",box(w,h,.14),silver,x-13.5,y,-.07)
    add("Crystal",box(3.2,1.7,.7,.3),silver,-13.5,6.7,-.35)
    for k,x in enumerate((10,15,20)):
        add(f"Power_{k}",box(3.4,3.1,1.6,.25),holder,x,5.65,-.8)
        add(f"IC_{k}",box(2.6,3.2,.95,.15),black,x,1.35,-.475)
        for j,y in enumerate((-1.6,-3.5,-5.4)):
            add(f"MLCC_{k}_{j}",box(2.2,1.2,.9,.1),"#957755",x,y,-.45)
    for i,x in enumerate((-3,-1,1,3)):
        add(f"USB_pad_{i}",disk(.56,.03),gold,x,5.3,1.6)
    for i,x in enumerate((9,17,26,-28)):
        add(f"Back_IC_{i}",box(4,3,1.2,.2),black,x,-1,2.2)
    return a


if __name__ == "__main__":
    build().export(str(Path(__file__).with_suffix(".step")))
