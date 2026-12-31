"""Fit a fixed mount from a reference still and static Home SSL diagnostic captures."""

import argparse
import json
import math
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/pc"))
from calibration import PROFILE, Calibration, Plane, device_key

# Vision.match ordering: centre, front left/right, rear left/right.
LAYOUT = [(0, 0), (35, 55), (35, -55), (-55, 35), (-55, -35)]
TRAIN = ("0", "2", "7")
CHECK = "3"
HEIGHT = {"0": 100, "7": 90, "2": 30, "3": 30}


def lengths(points):
    return np.array([math.dist(p, q) for i, p in enumerate(points) for q in points[:i]])


def distances(points, project):
    origin = project(*points[0])
    return np.array([math.dist(origin, project(*p)) for p in points])


def rms(values):
    return float(np.sqrt(np.mean(np.square(values))))


def fit(still):
    def plane(params):
        return Plane(still["cx"], still["cy"], still["focal"], *params)

    def errors(params):
        camera = plane(params)
        # Constrain horizontal perspective and scale with the printed ticks.
        # The less certain nominal marker distances constrain transverse tilt.
        anchors = [still["ticks"][i] for i in (0, 5, 11)]
        residual = list(20 * (distances(anchors, camera.project) - [0, 500, 1100]))
        for key in TRAIN:
            points = [
                camera.project(x, y, HEIGHT[key]) for x, y in still["markers"][key]
            ]
            residual.extend(lengths(points) - lengths(LAYOUT))
        return np.array(residual)

    params = np.array([1540.0, 0.0, 0.0])
    for _ in range(12):
        residual = errors(params)
        jac = np.stack(
            [(errors(params + step) - residual) / 1e-6 for step in np.eye(3) * 1e-6],
            axis=1,
        )
        params -= np.linalg.lstsq(jac, residual, rcond=None)[0]
    camera = plane(params)
    if max(abs(errors(params)[:3])) > 40 or not 500 < camera.height < 4000:
        raise ValueError("Check tick locations and camera intrinsics")
    return camera


def register(still, camera, mode, path):
    rows = [r for r in json.loads(path.read_text()) if r["elapsed"] >= 2]
    if len(rows) < 30 or any(r["mode"] != mode for r in rows):
        raise ValueError("Wrong mode or too few frames")

    def points(key):
        samples = [r["patches"][key] for r in rows if key in r["patches"]]
        if len(samples) < 0.95 * len(rows) or np.max(np.std(samples, axis=0)) > 1.5:
            raise ValueError(f"Need a static capture of ID {key}")
        return np.median(samples, axis=0).reshape(5, 2)

    # Hold ID 3 out of both fits. Check it independently below.
    src = np.vstack([points(k) for k in TRAIN])
    dst = np.vstack([still["markers"][k] for k in TRAIN])
    matrix, _, rank, _ = np.linalg.lstsq(np.c_[src, np.ones(len(src))], dst, rcond=None)
    if rank != 3:
        raise ValueError("Degenerate reference")
    mapping = Calibration(camera, matrix.T.tolist())

    def video(u, v):
        return np.linalg.solve(matrix[:2].T, [u, v] - matrix[2])

    check = points(CHECK)
    error = np.linalg.norm(
        np.array([video(*p) for p in still["markers"][CHECK]]) - check, axis=1
    )
    if (
        max(error) > 3
        or max(np.linalg.norm(np.array([video(*p) for p in dst]) - src, axis=1)) > 3
    ):
        raise ValueError("Still and video do not match")
    print(mode, "ID 3 registration RMS px", round(rms(error), 3))
    ticks = [video(*p) for p in still["ticks"]]
    for label, project in [
        ("default", Plane(640, 360, 950, 1540, 0, 0).project),
        ("calibrated", mapping.project),
    ]:
        errors = distances(ticks, project) - np.arange(12) * 100
        unseen = np.delete(errors, [0, 5, 11])
        marker = lengths([project(x, y, HEIGHT[CHECK]) for x, y in check]) - lengths(
            LAYOUT
        )
        print(
            label,
            "mm: 1100 reading / holdout RMS / max abs / ID 3 RMS",
            *[
                round(v, 3)
                for v in [1100 + errors[-1], rms(unseen), max(abs(unseen)), rms(marker)]
            ],
        )
    return mapping.affine


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("still", type=Path)
    p.add_argument(
        "--capture", action="append", nargs=2, metavar=("MODE", "JSON"), required=True
    )
    p.add_argument(
        "--usb", action="store_true", help="Enable on the currently attached ADB device"
    )
    p.add_argument(
        "--wifi", action="store_true", help="Enable for the current PC pairing"
    )
    args = p.parse_args()
    still = json.loads(args.still.read_text(encoding="utf-8"))
    camera = fit(still)
    print(camera)
    modes = {}
    for mode, path in args.capture:
        if mode not in ("30", "120", "240"):
            p.error("Unknown mode")
        modes[mode] = register(still, camera, int(mode), Path(path))
    devices = []
    if args.usb:
        serial = subprocess.check_output(["adb", "get-serialno"]).strip()
        if not serial or serial == b"unknown":
            raise ValueError("No USB device")
        devices.append(device_key(serial))
    if args.wifi:
        from wifi import Wireless

        devices.append(device_key(Wireless().certificate))
    if devices:
        profile = {"plane": asdict(camera), "modes": modes, "devices": devices}
        PROFILE.parent.mkdir(exist_ok=True)
        tmp = PROFILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(profile, indent=2, allow_nan=False))
        tmp.replace(PROFILE)
        print("Enabled", PROFILE)


if __name__ == "__main__":
    main()
