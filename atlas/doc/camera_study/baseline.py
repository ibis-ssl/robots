"""Current Atlas and fixed camera. Compare identical rear-up motions in millimetres."""

from fit import broad, check
from fixed_camera import (
    board,
    box,
    cam,
    cos,
    group,
    lead,
    mr,
    np,
    poly,
    radians,
    ref,
    scan,
    sin,
    summary,
    trans,
    wifi,
)

ps = ref("sub1").Solids()
original = ref("board2")
a = original.Solids()
assert len(a) == 746
pack = box((0, 58, -5), (45, 34, 76)).val()
for k in [9, 19]:
    print("installed", k, check(pack, ps[k]), flush=True)
obs = {
    "box": ps[9],
    "base": ps[19],
    "tray": ref("board3"),
    "main": ref("board1"),
    "top": ref("sub15"),
    "sub": ref("board0"),
    "TX": group(a[744:]),
    "A7Z": group(a[:744]),
    "camera": cam,
    "USB": lead.toCompound(),
    "T3+5": wifi(),
}
for k in ("TX", "A7Z"):
    obs[k + "+5"] = obs[k].translate((0, 0, 5))
print("camera vs stack", check(cam, original), check(cam, board))
poses = [trans(i / 10, 0, 0, 41, -43) for i in range(251)]
for k, s in obs.items():
    print(k, summary(scan(poly(pack), {k: poly(s)}, poses)), flush=True)
# Search rear-bottom positions around the fixed shoulder, no yaw or roll.
from math import tan


def candidates():
    for i in range(49):
        t = radians(i / 2)
        for y in np.arange(39.0, 51.1, 0.5):
            h = y + 76 * sin(t)
            if not 54 <= h <= 68:
                continue
            # Upper edge of front stop at Y=65. Allow 1 mm for chamfers.
            zmin = -48 + (65 - y) * tan(t)
            for j in range(
                int(np.ceil(2 * zmin)), int(np.floor(2 * (37 - 76 * cos(t)))) + 1
            ):
                yield (round(h, 4), i / 2, float(y), j / 2)


samples = sorted(candidates(), reverse=True)
print("samples", len(samples), flush=True)
mesh = poly(pack)


def make(s):
    return poly(
        group(
            [
                p
                for p in s.Solids()
                if broad(p)[1] < 86
                and broad(p)[2] < 48
                and broad(p)[5] > -60
                and broad(p)[0] < 23
                and broad(p)[3] > -23
            ]
        )
    )


fields = {
    k: make(obs[k])
    for k in ("box", "base", "TX", "A7Z", "TX+5", "A7Z+5", "camera", "USB", "T3+5")
}
cases = {
    "actual": ["TX", "A7Z"],
    "noTX": ["A7Z"],
    "shift": ["TX+5", "A7Z+5"],
    "addCam": ["TX+5", "A7Z+5", "camera"],
    "full": ["TX+5", "A7Z+5", "camera", "USB"],
    "short": ["T3+5", "A7Z+5", "camera", "USB"],
    "caseOnly": [],
}
for h, i, y, z in samples:
    t = trans(i, y - 41, z + 43, 41, -43)
    hits = {}

    def hit(k, hits=hits, t=t):
        if k not in hits:
            hits[k] = bool(len(mr.findCollidingTriangles(fields[k], mesh, t, True)))
        return hits[k]

    if hit("box") or hit("base"):
        continue
    for k, items in list(cases.items()):
        if not any(hit(v) for v in items):
            print(k, h, i, y, z, flush=True)
            del cases[k]
    if not cases:
        break
print("none", cases)
paths = {
    "current": (15, 39.5, -40),
    "shifted": (13.5, 39.5, -40.5),
    "short": (14.5, 40, -40),
}
for name, (angle, y, z) in paths.items():
    route = [
        trans(angle * u, (y - 41) * u, (z + 43) * u**1.6, 41, -43)
        for u in np.linspace(0, 1, 201)
    ]
    print(name, summary(scan(mesh, fields, route)), flush=True)
for k in ("tray", "top", "main", "sub"):
    s = poly(obs[k])
    for name, (angle, y, z) in paths.items():
        route = [
            trans(angle * u, (y - 41) * u, (z + 43) * u**1.6, 41, -43)
            for u in np.linspace(0, 1, 201)
        ]
        print(name, k, summary(scan(mesh, {k: s}, route)), flush=True)
# Witness points strictly inside the STEP solids.
for s, point, height in [(ps[9], (20, 54.5, 37), 27), (a[744], (0, 85, -3.8), 0.05)]:
    assert box(point, (0.05, height, 0.05)).val().cut(s).Volume() < 1e-7
s = 29 / 76
for z in [-3.8, 1.2, -5.7]:
    print("gate", z, 68 + (34 - (37 - z) * s) / (1 - s * s) ** 0.5 - 85)
