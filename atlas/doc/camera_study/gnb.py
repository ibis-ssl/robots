"""Conditional GNB pack envelope for Atlas, in installed coordinates (mm)."""

import itertools
import json
from pathlib import Path

import cadquery as cq
import numpy as np
from battery_motion import group, mr, poly, ref, scan, trans
from fit import broad


def profile(x, core=56, front=4, blend=0.24):
    d = np.interp(abs(x), [0, 5, 9, 13, 16, 18, 22.5], [0, 0.25, 1.1, 2.5, 4, 5.5, 8])
    end = 76 - 1.5 * d
    z0 = core - d
    p = []
    for a in np.linspace(180, 270, 10):
        t = np.radians(a)
        p.append((front + front * np.cos(t), front + front * np.sin(t)))
    for t in np.linspace(0, 1, 13):
        # Cubic blend from the flat wrap to the tab end.
        p.append(
            (
                z0
                + (end - z0)
                * (3 * blend * (1 - t) ** 2 * t + 3 * (1 - t) * t**2 + t**3),
                18 * (3 * (1 - blend) * (1 - t) * t**2 + t**3),
            )
        )
    for t in np.linspace(0, np.pi / 2, 11):
        p.append((end - 10 + 10 * np.cos(t), 24 + 10 * np.sin(t)))
    for a in np.linspace(90, 180, 10):
        t = np.radians(a)
        p.append((front + front * np.cos(t), 34 - front + front * np.sin(t)))
    return [(x, y + 41, z - 43) for z, y in p]


def shape(core=56, front=4, blend=0.24):
    sections = [
        cq.Wire.makePolygon(profile(x, core, front, blend), close=True)
        for x in [-22.5, -18, -16, -13, -9, -5, 0, 5, 9, 13, 16, 18, 22.5]
    ]
    return cq.Solid.makeLoft(sections, ruled=True)


def env():
    ps = ref("sub1").Solids()
    a = ref("board2").Solids()
    obs = {
        "case": ps[9],
        "base": ps[19],
        "posts": group(ps[3:9] + ps[10:19]),
        "tx": group(a[744:]),
        "stack": group([s for s in a[:744] if broad(s)[0] < 23 and broad(s)[3] > -23]),
        "tray": ref("board3"),
        "top": ref("sub15"),
    }
    for k in [
        "board1",
        "board0",
        "sub0",
        "sub8",
        "sub2",
        "sub3",
        "sub5",
        "sub6",
        "sub12",
    ]:
        ss = [
            s
            for s in ref(k).Solids()
            if broad(s)[0] < 23
            and broad(s)[3] > -23
            and broad(s)[4] > 39
            and broad(s)[5] > -48
        ]
        if ss:
            obs[k] = group(ss)
    for k in ["sub17", "sub18"]:
        obs[k] = ref(k).rotate((0, 89.5, -70), (1, 89.5, -70), -90)
    return obs


def route():
    v = np.loadtxt("gnb_path.txt")
    return np.vstack(
        [
            *[
                np.linspace(
                    a, b, max(1, int(np.ceil(max(abs(b - a)) / 0.1))), endpoint=False
                )
                for a, b in itertools.pairwise(v)
            ],
            v[-1],
        ]
    )


def check_route(s, obstacles):
    v = route()
    poses = [trans(float(i), float(y - 41), float(z + 43), 41, -43) for i, y, z in v]
    bat = poly(s)
    # Bound motion between samples by translation plus angular displacement.
    travel = np.linalg.norm(np.diff(v[:, 1:], axis=0), axis=1) + 84 * np.abs(
        np.radians(np.diff(v[:, 0]))
    )
    print(s.Volume(), len(v), flush=True)
    result = {}
    for k, m in obstacles:
        hits = scan(bat, {k: m}, poses).get(k, [])
        ds = np.array([mr.findDistance(m, bat, t, 1.0).distSq for t in poses])
        j = int(np.argmin(ds))
        result[k] = {
            "hits": len(hits),
            "gap_mm_capped_at_1": round(float(ds[j] ** 0.5), 5),
            "index": j,
            "position": v[j].tolist(),
        }
        assert not hits and min(ds) ** 0.5 > max(travel) / 2
        print(k, result[k], flush=True)
        if k in ["tx", "case", "base", "stack"]:
            np.savetxt("research/" + k + "-gap.txt", np.sqrt(ds), fmt="%.4f")
    print(
        "travel",
        max(
            np.linalg.norm(np.diff(v[:, 1:], axis=0), axis=1)
            + 84 * np.abs(np.radians(np.diff(v[:, 0])))
        ),
    )
    return result


if __name__ == "__main__":
    pack = shape()
    assert pack.isValid()
    cq.exporters.export(pack, "GNB1700_fit.step")
    obs = env()
    r = check_route(pack, ((k, poly(ob)) for k, ob in obs.items()))
    Path("gnb_results.json").write_text(json.dumps(r, indent=2) + "\n")
    # Sensitivity to the cable end profile with exactly the same trajectory.
    for core, blend in [(59, 0.24), (56, 0.40)]:
        other = poly(shape(core, 4, blend))
        sweep = [
            trans(float(i), float(y - 41), float(z + 43), 41, -43)
            for i, y, z in route()
        ]
        print(
            core,
            blend,
            len(scan(other, {"case": poly(obs["case"])}, sweep).get("case", [])),
        )
