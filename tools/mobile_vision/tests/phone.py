"""Measure an actual phone without forwarding packets to the robot stack."""

import argparse
import collections
import math
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/pc"))
import stream


def report(rows, ids, duration):
    if len(rows) < 2:
        raise RuntimeError("Insufficient frames")
    counts = collections.Counter()
    complete = 0
    skipped = 0
    gaps = []
    for i, (t, frame, found) in enumerate(rows):
        counts.update(found)
        complete += ids == found
        if i:
            prev_t, prev_frame, _ = rows[i - 1]
            gaps.append((t - prev_t) * 1000)
            skipped += max(0, frame - prev_frame - 1)
    print(
        f"frames={len(rows)} fps={len(rows) / duration:.1f} complete={complete}/{len(rows)} "
        f"p99_ms={sorted(gaps)[math.ceil(len(gaps) * 0.99) - 1]:.1f} max_ms={max(gaps):.1f} "
        f"skipped={skipped} ids={dict(sorted(counts.items()))}",
        flush=True,
    )
    return complete / len(rows), max(gaps), set(counts) - ids


def wait_for(condition, timeout=12):
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() >= deadline:
            raise TimeoutError(
                "No stream from phone. Check camera, unlock, pairing and APK."
            )
        time.sleep(0.02)


def run(args):
    rows = []
    stream.capture_mode = args.modes[0]
    stream.configure(65535, args.preview)
    stream.set_engine(args.vp)
    if args.wifi:
        from wifi import Wireless

        server = Wireless()
    else:
        server = stream.server()

    def receive():
        for t, d in stream.packets(server, forward=False):
            rows.append((t, d.frame_number, {r.robot_id for r in d.robots_yellow}))

    passed = True
    threading.Thread(target=receive, daemon=True).start()
    try:
        if not args.wifi and not stream.launch(stream.capture_mode):
            raise RuntimeError("ADB launch failed")
        for index, mode in enumerate(args.modes * args.repeat):
            print(f"mode={mode} engine={'VP' if args.vp else 'MobileVision'}", flush=True)
            old = stream.active
            if mode != stream.capture_mode:
                stream.capture_mode = mode
                stream.configure(65535, args.preview)
                wait_for(lambda old=old: stream.active is not old)
            elif index and old:
                old.shutdown(socket.SHUT_RDWR)
                wait_for(lambda old=old: stream.active is not old)
            start = len(rows)
            wait_for(
                lambda start=start: (
                    len(rows) > start and (not args.preview or stream.image_frame)
                )
            )
            time.sleep(2)
            first = len(rows)
            begin = time.perf_counter()
            time.sleep(args.seconds)
            end = time.perf_counter()
            sample = rows[first:]
            ratio, gap, unexpected = report(sample, set(args.ids), end - begin)
            passed &= not unexpected and len(sample) / (end - begin) >= args.min_fps
            passed &= ratio >= args.min_ratio and gap <= args.max_gap_ms
            passed &= (
                max(sample[0][0] - begin, end - sample[-1][0]) * 1000 <= args.max_gap_ms
            )
    finally:
        stream.capture_mode = 255
        stream.configure(0, False)
        time.sleep(1)
        if not args.wifi and stream.usb_device:
            stream.adb("reverse", "--remove", "localabstract:p20ssl")
    return passed


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--wifi", action="store_true")
    p.add_argument("--vp", action="store_true")
    p.add_argument("--preview", action="store_true")
    p.add_argument(
        "--modes", type=int, nargs="+", choices=(30, 120, 240), default=[120]
    )
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--seconds", type=int, default=10)
    p.add_argument(
        "--ids", type=int, nargs="+", choices=range(16), default=[0, 2, 3, 7]
    )
    p.add_argument("--min-fps", type=float, default=0)
    p.add_argument("--min-ratio", type=float, default=0.99)
    p.add_argument("--max-gap-ms", type=float, default=250)
    args = p.parse_args()
    if (
        min(args.seconds, args.repeat) < 1
        or not 0 <= args.min_fps < math.inf
        or not 0 <= args.min_ratio <= 1
        or not args.max_gap_ms > 0
    ):
        p.error("Check duration, repetitions and limits")
    sys.exit(0 if run(args) else 1)
