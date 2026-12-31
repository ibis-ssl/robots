"""Compare stopped positions from the camera and Orion feedback. Offline only.

Input JSON contains vis entries [monotonic_s, [x_mm,y_mm,yaw_rad,...],
other_detections, phase] and fb entries [monotonic_s, decoded_feedback,
phase]. Each run starts at stop_sync, followed by movement and *_hold phases.
"""

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np


def reconstruct(feedback, *, max_missing=2):
    times = np.array([t for t, _, _ in feedback])

    def field(name):
        return np.array([p[name] for _, p, _ in feedback])

    # Fit elapsed seconds per successful DMA registration. Do not integrate
    # network queueing delays as wheel motion. Keep the default two-packet limit.
    if not 0 <= max_missing <= 4:
        raise ValueError("Invalid packet loss limit")
    ticks = np.diff(field("tx_cycle_count")) % 256
    if (
        len(ticks) < 2
        or min(ticks) < 1
        or max(ticks) > max_missing + 1
        or min(np.diff(times)) < 0
    ):
        raise ValueError("Feedback gap, duplicate or reset")
    index = np.r_[0, np.cumsum(ticks)]
    period = float(np.polyfit(index, times - times[0], 1)[0])
    if not 0.0075 < period < 0.0085:
        raise ValueError("Expected Orion feedback at about 125 Hz")
    velocity = np.column_stack([field("global_odom_speed_" + k) for k in "xy"])
    # A CRC-valid frame can still contain a damaged floating-point field.
    if not np.isfinite(velocity).all() or np.max(np.abs(velocity)) > 20:
        raise ValueError("Invalid wheel velocity")
    mouse = 1000 * np.column_stack([field("mouse_odom_" + k) for k in "xy"])
    # Independent calculation using the moving-average local velocity fields,
    # transformed back to global axes. Both originate in the same encoders.
    angle = np.radians(field("imu_yaw_deg"))
    x, y = [field("local_odom_speed_mvf_" + k) for k in "xy"]
    filtered = np.column_stack(
        [x * np.cos(angle) - y * np.sin(angle), x * np.sin(angle) + y * np.cos(angle)]
    )

    def integral(speed, dt):
        increments = (speed[:-1] + speed[1:]) * dt[:, None] * 500
        return np.cumsum(np.vstack([[0, 0], increments]), axis=0)

    result = np.stack(
        [
            mouse,
            integral(velocity, ticks * period),
            integral(velocity, np.diff(times)),
            integral(filtered, ticks * period),
        ],
        axis=1,
    )
    if not np.isfinite(result).all():
        raise ValueError("Invalid odometry")
    return times, result, period, ticks


def evaluate(data, *, max_missing=2):
    fb = data["fb"]
    vis = data["vis"]
    t, xy, period, ticks = reconstruct(fb, max_missing=max_missing)
    vt = np.array([r[0] for r in vis])
    vision = np.array([r[1][:2] for r in vis])
    phases = list(dict.fromkeys(r[-1] for r in fb))
    stops = [p for p in phases if p == "stop_sync" or p.endswith("_hold")]
    if len(stops) < 2 or stops[0] != "stop_sync":
        raise ValueError("Need synchronized start and stopped endpoints")
    endpoints = []
    windows = []
    for ph in stops:
        end = min(
            max(r[0] for r in fb if r[-1] == ph), max(r[0] for r in vis if r[-1] == ph)
        )
        a = (t > end - 0.25) & (t <= end)
        b = (vt > end - 0.25) & (vt <= end)
        if a.sum() < 20 or b.sum() < 15 or np.max(np.ptp(vision[b], axis=0)) > 2:
            raise ValueError("Missing or moving endpoint: " + ph)
        endpoints.append(
            np.vstack([np.median(vision[b], axis=0), np.median(xy[a], axis=0)])
        )
        windows.append(end)
    points = np.asarray(endpoints)
    first, last = windows[0], windows[-1]
    missing = int(np.sum((ticks - 1)[(t[1:] > first) & (t[1:] <= last)]))
    return (
        [s.removesuffix("_hold") for s in stops[1:]],
        points - points[0],
        period,
        missing,
    )


def summarize(name, points):
    # Length of each stop-to-stop displacement, independent of sample rate.
    seg = np.diff(points, axis=0)
    lengths = np.linalg.norm(seg, axis=2)
    errors = seg - seg[:, :1]
    rms = np.sqrt(np.mean(np.sum(errors**2, axis=2), axis=0))
    print(name, "mm: Vision / mouse / wheel / wheel (PC time) / wheel (filtered)")
    for label, values in [
        ("sum", lengths.sum(axis=0)),
        ("distance MAE", np.mean(abs(lengths - lengths[:, :1]), axis=0)),
        ("displacement RMS vs Vision", rms),
        ("final from start", np.linalg.norm(points[-1], axis=1)),
        ("final vs Vision", np.linalg.norm(points[-1] - points[-1, 0], axis=1)),
    ]:
        print(label, values.round(2))


def cruise(data):
    # Use only steady mid-leg intervals, with margins exceeding sensor latency.
    times, xy, _, _ = reconstruct(data["fb"])
    vt = np.array([r[0] for r in data["vis"]])
    cam = np.array([r[1][:2] for r in data["vis"]])
    for name in dict.fromkeys(r[-1] for r in data["cmd"] if not r[4] and r[3] > 0):
        commands = [
            r[0] for r in data["cmd"] if r[-1] == name and not r[4] and r[3] > 0
        ]
        start, end = min(commands) + 0.25, max(commands) - 0.20
        if end - start < 0.4:
            continue

        def fit(t, coords, start=start, end=end):
            mask = (t >= start) & (t <= end)
            dt = t[mask] - (start + end) * 0.5
            if len(dt) < 25 or max(np.diff(dt)) > 0.05:
                raise ValueError("Insufficient cruise data")
            return np.polyfit(dt, coords[mask], 2)

        c = fit(vt, cam)
        slopes = np.array([c[1], fit(times, xy[:, 0])[1], fit(times, xy[:, 1])[1]])
        yield name, end - start, 2 * np.linalg.norm(c[0]) * 0.001, slopes


def cross_validate(runs):
    """Fit only other runs. Return estimates for this mounting and heading."""
    for key, test in runs.items():
        train = np.concatenate([v for k, v in runs.items() if k != key])
        for i, name in ((1, "mouse"), (2, "wheel")):
            x, y = train[:, i], train[:, 0]
            matrix, _, rank, _ = np.linalg.lstsq(x, y, rcond=None)
            if rank < 2:
                raise ValueError("Need two independent training directions")
            gain = (x * y).sum() / (x * x).sum()

            def rms(est, test=test):
                return np.sqrt(np.mean(np.sum((est - test[:, 0]) ** 2, axis=1)))

            yield (
                key,
                name,
                gain,
                matrix.T,
                rms(test[:, i] * gain),
                rms(test[:, i] @ matrix),
            )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("logs", nargs="+", type=Path)
    p.add_argument("--csv", type=Path, required=True)
    args = p.parse_args()
    runs = {}
    with args.csv.open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "run",
                "direction",
                "method",
                "dx_mm",
                "dy_mm",
                "distance_mm",
                "distance_diff_mm",
                "vector_error_mm",
                "end_x_mm",
                "end_y_mm",
            ]
        )
        for path in args.logs:
            data = json.loads(path.read_text())
            legs, points, period, gaps = evaluate(data)
            print(path.stem, round(1000 * period, 4), "ms per tick,", gaps, "missing")
            summarize(path.stem, points)
            for leg, span, acc, speeds in cruise(data):
                print(
                    leg,
                    "cruise seconds",
                    round(span, 2),
                    "fitted m/s^2",
                    round(acc, 4),
                    "Vision / mouse / wheel mm/s",
                    np.linalg.norm(speeds, axis=1).round(2),
                )
            if len(legs) >= 4:
                runs[path] = np.diff(points, axis=0)
            for name, current, delta in zip(
                legs, points[1:], np.diff(points, axis=0), strict=True
            ):
                for i, method in enumerate(
                    ("vision", "mouse", "wheel", "wheel_pc_time", "wheel_filtered")
                ):
                    length = math.hypot(*delta[i])
                    values = [
                        *delta[i],
                        length,
                        length - math.hypot(*delta[0]),
                        math.dist(delta[0], delta[i]),
                        *current[i],
                    ]
                    writer.writerow([path.stem, name, method, *np.round(values, 3)])

    if len(runs) >= 2:
        for path, name, gain, matrix, scalar_rms, xy_rms in cross_validate(runs):
            print(
                "holdout",
                path.stem,
                name,
                "gain",
                round(gain, 4),
                "matrix",
                matrix.round(4),
                "scalar / matrix RMS mm",
                round(scalar_rms, 2),
                round(xy_rms, 2),
            )


if __name__ == "__main__":
    main()
