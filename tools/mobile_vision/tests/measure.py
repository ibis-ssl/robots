"""Measure the phone link and marker geometry without PC UDP forwarding."""

import argparse
import csv
import json
import math
import statistics as stats
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/pc"))
import itertools

import calibration
import stream
from protocol import Packet

HEADER = struct.Struct(">BHI6QH")
PATCHES = struct.Struct(">B10f")
MEASURE = 1 << 19


def records(conn, mode, vp, seconds):
    flags = (mode << 20) | 65535 | stream.HEARTBEAT | MEASURE | (int(vp) << 17)
    conn.settimeout(5)
    conn.sendall(struct.pack(">I", flags))
    probes = {}
    last_probe = start = 0
    with conn.makefile("rb") as reader:
        while True:
            now = time.perf_counter_ns()
            if now - last_probe >= 80_000_000:
                seq = len(probes) + 1
                request = struct.pack(">I", (1 << 31) | seq)
                last_probe = probes[seq] = time.perf_counter_ns()
                conn.sendall(request)
            header = reader.read(HEADER.size)
            if len(header) != HEADER.size:
                raise EOFError
            tag, size, ack, t2, t3, sensor, entry, recognition, ready, length = (
                HEADER.unpack(header)
            )
            if tag != 1 or not HEADER.size + length <= size <= 2048:
                raise ValueError("Install a measurement-capable APK")
            body = reader.read(size - HEADER.size)
            t4 = time.perf_counter_ns()
            if len(body) != size - HEADER.size:
                raise EOFError
            packet = Packet.FromString(body[:length])
            if not packet.IsInitialized() or not packet.HasField("detection"):
                raise ValueError("Invalid detection")
            if vp and packet.HasField("source") and packet.source != 3:
                raise RuntimeError("VP unavailable")
            if (packet.source == 3) != vp:
                continue
            if not start:
                start = t4
            patches = {i: points for i, *points in PATCHES.iter_unpack(body[length:])}
            d = packet.detection
            yield {
                "mode": mode,
                "frame": d.frame_number,
                "elapsed": (t4 - start) * 1e-9,
                "ack": ack,
                "t1": probes.get(ack),
                "t2": t2,
                "t3": t3,
                "t4": t4,
                "sensor": sensor,
                "entry": entry,
                "recognition": recognition,
                "ready": ready,
                "patches": patches,
                "poses": {
                    r.robot_id: [
                        r.x,
                        r.y,
                        r.orientation,
                        r.pixel_x,
                        r.pixel_y,
                        r.height,
                    ]
                    for r in d.robots_yellow
                },
            }
            if t4 - start >= (seconds + 2) * 1e9:
                return


def acquire(args):
    if args.wifi:
        from wifi import Wireless

        wifi = Wireless()
    else:
        server = stream.server()
        server.settimeout(10)
        stream.capture_mode = args.mode
    try:
        if not args.wifi and not stream.launch(args.mode):
            raise RuntimeError("ADB failed")
        for attempt in range(10):
            try:
                conn = wifi.connect() if args.wifi else server.accept()[0]
            except OSError:
                if attempt == 9 or not args.wifi:
                    raise
                time.sleep(0.4)
                continue
            with conn:
                try:
                    return list(records(conn, args.mode, args.vp, args.seconds))
                except (EOFError, ConnectionResetError):
                    if attempt == 9:
                        raise
                    time.sleep(0.4)
                finally:
                    try:
                        conn.sendall(struct.pack(">I", 255 << 20))
                    except OSError:
                        pass
    finally:
        time.sleep(1)
        if not args.wifi:
            server.close()
            if stream.usb_device:
                stream.adb("reverse", "--remove", "localabstract:p20ssl")


def quantile(data, q):
    return sorted(data)[max(0, math.ceil(len(data) * q) - 1)]


def clocks(rows):
    # Minimum adjusted round trip in each 3 s block. Interpolate offsets to
    # track frequency mismatch without folding Wi-Fi queueing into clock drift.
    best = {}
    seen = set()
    for r in rows:
        if not r["t1"] or r["ack"] in seen:
            continue
        seen.add(r["ack"])
        a = r["t2"] - r["t1"]
        b = r["t3"] - r["t4"]
        rtt = a - b
        bucket = int(r["elapsed"] // 3)
        if 0 <= rtt < best.get(bucket, (math.inf,))[0]:
            best[bucket] = (rtt, r["t4"], (a + b) / 2)
    if not best:
        raise ValueError("No clock replies")
    # A partial block can contain only a delayed reply.
    cutoff = 2 * min(rtt for rtt, _, _ in best.values())
    points = [p for p in best.values() if p[0] <= cutoff]
    for r in rows:
        x = r["t4"]
        before = after = points[0]
        for p in points:
            after = p
            if p[1] >= x:
                break
            before = p
        f = (x - before[1]) / max(1, after[1] - before[1])
        r["offset"] = before[2] + f * (after[2] - before[2])
    return points


def frame_times(path):
    """Use the archived probes without opening a camera or a network connection."""
    rows = []
    names = {
        "t1": "pc_probe_ns",
        "t2": "phone_probe_ns",
        "t3": "phone_write_ns",
        "t4": "pc_rx_ns",
        "sensor": "sensor_ns",
        "entry": "entry_ns",
        "recognition": "recognition_ns",
        "ready": "ready_ns",
    }
    with path.open(encoding="utf-8-sig", newline="") as f:
        for fields in csv.DictReader(f):
            r = {name: int(fields[column]) for name, column in names.items()}
            if not rows:
                start = r["t4"]
            r.update(
                ack=r["t1"],
                elapsed=(r["t4"] - start) * 1e-9,
                frame=int(fields["frame"]),
                count=int(fields["count"]),
            )
            rows.append(r)
    if len(rows) < 2 or rows[-1]["elapsed"] <= 0:
        raise ValueError("Need at least two different receive times")
    return rows


def report(rows, mapping=None, *, archived=False):
    points = clocks(rows)
    print("sync min RTT by block (ms)", [round(p[0] * 1e-6, 3) for p in points])
    if archived:
        pairs = itertools.pairwise(rows)
        print(
            "frames",
            len(rows),
            "empty",
            sum(not r["count"] for r in rows),
            "missing",
            sum(max(0, b["frame"] - a["frame"] - 1) for a, b in pairs),
        )
        print(
            "max arrival interval (ms)",
            round(
                max(b["t4"] - a["t4"] for a, b in itertools.pairwise(rows)) * 1e-6, 3
            ),
        )
    if not archived or rows[-2]["elapsed"] > 2:
        rows = [r for r in rows if r["elapsed"] >= 2]
    print(
        len(rows),
        "frames",
        round((len(rows) - 1) / (rows[-1]["elapsed"] - rows[0]["elapsed"]), 1),
        "fps",
    )
    print("worst selected half RTT (ms)", round(max(p[0] for p in points) * 5e-7, 3))
    print("ms: p50 p95 p99 min max")
    for r in rows:
        r["rx"] = r["t4"] + r["offset"]
    for a, b in [
        ("sensor", "entry"),
        ("entry", "recognition"),
        ("recognition", "ready"),
        ("ready", "t3"),
        ("t3", "rx"),
        ("entry", "rx"),
        ("sensor", "rx"),
    ]:
        if a == "sensor" and not rows[0]["sensor"]:
            continue
        ns = [r[b] - r[a] for r in rows]
        print(
            a,
            b,
            *[
                round(t * 1e-6, 3)
                for t in (
                    stats.median(ns),
                    quantile(ns, 0.95),
                    quantile(ns, 0.99),
                    min(ns),
                    max(ns),
                )
            ],
        )
    if archived:
        return
    print("Calibrated" if mapping else "Default scale")
    for i in sorted(set().union(*(r["poses"] for r in rows))):
        pts = [r["poses"][i] for r in rows if i in r["poses"]]
        if mapping:
            pts = [mapping.project(*p[3:]) for p in pts]
        x, y = map(stats.mean, zip(*[p[:2] for p in pts]))
        jitter = [math.hypot(a - x, b - y) for a, b, *_ in pts]
        print(
            "ID",
            i,
            len(pts),
            "xy/mm",
            round(x, 2),
            round(y, 2),
            "radial p95",
            round(quantile(jitter, 0.95), 3),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", type=int, choices=(30, 120, 240), default=120)
    p.add_argument("--vp", action="store_true")
    p.add_argument("--wifi", action="store_true")
    p.add_argument("--seconds", type=int, default=10)
    p.add_argument("--save", type=Path)
    p.add_argument(
        "--frames",
        type=Path,
        help="inspect timing of an existing measurement CSV offline",
    )
    args = p.parse_args()
    if args.frames:
        try:
            report(frame_times(args.frames), archived=True)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            p.error(str(exc))
        sys.exit(0)
    if args.seconds < 1:
        p.error("positive duration required")
    rows = acquire(args)
    if args.save:
        args.save.parent.mkdir(exist_ok=True, parents=True)
        args.save.write_text(json.dumps(rows))
    if args.wifi:
        from wifi import Wireless

        identity = Wireless().certificate
    else:
        identity = stream.usb_device.encode()
    report(rows, calibration.load(identity, args.mode))
