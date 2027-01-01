"""Fit a fixed mount from a reference still and static MobileVision diagnostic captures."""

import argparse
import json
import math
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/pc"))
from calibration import PROFILE, Calibration, Plane, device_key, save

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


def tape_error(ticks, project):
    return distances(ticks, project) - np.arange(len(ticks)) * 100


def fit(still):
    vertical = still.get("vertical_ticks")
    if len(still["ticks"]) != 12 or (vertical is not None and len(vertical) != 10):
        raise ValueError("Expected 12 horizontal and optionally 10 vertical ticks")

    if vertical is not None:
        # The tape need not be exactly square to the first placement.
        def axis(ticks):
            vec = np.subtract(ticks[-1], ticks[0])
            size = np.linalg.norm(vec)
            if not size > 0:
                raise ValueError("Repeated endpoints")
            return vec / size

        if abs(axis(vertical) @ axis(still["ticks"])) > 0.5:
            raise ValueError("Tape directions must be at least 60 degrees apart")

    def plane(params):
        return Plane(still["cx"], still["cy"], still["focal"], *params)

    def errors(params):
        camera = plane(params)
        horizontal = tape_error(still["ticks"], camera.project)[[5, 11]]
        if vertical is not None:
            # Two baselines per direction determine the two scales and tilt.
            return np.r_[horizontal, tape_error(vertical, camera.project)[[4, 9]]]
        # Single tape: use the nominal marker distances to constrain transverse tilt.
        residual = list(20 * horizontal)
        for key in TRAIN:
            points = [
                camera.project(x, y, HEIGHT[key]) for x, y in still["markers"][key]
            ]
            residual.extend(lengths(points) - lengths(LAYOUT))
        return np.array(residual)

    params = np.array([1540.0, 0.0, 0.0])
    if vertical is not None:
        params = np.append(params, 1.0)
    for _ in range(12):
        residual = errors(params)
        jac = np.stack(
            [
                (errors(params + step) - residual) / 1e-6
                for step in np.eye(len(params)) * 1e-6
            ],
            axis=1,
        )
        params -= np.linalg.lstsq(jac, residual, rcond=None)[0]
    camera = plane(params)
    if not 500 < camera.height < 4000 or not 0.9 < camera.y_scale < 1.1:
        raise ValueError("Check camera intrinsics")
    return camera


def validate(still, camera):
    for ticks in (still["ticks"], still.get("vertical_ticks")):
        if ticks is not None and not np.all(
            np.abs(tape_error(ticks, camera.project)) <= 3
        ):
            raise ValueError("Check tick positions, camera movement and tape height")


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
        errors = tape_error(ticks, project)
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
        if "vertical_ticks" in still:
            vertical = [video(*p) for p in still["vertical_ticks"]]
            errors = tape_error(vertical, project)
            unseen = np.delete(errors, [0, 4, 9])
            print(
                label,
                "mm: Y 900 reading / holdout RMS / max abs",
                *[
                    round(v, 3)
                    for v in [900 + errors[-1], rms(unseen), max(abs(unseen))]
                ],
            )
    return pixel_affine(matrix, rows)


def pixel_affine(matrix, rows):
    # Vision.components reports full-frame patch coordinates. The SSL pixel
    # fields reflect the crop (notably P20 Pro at 240 fps). Recover the zoom
    # from the two coordinate fields of the same detection.
    ratios = []
    for row in rows:
        for x, y, _, u, v, h in row["poses"].values():
            if math.hypot(x, y) > 80:
                ratios.append(
                    math.hypot(u - 640, v - 360) * (1540 - h) / (950 * math.hypot(x, y))
                )
    if not ratios:
        raise ValueError("Missing off-centre detection for zoom")
    zoom = float(np.median(ratios))
    if not 0.95 < zoom < 2 or np.std(ratios) > 0.001:
        raise ValueError("Inconsistent capture zoom")
    print("pixel zoom", round(zoom, 4))
    matrix = matrix.copy()
    matrix[2] += (1 - 1 / zoom) * (np.array([640, 360]) @ matrix[:2])
    matrix[:2] /= zoom
    return matrix.T.tolist()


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
    validate(still, camera)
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
        save(profile)
        print("Enabled", PROFILE)


if __name__ == "__main__":
    main()
