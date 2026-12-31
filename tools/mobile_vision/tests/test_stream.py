"""Offline checks. No camera, network or ADB required."""

import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/pc"))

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
        server.accept.side_effect = [(self.conn, None)]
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

    def test_fragmented_and_coalesced(self):
        stream.configure(129, False)
        frames = self.receive([self.raw[:2], self.raw[2:17], self.raw[17:] + self.raw])
        for _ in range(2):
            _, d = next(frames)
            self.assertEqual([r.robot_id for r in d.robots_yellow], [0, 7])
        raw, destination = self.udp.sendto.call_args.args
        self.assertEqual(destination, ("127.0.0.1", 10006))
        self.assertEqual(Packet.FromString(raw).detection, d)
        self.conn.sendall.assert_called_once_with(struct.pack(">I", (120 << 20) | 129))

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

    def test_empty_selection_still_sends_frames(self):
        stream.configure(0, False)
        frames = self.receive([self.raw])
        _, d = next(frames)
        self.assertEqual(len(d.robots_yellow), 0)
        self.assertEqual(d.frame_number, 40)


if __name__ == "__main__":
    unittest.main()
