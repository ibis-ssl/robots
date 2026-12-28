"""Ray masks at native image resolution. +X right, +Y up, forward -Z."""

import gzip
from pathlib import Path

import numpy as np
import trimesh
from fit import axis, cq, pivot, ref
from fixed_stack import layout
from trimesh.ray.ray_pyembree import RayMeshIntersector

WIDTH, HEIGHT = 1920, 1080
P = np.radians(18)
S, C = np.sin(P), np.cos(P)
FX, FY = WIDTH / np.radians(187), HEIGHT / np.radians(122)
FLOOR = -4.35
OUT = Path("research")


def tess(s):
    v, f = s.tessellate(0.03, 0.14)
    return trimesh.Trimesh([p.toTuple() for p in v], f, process=False)


def rays():
    y, x = np.mgrid[:HEIGHT, :WIDTH].astype(np.float32)
    u = (x + 0.5 - WIDTH / 2) / FX
    v = (HEIGHT / 2 - y - 0.5) / FY
    a = np.hypot(u, v)
    r = np.sin(a) / a
    return np.stack(
        [u * r, C * v * r - S * np.cos(a), -S * v * r - C * np.cos(a)], -1
    ), a > np.radians(93.5)


def trace(scene, dirs, invalid, origin):
    mesh = trimesh.util.concatenate(scene)
    ids = np.cumsum([len(m.faces) for m in scene])
    r = RayMeshIntersector(mesh)
    mask = np.zeros(invalid.shape, np.uint8)
    for i in range(0, HEIGHT, 60):
        d = dirs[i : i + 60].reshape(-1, 3)
        f = r.intersects_first(np.broadcast_to(origin, d.shape).copy(), d)
        mask[i : i + 60] = np.where(
            f < 0, 0, np.searchsorted(ids, f, side="right") + 1
        ).reshape(-1, WIDTH)
    mask[invalid] = 6
    return mask


def generate(pupil=20.5):
    w = layout()
    shapes = [
        ref("r_top"),
        cq.Compound.makeCompound([ref("r_lid"), ref("sub18"), ref("r_tray")]),
        w["lead"].toCompound(),
    ]
    rest = [tess(m) for m in shapes]
    dirs, invalid = rays()
    out = []
    for tilt in (0, 10):
        dr = tess(ref("sub8").rotate(pivot, axis, tilt))
        for x in (-30, 30):
            eye = np.array(w["origin"]) + [x, -pupil * S, -pupil * C]
            # The glass of the emitting eye is transparent. Retain its rim and the opposite lens.
            other = w["cam"].Solids()
            glass = min(
                (s for s in other if abs(s.Center().x - x) < 0.1),
                key=lambda s: s.Center().z,
            )
            print("glass", glass.Center(), glass.Volume(), flush=True)
            assert glass.Center().z < -70
            other.remove(glass)
            assert len(other) == len(w["cam"].Solids()) - 1
            scene = [dr, *rest, tess(cq.Compound.makeCompound(other))]
            m = trace(scene, dirs, invalid, eye)
            print(tilt, eye, np.bincount(m.ravel()), flush=True)
            out.append(m)
    data = np.array(out)
    (OUT / f"fov{pupil}.gz").write_bytes(gzip.compress(data.tobytes(), mtime=0))
    return data


def view(mask, x, z, eye, pupil=20.5):
    # Positions measured from chassis center; z is positive forward here.
    d = np.stack(
        (
            x - eye,
            np.full_like(x, FLOOR + 20 - (73.35935655 - pupil * S)),
            z - (51.44579137 + pupil * C),
        ),
        -1,
    )
    length = np.linalg.norm(d, axis=-1)
    d /= length[..., None]
    a = np.arcsin(20 / length)
    right = np.stack((d[..., 2], 0 * x, -d[..., 0]), -1)
    right /= np.linalg.norm(right, axis=-1)[..., None]
    up = np.cross(d, right)
    clear = np.ones_like(length, dtype=bool)
    some = ~clear
    for r, n in [(0, 1), (0.5, 12), (1, 48)]:
        for t in np.arange(n) * 2 * np.pi / n:
            X, Y, Z = np.moveaxis(
                d * np.cos(a * r)[..., None]
                + np.sin(a * r)[..., None] * (np.cos(t) * right + np.sin(t) * up),
                -1,
                0,
            )
            theta = np.arccos(np.clip(Z * C - Y * S, -1, 1))
            k = 1 / np.sinc(theta / np.pi)
            u = np.floor(960 + X * FX * k).astype(int)
            v = np.floor(540 - (Y * C + Z * S) * FY * k).astype(int)
            ok = (
                (u >= 0)
                & (u < 1920)
                & (v >= 0)
                & (v < 1080)
                & (mask[v.clip(0, 1079), u.clip(0, 1919)] == 0)
            )
            clear &= ok
            some |= ok
    return clear & (2 * FY * a >= 4), some, 2 * FY * a


def intervals(x, v):
    d = np.diff(np.r_[0, v.astype(int), 0])
    return list(zip(x[d[:-1] == 1].tolist(), x[d[1:] == -1].tolist()))


def report(data, pupil):
    for pos in [0, 2]:
        for distance in [0, 100, 120, 150, 200, 300, 500, 1000, 3000, 5000]:
            if distance:
                grid = np.arange(-1000, 1001) / 10
                x = distance * np.sin(np.radians(grid))
                z = distance * np.cos(np.radians(grid))
            else:
                grid = np.arange(90, 5401)
                x = grid * 0.0
                z = grid * 1.0
            a, b = [
                view(data[pos + j], x, z, eye, pupil) for j, eye in enumerate((-30, 30))
            ]
            print(
                pos,
                distance,
                "both",
                intervals(grid, a[0] & b[0]),
                "one+",
                intervals(grid, a[0] | b[0]),
                "part",
                intervals(grid, a[1] | b[1]),
            )
            if distance == 3000:
                print(
                    "px",
                    a[2].min(),
                    a[2].max(),
                    intervals(grid, a[0]),
                    intervals(grid, b[0]),
                )


def polar(data, pupil):
    ranges = np.r_[
        np.arange(90, 250, 2),
        np.arange(250, 500, 5),
        np.arange(500, 1000, 10),
        np.arange(1000, 5501, 25),
    ]
    az = np.radians(np.arange(-360, 361) / 4)
    panels = []
    for j in [0, 2]:
        grid = []
        for rr in np.array_split(ranges, 18):
            x = rr[:, None] * np.sin(az)
            z = rr[:, None] * np.cos(az)
            a, b = [
                view(data[j + i], x, z, eye, pupil) for i, eye in enumerate([-30, 30])
            ]
            code = np.where(
                a[0] & b[0], 3, np.where(a[0] | b[0], 2, np.where(a[1] | b[1], 1, 0))
            )
            grid.append(code.astype("u1"))
        panels.append(np.vstack(grid))
    (OUT / f"polar{pupil}.gz").write_bytes(
        gzip.compress(np.array(panels).tobytes(), mtime=0)
    )


if __name__ == "__main__":
    for pupil in (19.5, 20.5, 21.5):
        data = generate(pupil)
        report(data, pupil)
        polar(data, pupil)
