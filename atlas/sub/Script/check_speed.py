"""Capture Atlas UART and WeAct SLCAN. Sends no CAN frames. Run from FW root."""

import argparse, bisect, csv, pathlib, re, struct, time
import serial

p = argparse.ArgumentParser()
p.add_argument("--can", required=True)
p.add_argument("--uart", required=True)
p.add_argument("--seconds", type=float, default=180)
a = p.parse_args()
out = pathlib.Path("doc/logs") / time.strftime("OrionSpeed-%Y%m%d-%H%M%S")
out.mkdir(parents=True)
print(out, flush=True)
frames = []
samples = []
pending = None
last = None
bad = 0
with (
    serial.Serial(a.can, 1000000, timeout=0.1, write_timeout=0.3) as bus,
    serial.Serial(a.uart, 2000000, timeout=0.02) as uart,
    (out / "uart.txt").open("w") as log,
    (out / "bus.slcan").open("wb") as raw,
):
    try:
        for cmd in (b"C", b"V", b"S8", b"O"):
            bus.write(cmd + b"\r")
            reply = bus.read_until(b"\r")
            if not (b"WeAct" in reply if cmd == b"V" else reply == b"\r"):
                raise RuntimeError((cmd, reply))
        t0 = time.perf_counter()
        b = u = b""
        while (t := time.perf_counter() - t0) < a.seconds:
            chunk = bus.read(bus.in_waiting)
            raw.write(chunk)
            lines = (b + chunk).split(b"\r")
            b = lines.pop()
            for line in lines:
                if line.startswith(b"t204"):
                    if not re.fullmatch(rb"t2048[\da-fA-F]{16}", line):
                        bad += 1
                        continue
                    data = bytes.fromhex(line[5:].decode())
                    frames.append((t, data, struct.unpack("<f", data[:4])[0]))
                    if len(frames) == 500:
                        print("CAN ready", frames[-1], flush=True)
            lines = (u + uart.read(uart.in_waiting)).split(b"\n")
            u = lines.pop()
            for line in lines:
                s = line.decode(errors="replace").strip()
                print(f"{t:.6f}", s, file=log)
                d = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", s)}
                if s.startswith("Atlas ") and "tlm" in d:
                    pending = t, d
                elif s.startswith("ESC ") and pending and "eRPM" in d:
                    ts, m = pending
                    pending = None
                    samples.append(
                        (ts, m["sw5"], m["us"], m["tlm"], d["eRPM"], d["fresh"])
                    )
                    if d["eRPM"] or m["sw5"]:
                        last = t
            if last and t - last > 4:
                break
            time.sleep(0.001)
    finally:
        bus.write(b"C\r")
times = [f[0] for f in frames]
with (out / "can204.csv").open("w", newline="") as file:
    w = csv.writer(file)
    w.writerow(["seconds", "payload_hex", "float32"])
    for t, data, v in frames:
        w.writerow([round(t, 6), data.hex(), v])
with (out / "compare.csv").open("w", newline="") as file:
    w = csv.writer(file)
    w.writerow(
        [
            "seconds",
            "sw5",
            "us",
            "tlm",
            "eRPM",
            "fresh",
            "expected_hex",
            "received_hex",
            "offset_ms",
            "match",
        ]
    )
    matched = moving = hits = 0
    for t, sw, us, r, e, fresh in samples:
        expected = struct.pack("<f4x", float(r if r < 32768 else r - 65536))
        nearby = frames[
            bisect.bisect_left(times, t - 0.015) : bisect.bisect_right(times, t + 0.015)
        ]
        best = min(nearby, key=lambda x: abs(x[0] - t), default=(t, b"", 0))
        ok = bool(fresh and e == r * 100 and best[1] == expected)
        hits += ok
        if e:
            moving += 1
            matched += ok
        w.writerow(
            [
                round(t, 6),
                sw,
                us,
                r,
                e,
                fresh,
                expected.hex(),
                best[1].hex(),
                round((best[0] - t) * 1000, 3),
                ok,
            ]
        )
result = dict(
    frames=len(frames),
    invalid=bad,
    padding_errors=sum(any(x[1][4:]) for x in frames),
    peak=max((x[2] for x in frames), default=None),
    samples=len(samples),
    hits=hits,
    moving=moving,
    matched=matched,
)
print(result)
(out / "result.txt").write_text(str(result))
if not moving or hits != len(samples) or bad or result["padding_errors"]:
    raise SystemExit(1)
