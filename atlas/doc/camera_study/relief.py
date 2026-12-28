"""Atlas fixed A7Z. Derived solids in installed coordinates, dimensions in mm."""

import json
from pathlib import Path

import numpy as np
from battery_motion import mr, poly, scan, trans
from fit import cq, ref
from fixed_stack import layout


def block(x1, x2, y1, y2, z1, z2):
    return cq.Solid.makeBox(x2 - x1, y2 - y1, z2 - z1, (x1, y1, z1))


def build():
    # The hinge barrel moves along the original axis. Keep the full 10 mm bearing.
    raw = ref("sub17")
    lug = raw.intersect(block(-8, 2, 85, 93, -74, -58.5)).translate((-8, 0, 0))
    lid = raw.cut(block(-8, 2, 85, 92.7, -74, -58)).cut(
        block(-5.75, 16.75, 80, 100, -80, -54.5)
    )
    lid = lid.fuse(lug).clean()
    top = ref("sub15").Solids()
    camera = block(-41, 41, 58.2, 82.65, -80, -46.7)
    cable = block(-5.75, 16.75, 78, 100, -80, -50.5)
    relief = block(-16.35, -5.6, 86, 94, -75, -58.5)
    bore = cq.Solid.makeCylinder(1.6, 12.3, (-28.4, 89.5, -70), (1, 0, 0))
    frame = cq.Compound.makeCompound(
        [s.cut(camera).cut(cable).cut(relief).cut(bore).clean() for s in top]
    )
    tray = ref("board3").cut(camera).cut(cable)
    bridge = block(-42, 42, 80, 81.6, -59, -57.25).cut(
        block(-5.5, 5.5, 79, 82, -58.8, -56)
    )
    bridge = bridge.fuse(block(-8, 8, 80, 81.6, -61.6, -58.75)).clean()
    foot = block(-44, -41, 78, 81.6, -59, -57.25)
    tray = tray.fuse(bridge.fuse(foot)).clean()
    return {"lid": lid, "top": frame, "tray": tray}


def export(parts):
    assy = cq.Assembly(name="Atlas_L180_relief")
    for k, s in parts.items():
        assert s.isValid() and len(s.Solids()) == (3 if k == "top" else 1)
        s.exportBrep("research/r_" + k + ".brep")
        assy.add(
            s,
            name=k,
            color=cq.Color({"lid": "#8875C5", "top": "#52969D", "tray": "#DAA157"}[k]),
        )
        print(k, s.Volume(), flush=True)
    assy.export("Atlas_L180_relief.step")
    loaded = cq.importers.importStep("Atlas_L180_relief.step").val()
    assert loaded.isValid() and len(loaded.Solids()) == 5


def check_new_material(parts):
    bridge = parts["tray"].intersect(block(-45, 43, 77, 82, -62, -57.1))
    for name, other in [
        ("main", ref("board1")),
        ("stack", ref("board2")),
        ("top", parts["top"]),
        ("kit", cq.importers.importStep("L180_fixed_A7Z.step").val()),
    ]:
        dist = bridge.distance(other)
        print("bridge", name, dist, flush=True)
        assert dist > 0.5
    for a in [0, 0.1, 0.2, 0.3, 0.4]:
        moving = ref("sub17").rotate((0, 89.5, -70), (1, 89.5, -70), -a)
        print(
            "original rear",
            a,
            moving.distance(ref("sub15")),
            sum(
                v.Volume()
                for v in moving.intersect(ref("sub15")).Solids()
                if v.Center().z > 0
            ),
            flush=True,
        )


def verify(parts):
    w = layout()
    kit = {"camera": poly(w["cam"]), "usb": poly(w["lead"].toCompound())}
    poses = [trans(i / 10, 0, 0, 89.5, -70) for i in range(901)]
    obs = {k: poly(parts[k]) for k in ["top", "tray"]}
    obs.update(A7Z=poly(w["board"]), Main=poly(ref("board1")))
    result = {}
    for k in ["top", "tray"]:
        for name, m in kit.items():
            result[k + "-" + name] = round(mr.findDistance(obs[k], m).distSq ** 0.5, 5)
    print(result, flush=True)
    assert min(result.values()) > 0.5
    for k, panel in [("lid", parts["lid"]), ("marker", ref("sub18"))]:
        m = poly(panel)
        for name, s in {**kit, **obs}.items():
            h = scan(m, {name: s}, poses).get(name, [])
            ds = [mr.findDistance(s, m, p, 100).distSq ** 0.5 for p in poses]
            print(k, name, h[:10], len(h), min(ds), np.argmin(ds) / 10, flush=True)
            result[k + "-" + name] = {
                "min_mm_cap10": round(min(ds), 5),
                "deg": float(np.argmin(ds) / 10),
                "mesh_hits": [i / 10 for i in h],
            }
            if k == "lid" and name == "usb":
                np.savetxt("research/lid_usb.txt", ds, fmt="%.4f")
            if h:
                assert (k, name) == ("lid", "top"), (k, name, h)
                volumes = []
                for j in h:
                    moved = panel.rotate((0, 89.5, -70), (1, 89.5, -70), -j / 10)
                    volumes.append(
                        sum(
                            abs(a.Volume())
                            for a in moved.intersect(parts[name]).Solids()
                        )
                    )
                result[k + "-" + name]["intersection_mm3"] = volumes
                print(volumes, flush=True)
                assert max(volumes) < 1e-6
    Path("relief_results.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parts = build()
    export(parts)
    check_new_material(parts)
    verify(parts)
