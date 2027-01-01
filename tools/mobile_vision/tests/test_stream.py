"""Offline checks. No camera, network or ADB required."""

import base64
import csv
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/pc"))

import calibration
import delivery
import stream
from protocol import Packet


class MobileVision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sdk = Path(
            os.environ.get("ANDROID_HOME") or Path.home() / "AppData/Local/Android/Sdk"
        )
        jar = sdk / "platforms/android-28/android.jar"
        with tempfile.TemporaryDirectory() as folder:
            packet = Path(folder) / "packet.bin"
            subprocess.run(
                [
                    "javac",
                    "--release",
                    "8",
                    "-encoding",
                    "UTF-8",
                    "-cp",
                    str(jar),
                    "-d",
                    folder,
                    "src/android/Vision.java",
                    "src/android/VP.java",
                    "tests/PatternTest.java",
                ],
                cwd=ROOT,
                check=True,
            )
            subprocess.run(
                ["java", "-cp", folder, "local.ssl.home.PatternTest", str(packet)],
                check=True,
            )
            cls.raw = packet.read_bytes()

    def setUp(self):
        stream.capture_mode = 120
        stream.set_engine(False)
        stream.configure(0xFFFF, False)

    def receive(self, chunks):
        self.conn = MagicMock()
        self.conn.__enter__.return_value = self.conn
        self.conn.recv.side_effect = chunks
        server = MagicMock()
        server.accept.side_effect = [(self.conn, None), EOFError()]
        self.udp = MagicMock()
        frames = stream._receive(server, self.udp)
        self.addCleanup(frames.close)
        return frames

    def test_java_packet(self):
        packet = Packet.FromString(self.raw)
        self.assertTrue(packet.IsInitialized())
        self.assertEqual(packet.detection.frame_number, 40)
        robots = packet.detection.robots_yellow
        self.assertEqual([r.robot_id for r in robots], list(range(16)))
        self.assertEqual([robots[i].height for i in (0, 7, 2)], [100, 90, 30])

    def test_crop_only_affects_pixel_coordinates(self):
        robot = Packet.FromString(self.raw).detection.robots_yellow[0]
        self.assertAlmostEqual(robot.pixel_x, 784.5)
        self.assertAlmostEqual(robot.pixel_y, 215.5)
        self.assertAlmostEqual(robot.x, 100 * 1440 / 950, places=4)
        self.assertAlmostEqual(robot.y, 100 * 1440 / 950, places=4)

    def test_calibrated_udp_preserves_preview_pixels(self):
        stream.configure(1, True)
        meta = struct.pack(">H", len(self.raw)) + self.raw + b"jpeg"
        preview = b"\0" + struct.pack(">I", len(meta)) + meta
        mapping = calibration.Calibration(
            calibration.Plane(640, 360, 1000, 1600, 0, 0), [[1, 0, 0], [0, 1, 0]]
        )
        with patch.object(calibration, "load", return_value=mapping):
            _, d = next(self.receive([preview + self.raw]))
        raw = stream.image_frame[1].robots_yellow[0]
        actual = d.robots_yellow[0]
        self.assertEqual(actual.pixel_x, raw.pixel_x)
        self.assertEqual(actual.pixel_y, raw.pixel_y)
        self.assertNotEqual(actual.x, raw.x)
        self.assertAlmostEqual(actual.x, 144.5 * 1.5)
        self.assertAlmostEqual(actual.y, 144.5 * 1.5)
        self.assertAlmostEqual(actual.orientation, raw.orientation)
        self.assertEqual(
            Packet.FromString(self.udp.sendto.call_args.args[0]).detection, d
        )

    def test_fragmented_and_coalesced(self):
        stream.configure(129, False)
        frames = self.receive([self.raw[:2], self.raw[2:17], self.raw[17:] + self.raw])
        for _ in range(2):
            _, d = next(frames)
            self.assertEqual([r.robot_id for r in d.robots_yellow], [0, 7])
        raw, destination = self.udp.sendto.call_args.args
        self.assertEqual(destination, ("127.0.0.1", 10006))
        self.assertEqual(Packet.FromString(raw).detection, d)
        self.conn.sendall.assert_called_once_with(
            struct.pack(">I", (120 << 20) | stream.HEARTBEAT | 129)
        )

    def test_engine_switch_and_preview(self):
        stream.set_engine(True)
        stream.configure(1, True)
        vp = b"\x18\x03" + self.raw
        image = b"test-image"
        data = struct.pack(">H", len(vp)) + vp + image
        preview = b"\0" + struct.pack(">I", len(data)) + data
        frames = self.receive([self.raw + preview[:6], preview[6:] + vp[:1], vp[1:]])
        _, d = next(frames)
        self.assertEqual(stream.actual_engine, 1)
        self.assertEqual(stream.image_frame[1], d)
        self.assertEqual(stream.image_frame[2], image)
        self.assertEqual(len(d.robots_yellow), 1)
        self.udp.sendto.assert_called_once()
        stream.configure(0, False)
        self.assertIsNone(stream.image_frame)

    def test_keepalive_repeats_current_settings(self):
        frames = self.receive([self.raw, self.raw])
        with patch.object(stream.time, "monotonic", side_effect=[1, 2, 4, 4]):
            next(frames)
            next(frames)
        self.assertEqual(self.conn.sendall.call_count, 2)
        self.assertEqual(*self.conn.sendall.call_args_list)

    def test_mode_change_drops_in_flight_data(self):
        frames = self.receive([self.raw + self.raw, self.raw, OSError()])
        next(frames)
        stream.capture_mode = 240
        stream.configure(65535, False)
        with self.assertRaises(EOFError):
            next(frames)
        self.assertEqual(self.udp.sendto.call_count, 1)
        self.assertIsNone(stream.active)

    def envelope(self, mode, frame, probe=1, empty=False):
        p = Packet.FromString(self.raw)
        p.detection.frame_number = frame
        if empty:
            p.detection.ClearField("robots_yellow")
        body = p.SerializeToString()
        return (
            delivery.HEADER.pack(
                mode,
                delivery.HEADER.size + len(body),
                probe,
                105_000_000,
                110_000_000,
                72_000_000,
                100_000_000,
                101_000_000,
                104_000_000,
                len(body),
            )
            + body
        )

    def test_full_measurement_drain(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(delivery, "ARCHIVE", Path(folder)),
            patch.object(stream, "draining", False),
            patch.object(stream, "delivery_mode", delivery.MEASURE),
        ):
            data = b"".join(self.envelope(2, i, empty=(i == 2)) for i in range(50))
            rx = self.receive([data[:29], data[29:], b"\x04", b"\0"])
            next(rx)
            self.assertTrue(stream.drain())
            self.assertEqual(len(list(rx)), 49)
            self.assertEqual(self.udp.sendto.call_count, 50)
            (path,) = Path(folder).glob("*.csv")
            with path.open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([int(r["frame"]) for r in rows], list(range(50)))
            self.assertEqual(rows[2]["count"], "0")
            detection = Packet.FromString(
                base64.b64decode(rows[42]["ssl_base64"])
            ).detection
            self.assertEqual(detection.frame_number, 42)
            self.assertEqual(detection.t_sent, float(rows[42]["t_sent"]))

    def test_disconnect_leaves_partial(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(delivery, "ARCHIVE", Path(folder)),
            patch.object(stream, "delivery_mode", delivery.MEASURE),
        ):
            rx = self.receive([self.envelope(2, 5), self.envelope(2, 8), b""])
            with self.assertRaises(EOFError):
                list(rx)
            self.assertEqual(stream.delivery_status.missing, 2)
            self.assertEqual(len(list(Path(folder).glob("*.partial"))), 1)

    def test_stale_or_wrong_credit_never_forwarded(self):
        with (
            patch.object(stream, "delivery_mode", delivery.CONTROL),
            patch.object(
                stream.time, "perf_counter_ns", return_value=100_000_000
            ) as clock,
        ):

            def read(_):
                t, raw = next(replies)
                clock.return_value = t
                return raw

            replies = iter(
                [
                    (460_000_000, self.envelope(3, 1)),
                    (470_000_000, self.envelope(3, 2, probe=1)),
                    (480_000_000, self.envelope(3, 45, probe=3)),
                    (490_000_000, self.envelope(3, 44, probe=4)),
                    (500_000_000, self.envelope(3, 46, probe=5)),
                ]
            )
            rx = self.receive([])
            self.conn.recv.side_effect = read
            _, current = next(rx)
            self.assertEqual(current.frame_number, 45)
            self.assertEqual(stream.delivery_status.rejected, 2)
            self.udp.sendto.assert_called_once()
            self.assertEqual(next(rx)[1].frame_number, 46)
            self.assertEqual(stream.delivery_status.rejected, 3)
            rx.close()

    def test_usb_reuses_attached_camera(self):
        with (
            patch.object(stream, "active", object()),
            patch.object(stream, "restore_usb", return_value=True),
            patch.object(stream, "adb") as adb,
        ):
            self.assertTrue(stream.launch(120))
            adb.assert_not_called()

    def test_usb_pins_initial_device(self):
        with (
            patch.object(stream, "usb_device", None),
            patch.object(
                stream.subprocess, "check_output", return_value="test-device"
            ) as serial,
            patch.object(stream.subprocess, "run") as command,
        ):
            command.return_value.returncode = 0
            self.assertTrue(stream.restore_usb())
            self.assertTrue(stream.restore_usb())
            serial.assert_called_once()
            self.assertEqual(
                command.call_args.args[0][:3], ["adb", "-s", "test-device"]
            )

    def test_empty_selection_still_sends_frames(self):
        stream.configure(0, False)
        frames = self.receive([self.raw])
        _, d = next(frames)
        self.assertEqual(len(d.robots_yellow), 0)
        self.assertEqual(d.frame_number, 40)


if __name__ == "__main__":
    unittest.main()
