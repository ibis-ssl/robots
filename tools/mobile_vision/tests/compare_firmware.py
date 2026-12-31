"""Compare actual firmware telemetry without fitting or reapplying correction."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from compare_headings import DIRECTIONS, laps, mean_yaw, rms
from compare_odometry import evaluate
from compare_turns import turns


def collect(paths, label, max_missing):
    rows = []
    steps = []
    rotation_errors = []
    for path in paths:
        data = json.loads(path.read_text())
        for lap in laps(data):
            legs, points, _, missing = evaluate(lap, max_missing=max_missing)
            yaw = np.degrees(
                mean_yaw([r[1][2] for r in lap["vis"] if r[-1] in DIRECTIONS])
            )
            delta = np.diff(points[:, :3], axis=0)
            steps.append(delta)
            print(
                label,
                path.stem,
                "yaw",
                round(yaw, 2),
                "missing",
                missing,
                "RMS mm",
                rms(delta)[1:].round(2),
            )
            for name, step in zip(
                legs + ["end"], [*delta, points[-1, :3]], strict=True
            ):
                lengths = np.linalg.norm(step, axis=1)
                errors = np.linalg.norm(step[1:] - step[0], axis=1)
                rows.append(
                    [label, path.stem, name, *np.round([yaw, *lengths, *errors], 6)]
                )
        for angle, _, v, m in turns(data):
            # Keep partial turns visible but exclude them from the quarter-turn RMS.
            error = np.linalg.norm(m - v)
            if 80 <= abs(angle) <= 100:
                rotation_errors.append(error)
            rows.append(
                [
                    label,
                    path.stem,
                    "turn",
                    *np.round([angle, np.linalg.norm(v), np.linalg.norm(m)], 6),
                    "",
                    round(error, 6),
                    "",
                ]
            )
    if not steps:
        raise ValueError(f"No complete laps for {label}")
    delta = np.concatenate(steps)
    print(
        label,
        "distance mm",
        np.linalg.norm(delta, axis=2).sum(axis=0).round(2),
        "RMS mm",
        rms(delta)[1:].round(2),
    )
    if rotation_errors:
        print(
            label,
            len(rotation_errors),
            "quarter turns, mouse RMS mm",
            round(np.mean(np.square(rotation_errors)) ** 0.5, 2),
        )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, nargs="+", required=True)
    parser.add_argument("--after", type=Path, nargs="+", required=True)
    parser.add_argument("--max-missing", type=int, choices=range(6), default=2)
    parser.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args()
    paths = [p.resolve() for p in [*args.before, *args.after, args.csv]]
    if len(paths) != len(set(paths)):
        parser.error("Use distinct input and output files")
    rows = collect(args.before, "before", args.max_missing)
    rows.extend(collect(args.after, "after", args.max_missing))
    with args.csv.open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            [
                "version",
                "source",
                "phase",
                "heading_or_turn_deg",
                "vision_mm",
                "mouse_mm",
                "wheel_mm",
                "mouse_vector_error_mm",
                "wheel_vector_error_mm",
            ]
        )
        writer.writerows(rows)


if __name__ == "__main__":
    main()
