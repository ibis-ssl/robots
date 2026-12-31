"""Estimate residual mouse sensor offset from stationary turns, offline only."""

import argparse
import csv
import json
from itertools import groupby
from pathlib import Path

import numpy as np
from compare_headings import mean_yaw


def rotation(yaw):
    c, s = np.cos(yaw), np.sin(yaw)
    return np.array([[c, -s], [s, c]])


def endpoint(data, end):
    fb = [p for t, p, _ in data["fb"] if end - 0.25 < t <= end]
    camera = np.array(
        [pose[:2] for t, pose, _, _ in data["vis"] if end - 0.25 < t <= end]
    )
    if len(fb) < 20 or len(camera) < 15 or np.max(np.ptp(camera, axis=0)) > 2:
        raise ValueError("Missing or moving turn endpoint")
    yaw = np.radians([p["imu_yaw_deg"] for p in fb])
    if np.ptp(np.unwrap(yaw)) > np.radians(1):
        raise ValueError("Turn has not settled")
    mouse = np.array([[p["mouse_odom_x"], p["mouse_odom_y"]] for p in fb]) * 1000
    if not np.isfinite(camera).all() or not np.isfinite(mouse).all():
        raise ValueError("Non-finite turn endpoint")
    return np.median(camera, axis=0), np.median(mouse, axis=0), mean_yaw(yaw)


def turns(data):
    groups = [
        (phase, list(rows)) for phase, rows in groupby(data["fb"], lambda r: r[-1])
    ]
    for i, (phase, rows) in enumerate(groups):
        if phase != "turn":
            continue
        if (
            i == 0
            or i + 1 >= len(groups)
            or groups[i - 1][0]
            not in {"pre_sync", "north_hold", "south_hold", "east_hold", "west_hold"}
        ):
            raise ValueError("Expected a stopped start for each turn")
        after, stopped = groups[i + 1]
        if (
            after == "turn_stop"
            and i + 2 < len(groups)
            and groups[i + 2][0] == "stop_sync"
        ):
            stopped = groups[i + 2][1]
            end = stopped[-1][0]
        elif after == "final_stop":
            # A final stop may be followed by telemetry after the camera exits.
            end = min(stopped[-1][0], max(r[0] for r in data["vis"]))
        else:
            raise ValueError("Missing post-turn stop")
        if end - stopped[0][0] < 0.25:
            raise ValueError("Short post-turn stop")
        v, m, start = endpoint(data, rows[0][0])
        v1, m1, finish = endpoint(data, end)
        delta = np.arctan2(np.sin(finish - start), np.cos(finish - start))
        if abs(delta) < np.radians(15):
            raise ValueError("Turn too small for reliable estimation")
        yield np.degrees(delta), rotation(finish) - rotation(start), v1 - v, m1 - m


def residual_offset(samples):
    # Main already subtracts the nominal lever arm. Only fit the residual.
    matrices, errors = zip(*[(D, m - v) for _, D, v, m in samples])
    return np.linalg.lstsq(np.vstack(matrices), np.concatenate(errors), rcond=None)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args()
    paths = [p.resolve() for p in [args.reference, *args.logs, args.csv]]
    if len(paths) != len(set(paths)):
        parser.error("Use distinct files")
    training = list(turns(json.loads(args.reference.read_text())))
    if not training:
        parser.error("No reference turns")
    offset = residual_offset(training)
    print("Residual offset in body coordinates (mm)", offset.round(4))
    rows = []
    for path in args.logs:
        for angle, D, v, m in turns(json.loads(path.read_text())):
            norm = np.linalg.norm
            values = [angle, norm(v), norm(m), norm(m - v), norm(m - v - D @ offset)]
            print(path.stem, np.round(values, 3))
            rows.append([path.stem, *np.round(values, 6)])
    if not rows:
        parser.error("No test turns")
    with args.csv.open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "run",
                "turn_deg",
                "vision_mm",
                "mouse_mm",
                "error_mm",
                "residual_corrected_error_mm",
            ]
        )
        writer.writerows(rows)


if __name__ == "__main__":
    main()
