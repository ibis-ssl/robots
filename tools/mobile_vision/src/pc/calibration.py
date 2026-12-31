"""Projection for one fixed camera mount. Coordinates refer to the reference still."""

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path

PROFILE = Path(__file__).resolve().parents[2] / "runtime" / "calibration.json"


def device_key(identity):
    return hashlib.sha256(identity).hexdigest()


@dataclass(frozen=True)
class Plane:
    cx: float
    cy: float
    focal: float
    height: float
    nx: float
    ny: float
    y_scale: float = 1.0

    def project(self, u, v, height=0):
        # Intersect the ray with a plane parallel to the floor. Rotate the
        # normal onto Z, then subtract the floor point under the centre ray.
        x, y = u - self.cx, (self.cy - v) * self.y_scale
        nx, ny = self.nx, self.ny
        nz = math.sqrt(1 - nx * nx - ny * ny)
        dot = nx * x + ny * y
        depth = nz * self.focal + dot
        if depth <= 0:
            raise ValueError("Ray does not intersect the floor")
        scale = (self.height - height) / depth
        shift = scale * dot / (nz * (1 + nz)) + height / nz
        return x * scale + nx * shift, y * scale + ny * shift


@dataclass(frozen=True)
class Calibration:
    plane: Plane
    affine: list

    def project(self, x, y, height=0):
        (a, b, c), (d, e, f) = self.affine
        return self.plane.project(a * x + b * y + c, d * x + e * y + f, height)

    def apply(self, robot):
        x, y, h = robot.pixel_x, robot.pixel_y, robot.height
        angle = robot.orientation
        u, v = self.project(x, y, h)
        ahead = self.project(x + math.cos(angle), y - math.sin(angle), h)
        robot.x, robot.y = u, v
        robot.orientation = math.atan2(ahead[1] - v, ahead[0] - u)


def profiles(path):
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError("Invalid calibration file")
    return data.get("profiles", [data])


def save(profile, path=PROFILE):
    # Preserve the calibration of other USB devices and paired certificates.
    remaining = []
    for old in profiles(path):
        keys = [k for k in old["devices"] if k not in profile["devices"]]
        if keys:
            remaining.append({**old, "devices": keys})
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps({"profiles": [*remaining, profile]}, indent=2, allow_nan=False)
    )
    tmp.replace(path)


def load(identity, mode, path=PROFILE):
    if not identity or not path.exists():
        return None
    key = device_key(identity)
    data = next((p for p in profiles(path) if key in p["devices"]), None)
    if data is None or str(mode) not in data["modes"]:
        return None
    plane = Plane(**data["plane"])
    if not (
        plane.height > 100
        and plane.focal > 0
        and plane.nx**2 + plane.ny**2 < 1
        and 0.9 < plane.y_scale < 1.1
    ):
        raise ValueError("Invalid camera geometry")
    cal = Calibration(plane, data["modes"][str(mode)])
    for x in (0, 1280):
        for y in (0, 720):
            if not all(math.isfinite(t) and abs(t) < 100000 for t in cal.project(x, y)):
                raise ValueError("Invalid field of view")
    return cal
