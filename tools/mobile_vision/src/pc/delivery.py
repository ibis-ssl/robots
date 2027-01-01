"""Timed MobileVision link. The envelope stays on the paired connection, never on SSL UDP."""

import base64
import csv
import datetime
import struct
import time
from pathlib import Path

MEASURE, CONTROL = 2, 3
FLAGS = {None: 0, MEASURE: 1 << 28, CONTROL: 1 << 29}
HEADER = struct.Struct(">BHI6QH")
DRAIN = struct.pack(">I", 1 << 30)
ARCHIVE = Path(__file__).resolve().parents[2] / "runtime" / "frames"


class Delivery:
    def __init__(self, mode):
        self.mode = mode
        self.probe = self.t1 = 0
        self.missing = self.rejected = self.received = self.udp_errors = 0
        self.previous = None
        self.last_published = -1
        self.file = None
        self.complete = False
        self.error = None
        self.last_flush = 0

    def request(self, conn):
        # One credit per reply for control. Measurement probes only synchronize clocks.
        if self.mode == CONTROL or time.perf_counter_ns() - self.t1 >= 80_000_000:
            self.probe = self.probe % 0x7FFFFFFF + 1
            self.t1 = time.perf_counter_ns()
            conn.sendall(struct.pack(">I", self.probe | 0x80000000))

    def unpack(self, buf, arrived):
        if buf[0] != self.mode:
            raise ValueError("Update MobileVision APK")
        if len(buf) < HEADER.size:
            return None
        _tag, size, ack, t2, t3, sensor, entry, recognition, ready, length = (
            HEADER.unpack_from(buf)
        )
        if size != HEADER.size + length or not 0 < length <= 1024:
            raise ValueError("Invalid timing envelope")
        if len(buf) < size:
            return None
        self.timing = (
            self.t1 if ack == self.probe else 0,
            t2,
            t3,
            arrived,
            sensor,
            entry,
            recognition,
            ready,
        )
        return buf[HEADER.size : size], buf[size:]

    def fresh(self, now):
        # PC request preceded phone t2. To avoid assuming clock sync, only differences
        # on the same clock are used. This upper bound includes both network legs.
        t1, t2, t3, _, sensor, entry, recognition, ready = self.timing
        if not t1 or not t2 or not 0 < entry <= recognition <= ready <= t3 or t2 > t3:
            return False
        if sensor and not 0 < sensor <= entry:
            return False
        age = now - t1 + t2 - (sensor or entry)
        if not 0 <= age <= (65_000_000 if sensor else 40_000_000):
            return False
        if self.previous is None or self.previous <= self.last_published:
            return False
        self.last_published = self.previous
        return True

    def record(self, d, raw):
        # One row per frame, including no detections. Keep the calibrated packet
        # intact even if a local UDP consumer is absent, late or overloaded.
        gap = 0 if self.previous is None else d.frame_number - self.previous - 1
        self.previous = d.frame_number
        self.missing += max(0, gap)
        if gap < 0:
            self.error = "Non-monotonic frame number"
        self.received += 1
        if self.mode != MEASURE:
            return
        if self.file is None:
            ARCHIVE.mkdir(parents=True, exist_ok=True)
            name = datetime.datetime.now().strftime("frames_%Y%m%d_%H%M%S_%f.partial")
            self.path = ARCHIVE / name
            self.file = self.path.open("x", newline="", encoding="ascii")
            self.writer = csv.writer(self.file)
            self.writer.writerow(
                [
                    "frame",
                    "t_capture",
                    "t_sent",
                    "count",
                    "gap",
                    "pc_probe_ns",
                    "phone_probe_ns",
                    "phone_write_ns",
                    "pc_rx_ns",
                    "sensor_ns",
                    "entry_ns",
                    "recognition_ns",
                    "ready_ns",
                    "ssl_base64",
                ]
            )
        self.writer.writerow(
            [
                d.frame_number,
                d.t_capture,
                d.t_sent,
                len(d.robots_yellow),
                gap,
                *self.timing,
                base64.b64encode(raw).decode("ascii"),
            ]
        )
        if self.timing[3] - self.last_flush >= 250_000_000:
            self.file.flush()
            self.last_flush = self.timing[3]

    def close(self):
        if self.file:
            self.file.close()
            if self.complete and not self.missing and not self.error:
                self.path = self.path.rename(self.path.with_suffix(".csv"))
            self.file = None
