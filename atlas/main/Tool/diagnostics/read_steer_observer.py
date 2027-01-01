"""停止中のAtlas Main RTTから4軸の直近の負荷記録を取得する。駆動操作は行わない。"""
import argparse
import csv
import json
import math
import re
import socket
import struct
import time
from pathlib import Path


def signed(x, bits=16):
    return ((x + (1 << (bits-1))) % (1 << bits)) - (1 << (bits-1))


def decode(words, header):
    factor = struct.unpack("<f", struct.pack("<I", header[9]))[0]
    prev = 0
    for n in range(0, len(words), 5):
        us, count, drive, model, state = words[n:n+5]
        if us <= prev:
            raise ValueError("記録時刻が不連続です")
        prev = us
        valid = state >> 24 & 1
        ma = signed(drive >> 16)
        yield dict(us=us, ab=signed(count, 32), deg=signed(count-header[8], 32)*factor,
                   duty_permille=signed(drive), ma=ma if ma != -32768 else None,
                   deg_s=signed(model)/10 if valid else None,
                   residual_ma=signed(model >> 16) if valid else None,
                   mv=state & 65535, pwm_mask=state >> 16 & 7, phase=state >> 20 & 3,
                   init_limit_ma=(1000,1250,1500,1800)[state >> 22 & 3] if header[2]==2 else None,
                   invalid_mod128=state >> 25, start_assist=(state >> 19) & 1)


def read_chunk(sock, wheel, offset, first, length):
    command = f"obs {wheel} {offset} {first:04d} {length:02d}\n".encode()
    pattern = re.compile(rb"OBS %d %d ([0-9A-F]{%d})" % (wheel, first, 8*length))
    for attempt in range(3):
        sock.sendall(command)
        deadline = time.monotonic() + 1.2
        data = b""
        while time.monotonic() < deadline:
            try:
                part = sock.recv(4096)
            except socket.timeout:
                break
            if not part:
                raise ConnectionError("RTT切断")
            data += part
            while b"\n" in data:
                line, data = data.split(b"\n", 1)
                match = pattern.fullmatch(line.strip())
                if match:
                    return [int(match[1][k:k+8], 16) for k in range(0, 8*length, 8)]
                if b"REJECT obs" in line:
                    if attempt == 2:
                        raise RuntimeError(f"obs rejected wheel={wheel} offset={offset} word={first}")
                    break
            else:
                continue
            break
    raise TimeoutError(f"RTT応答なし wheel={wheel} word={first}")


FAULT_NAMES = ("none", "sensor", "can", "delay", "home", "calibration", "remote")
SEEK_REASONS = (
    None, "bad_phase", "adc_invalid", "overcurrent", "adc_stale", "adc_gap",
    "timeout", "ab_step", "span", "travel", "total", "overspeed", "settling",
    "reverse", "center_stall", "moving_stall", "backoff_stall", "interior",
    "retry_used", "budget", "width", "no_progress", "contact_limit",
)


def decode_fault(wheel, words):
    if len(words) != 16:
        raise ValueError("Fault記録の長さが不正です")
    if not any(words):
        return None
    if words[0] != 0x464C5401:
        raise ValueError("未対応のFault記録です")

    def adc(i):
        value = struct.unpack("<f", struct.pack("<I", words[i+1]))[0]
        valid = bool(words[i] & 0x10000)
        return dict(raw=words[i] & 0xffff, valid=valid, sequence=words[i+2], us=words[i+3],
                    ma=value*1000 if valid and math.isfinite(value) else None)

    err = words[1] & 0xffff
    local = words[1] >> 16 & 255
    detail = words[1] >> 24
    return dict(wheel=wheel, fault_axis=(wheel & ~1) + local if local < 2 else None,
                error=err, fault=FAULT_NAMES[err] if err < len(FAULT_NAMES) else "unknown",
                detail=detail, reason=SEEK_REASONS[detail] if detail < len(SEEK_REASONS) else "unknown",
                tick=words[2], ms=words[3], control_us=words[4], phase=words[5] & 255,
                motion_reason=words[5] >> 8 & 255, result=words[5] >> 16 & 255,
                source=words[5] >> 24, ab=signed(words[6], 32), generation=words[7],
                adc=adc(8), previous_adc=adc(12))


def read_axis(sock, wheel, output, header_only=False, fault=False):
    for offset in (0, 1):
        try:
            header = read_chunk(sock, wheel, offset, 0, 12)
            break
        except RuntimeError:
            if offset == 1:
                raise
            time.sleep(.06)
    if header[0] != 0x4F425301 or header[5] != min(header[4], 1000):
        raise ValueError("未対応の記録形式")
    print(wheel, "offset", offset*16, "header", header, flush=True)
    if fault:
        raw = read_chunk(sock, wheel, offset, 5012, 16)
        record = decode_fault(wheel, raw)
        if record and record["generation"] != header[1]:
            raise ValueError("Faultと観測記録の世代が異なります")
        print(wheel, "fault", record, flush=True)
        if output:
            (output/f"axis{wheel}.fault.json").write_text(
                json.dumps(dict(record=record, words=raw), indent=2) + "\n", encoding="utf-8")
    if header_only or (fault and not header[5]):
        return
    if not header[5]:
        raise ValueError("記録なし")
    words = []
    size = 5 * header[5]
    for k in range(0, size, 16):
        words.extend(read_chunk(sock, wheel, offset, k+12, min(16, size-k)))
    if read_chunk(sock, wheel, offset, 0, 10) != header[:10]:
        raise ValueError("読出し中に記録が変化しました")
    rows = list(decode(words, header))
    (output/f"axis{wheel}.json").write_text(json.dumps(dict(header=header, words=words)))
    with (output/f"axis{wheel}.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--port", type=int, default=19030)
    parser.add_argument("--axis", type=int, choices=range(4))
    parser.add_argument("--fault", action="store_true", help="Main v56・ステアv11以降の初回Faultも取得")
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
    with socket.create_connection(("127.0.0.1", args.port), timeout=1) as sock:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        for wheel in range(4) if args.axis is None else [args.axis]:
            read_axis(sock, wheel, args.output, args.output is None, args.fault)


if __name__ == "__main__":
    main()
