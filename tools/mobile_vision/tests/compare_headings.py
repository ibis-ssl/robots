"""Offline transfer of a frozen wheel calibration to constant-heading laps."""

import argparse
import csv
import json
from itertools import groupby
from pathlib import Path

import numpy as np
from compare_odometry import evaluate

DIRECTIONS = {"east", "north", "west", "south"}
METHODS = ("vision", "mouse", "wheel", "scalar", "world_xy", "body_xy")


def laps(data):
    """Split at turns, never joining endpoints across a stop or a retry."""

    def in_lap(row):
        return row[-1] not in {"idle", "pre_sync", "turn", "turn_stop", "final_stop"}

    for active, group in groupby(data["fb"], in_lap):
        if not active:
            continue
        rows = list(group)
        phases = [name for name, _ in groupby(rows, lambda r: r[-1])]
        legs = [name for name in phases if name in DIRECTIONS]
        expected = ["stop_sync"]
        for name in legs:
            expected.extend([name, name + "_decel", name + "_hold"])
        if set(legs) != DIRECTIONS or len(legs) != 4 or phases != expected:
            print("Skipping incomplete lap:", phases)
            continue
        # Exclude initial yaw synchronization. Keep the final stationary window.
        start = max(t for t, _, name in rows if name == "stop_sync") - 0.5
        end = rows[-1][0]
        yield {
            key: [r for r in data[key] if start <= r[0] <= end] for key in ("fb", "vis")
        }


def mean_yaw(angles):
    if not len(angles):
        raise ValueError("Missing heading")
    z = np.mean(np.exp(1j * np.asarray(angles)))
    if not np.isfinite(z) or abs(z) < 0.99:
        raise ValueError("Expected steady heading")
    return np.angle(z)


def headings(data, legs):
    return np.array(
        [
            mean_yaw(
                [
                    np.radians(p["imu_yaw_deg"])
                    for _, p, phase in data["fb"]
                    if phase == leg
                ]
            )
            for leg in legs
        ]
    )


def fit_reference(data):
    legs, points, _, _ = evaluate(data)
    if len(legs) != 4 or set(legs) != DIRECTIONS:
        raise ValueError("Expected one reference lap")
    theta = mean_yaw(headings(data, legs))
    steps = np.diff(points, axis=0)
    x, y = steps[:, 2], steps[:, 0]
    matrix, _, rank, _ = np.linalg.lstsq(x, y, rcond=None)
    if rank != 2:
        raise ValueError("Need two independent directions")
    return (x * y).sum() / (x * x).sum(), matrix.T, theta


def rotate_correction(wheel, matrix, delta):
    """Apply R(delta) K R(delta)^T to a column displacement."""
    c, s = np.cos(delta), np.sin(delta)
    rotation = np.array([[c, -s], [s, c]])
    return rotation @ matrix @ rotation.T @ wheel


def compare(lap, reference, *, max_missing=2):
    gain, matrix, theta = reference
    legs, points, period, gaps = evaluate(lap, max_missing=max_missing)
    yaw = headings(lap, legs)
    camera = mean_yaw([r[1][2] for r in lap["vis"] if r[-1] in DIRECTIONS])
    mean_yaw(yaw)
    print(
        "Vision deg",
        round(np.degrees(camera), 2),
        "period ms",
        round(period * 1000, 4),
        "missing",
        gaps,
    )
    steps = np.diff(points, axis=0)
    wheel = steps[:, 2]
    body = np.array(
        [
            rotate_correction(w, matrix, angle - theta)
            for w, angle in zip(wheel, yaw, strict=True)
        ]
    )
    vectors = np.stack(
        [steps[:, 0], steps[:, 1], wheel, gain * wheel, wheel @ matrix.T, body], axis=1
    )
    return legs, camera, yaw, vectors


def rms(vectors):
    return np.sqrt(np.mean(np.sum((vectors - vectors[:, :1]) ** 2, axis=2), axis=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument(
        "--max-missing",
        type=int,
        choices=range(5),
        default=2,
        help="Maximum consecutive missing feedback packets in test laps",
    )
    args = parser.parse_args()
    paths = [p.resolve() for p in [args.reference, *args.logs, args.csv]]
    if len(set(paths)) != len(paths):
        parser.error("Reference, test logs and output must be distinct")
    reference = fit_reference(json.loads(args.reference.read_text()))
    gain, matrix, theta = reference
    print("Reference gain", gain, "heading deg", np.degrees(theta), "matrix", matrix)
    print("RMS mm", *METHODS)
    rows = []
    results = []
    for path in args.logs:
        for i, lap in enumerate(laps(json.loads(path.read_text())), 1):
            legs, camera, yaw, vectors = compare(
                lap, reference, max_missing=args.max_missing
            )
            results.append(vectors)
            print(path.stem, i, rms(vectors).round(2))
            for leg, angle, step in zip(legs, yaw, vectors, strict=True):
                for name, vec in zip(METHODS, step, strict=True):
                    values = [
                        np.degrees(camera),
                        np.degrees(angle),
                        *vec,
                        np.linalg.norm(vec),
                        np.linalg.norm(vec - step[0]),
                    ]
                    rows.append(
                        [
                            args.reference.stem,
                            path.stem,
                            i,
                            leg,
                            name,
                            *np.round(values, 6),
                        ]
                    )
    if not results:
        parser.error("No complete test laps")
    print("All", rms(np.concatenate(results)).round(2))
    with args.csv.open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "reference",
                "run",
                "lap",
                "direction",
                "method",
                "vision_lap_deg",
                "imu_leg_deg",
                "dx_mm",
                "dy_mm",
                "length_mm",
                "vector_error_mm",
            ]
        )
        writer.writerows(rows)


if __name__ == "__main__":
    main()
