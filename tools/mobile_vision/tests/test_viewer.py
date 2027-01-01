"""Exercise the Windows viewer with real Tk widgets but no camera, ADB or network."""

import runpy
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

PC = Path(__file__).resolve().parents[1] / "src/pc"
sys.path.insert(0, str(PC))
import stream
from protocol import Packet


class Viewer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (
            patch.object(sys, "argv", ["viewer.py"]),
            patch.object(stream, "server"),
            patch.object(threading.Thread, "start"),
            patch.object(tk.Tk, "mainloop", tk.Tk.withdraw),
        ):
            module = runpy.run_path(str(PC / "viewer.py"))
        cls.addClassCleanup(setattr, stream, "delivery_mode", None)
        cls.v = module["draw"].__globals__
        cls.addClassCleanup(cls.v["root"].destroy)

    def test_mobilevision_title(self):
        self.assertIn("MobileVision", self.v["root"].title())

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.v["TRACKS"] = Path(temp.name) / "tracks"
        self.v["settings"] = Path(temp.name) / "selected.json"
        self.v["choose"]([0, 7])
        self.v["video"].set(False)
        stream.actual_engine = 0

    def test_quality_and_stale_frames(self):
        d = Packet().detection
        d.robots_yellow.add(robot_id=0)
        self.v["events"].append((time.perf_counter(), d, 0))
        self.v["draw"]()
        self.assertIn("0.0%", self.v["quality"].cget("text"))
        d.robots_yellow.add(robot_id=7)
        self.v["events"].append((time.perf_counter(), d, 0))
        self.v["draw"]()
        self.assertIn("50.0%", self.v["quality"].cget("text"))
        with patch.object(time, "perf_counter", return_value=time.perf_counter() + 2):
            self.v["draw"]()
        self.assertEqual(self.v["live"].cget("text"), "NO DATA")
        self.assertFalse(self.v["quality"].cget("text"))

    def test_csv_failure_then_retry(self):
        tracks = self.v["TRACKS"]
        tracks.touch()
        self.v["save"]()
        self.v["draw"]()
        self.assertEqual(self.v["rec"].cget("text"), "CSV error")
        self.assertIsNone(self.v["logfile"])
        tracks.unlink()
        self.v["save"]()
        self.assertIsNone(self.v["record_error"])
        self.v["save"]()
        self.assertTrue(next(tracks.glob("*.csv")).read_text().startswith("pc_unix,"))

    def test_invalid_jpeg_does_not_stop_redraw(self):
        stream.image_frame = (time.perf_counter(), Packet().detection, b"bad JPEG")
        self.v["camera_view"](1000, 650)
        canvas = self.v["c"]
        labels = [
            canvas.itemcget(i, "text")
            for i in canvas.find_all()
            if canvas.type(i) == "text"
        ]
        self.assertIn("Invalid preview frame", labels)


if __name__ == "__main__":
    unittest.main()
