"""SSL-Vision、Vision Processor、MobileVisionの復号、時間窓、記録を検証する。"""

import csv
import math
import struct
import tempfile
import time
import unittest

from host.lib.main_network_log import SessionLog
from host.lib.ssl_vision import VisionReceiver, decode_detection


def packet(frame, t, robot=0, confidence=1, offset=0, *, blue=False, camera=0, source=None, yaw=True):
    # x=0.3t+t²、y=−0.5t²。座標の単位はmm。
    data = struct.pack("<BfBBB", 13, confidence, 16, robot, 29)
    data += struct.pack("<fBfBf", 1000*(.3*t+t*t)+offset, 37, -500*t*t, 45, math.pi/2)
    if not yaw:
        data = data[:-5]
    detection = struct.pack("<BBBdBBBB", 8, frame, 17, 1000+t, 32, camera, 58 if blue else 50, len(data)) + data
    detection += struct.pack("<Bd", 25, 1000+t+.004)
    return bytes((10, len(detection))) + detection + (b"" if source is None else bytes((24, source)))


class TestSSLVision(unittest.TestCase):
    def test_decode(self):
        n, stamp, camera, source, robots = decode_detection(packet(10, .1))
        self.assertEqual((n, stamp), (10, 1000.1))
        self.assertAlmostEqual(robots["yellow", 0][0], .04)
        self.assertFalse(decode_detection(packet(0, 0, confidence=.01))[4])
        for data in (b"", b"\xff", packet(1, .1)[:-1]):
            self.assertIsNone(decode_detection(data))

    def test_frame_rates(self):
        for hz in (30, 60, 120):
            with self.subTest(hz=hz):
                rx = VisionReceiver(robot_id=0)
                for i in range(hz):
                    rx.handle(packet(i, i/hz), i/hz)
                samples = rx.history.snapshot()
                self.assertGreater(len(samples), hz * .8)
                for sample in samples:
                    self.assertAlmostEqual(sample.accel, math.sqrt(5), places=4)

    def test_home_unicast_does_not_leak_into_field_vision(self):
        rx = VisionReceiver(robot_id=0, group="224.5.23.2")
        data = packet(1, .1)
        rx.handle(data, .1, ("127.0.0.1", 23111))
        self.assertFalse(rx.window)
        rx.handle(data, .1, ("192.168.20.2", 23111))
        self.assertEqual(len(rx.window), 1)

    def test_camera_team_and_processor(self):
        receiver = VisionReceiver(team="blue", robot_id=0, group="224.5.23.2")
        for i in range(28):
            now = i / 60
            receiver.handle(packet(i, now, camera=1), now)
            for camera in (2, 3):
                receiver.handle(packet(i, now, camera=camera, source=3, blue=True,
                                       offset=1000*camera, yaw=False), now)
        self.assertEqual(receiver.stream, (2, 3))
        sample = receiver.history.snapshot()[-1]
        self.assertTrue(math.isnan(sample.bvx))
        self.assertAlmostEqual(sample.ax, 2, places=3)
        receiver.handle(packet(31, .5, camera=3, blue=True), .5)
        self.assertEqual(receiver.stream, (2, 3))
        receiver.handle(packet(50, .9, camera=3, blue=True), .9)
        self.assertEqual(receiver.stream, (3, None))
        self.assertFalse(receiver.history.snapshot())
        receiver.select_camera(1)
        receiver.handle(packet(51, .92, camera=3, blue=True), .92)
        self.assertIsNone(receiver.stream)
        receiver.handle(packet(51, .92, camera=1, blue=True, source=2), .92)
        self.assertEqual(receiver.stream, (1, 2))

    def test_capture_time_and_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            log = SessionLog(0, folder)
            receiver = VisionReceiver(robot_id=0, recorder=log)
            try:
                for i in range(48):
                    # 到着時刻には揺れがある。重複パケットも届く。
                    for _ in range(2):
                        receiver.handle(packet(i, i/120), log.start + i//3*.025)
            finally:
                log.close()
            self.assertIsNone(log.error)
            with (log.path / "vision.csv").open(encoding="utf-8-sig") as f:
                raw = list(csv.DictReader(f))
            with (log.path / "tracker.csv").open(encoding="utf-8-sig") as f:
                derived = list(csv.DictReader(f))
            self.assertEqual(len(raw), 48)
            self.assertEqual((raw[0]["input"], raw[0]["camera_id"]), ("mobile-vision", "0"))
            self.assertGreater(len(derived), 20)
            self.assertAlmostEqual(float(raw[0]["t_sent"]), 1000.004)
            self.assertTrue(all(float(r["ready_s"]) >= 0 for r in derived))
            for r in derived:
                self.assertEqual((r["input"], r["camera_id"]), ("mobile-vision", "0"))
                self.assertEqual(r["rx_s"], raw[int(r["frame_number"])]["rx_s"])
                self.assertAlmostEqual(float(r["ax"]), 2, places=4)
                self.assertAlmostEqual(float(r["ay"]), -1, places=4)
                self.assertAlmostEqual(float(r["accel_m_s2"]), math.sqrt(5), places=4)
                self.assertAlmostEqual(float(r["vx"]), .3 + 2*(float(r["timestamp"])-1000), places=5)

    def test_late_burst_with_continuous_capture_time(self):
        rx = VisionReceiver(robot_id=0)
        for i in range(40):
            rx.handle(packet(i, i/120), (i//20)*.167 + i*.00001)
        self.assertGreater(len(rx.history.snapshot()), 22)

    def test_sensor_file_error_does_not_stop_command_logging(self):
        from cm4.bridge.packet_codec import build_packet
        from host.lib.main_network import neutral_command

        with tempfile.TemporaryDirectory() as folder:
            log = SessionLog(0, folder)
            try:
                deadline = time.monotonic() + 2
                while not log.ready and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue(log.ready)
                (log.path / "vision.csv").mkdir()
                log.record("vision", log.start, 1, 0, "yellow", 0, 0, 0, 0, 1)
                log.record("tx", log.start, build_packet(neutral_command()), None)
            finally:
                log.close()
            self.assertIsNone(log.error)
            self.assertIn("vision.csv", log.sensor_error)
            with (log.path / "commands.csv").open(encoding="utf-8-sig") as f:
                row, = csv.DictReader(f)
            self.assertTrue(int(row["flags"]) & 8)

    def test_gaps_id_change_and_jump(self):
        rx = VisionReceiver(robot_id=0)
        for i in range(20):
            rx.handle(packet(i, i/120), i/120)
        count = len(rx.history.snapshot())
        self.assertGreater(count, 0)
        rx.handle(packet(20, 20/120, offset=100), 20/120)
        rx.handle(packet(21, .5), .5)
        self.assertEqual(len(rx.history.snapshot()), count)
        rx.select("yellow", 1)
        for i in range(30):
            rx.handle(packet(i, .6+i/120), .6+i/120)
        self.assertFalse(rx.history.snapshot())
        self.assertFalse(rx.window)
