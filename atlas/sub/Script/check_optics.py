"""Replay no-ball RC logs or summarize TIM7 interruption trials from Sub UART."""
import argparse
from collections import Counter
from pathlib import Path
from statistics import median


def records(path, tag, width):
    last = None
    missing = 0
    with path.open("rb") as stream:
        for line in stream:
            fields = line.rstrip().split(b",")
            if fields[0] != tag or len(fields) != width + 1 or not all(
                v.isdigit() for v in fields[1:]
            ):
                continue
            seq, *values = map(int, fields[1:])
            gap = last is None or seq != last + 1
            if last is not None and gap:
                missing += max(0, seq - last - 1)
            last = seq
            yield gap, values
    if last is None:
        raise SystemExit("No complete records")
    print("sequence gaps (missing rows):", missing)


def replay(path):
    counts = Counter()
    state = {}
    total = 0
    for gap, row in records(path, b"RC", 26):
        if gap:
            state.clear()
        dark, a, b = row[:3]
        tail = row[-7::2] + [dark]  # v6..v9 and the normal read
        for name, ref in [
            ("original", dark),
            ("median5", median(tail)),
            ("mean5", sum(tail) / 5),
            ("max3", max(tail[-3:])),
            ("on_only", None),
        ]:
            old = state.get(name, (False, False))
            if ref is None:
                new = [v >= 500 or (held and v > 300) for v, held in zip((a, b), old)]
            else:
                new = [ref - v < (2100 if held else 1900) for v, held in zip((a, b), old)]
            state[name] = new
            counts[name] += any(new)
        total += 1
    print("positive pairs /", total, dict(counts))


def steps(path):
    groups = {1: [], 2: [], 3: []}
    for _, row in records(path, b"STEP", 6):
        mask, offset, cycles, wrong, dropout = row
        groups[mask].append((offset, cycles, wrong, dropout))
    for mask, rows in groups.items():
        if not rows:
            raise SystemExit(f"No trials for mask {mask}")
        offsets, cycles, wrong, dropout = zip(*rows)
        offsets = sorted(offsets)
        gaps = [b - a for a, b in zip(offsets, offsets[1:] + [offsets[0] + 1500])]
        print(f"mask={mask} n={len(rows)} max_gap_us={max(gaps)} "
              f"miss={cycles.count(0)} late={sum(c > 320000 for c in cycles)} "
              f"wrong={sum(map(bool, wrong))} dropout={sum(map(bool, dropout))} "
              f"max_us={max(cycles) / 160:.3f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["no-ball", "step"])
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    (steps if args.mode == "step" else replay)(args.log)
