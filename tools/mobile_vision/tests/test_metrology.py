"""Offline checks for calibration and link clock alignment."""

import importlib.util
import json
import math
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/pc"))
import calibration
import measure


class Metrology(unittest.TestCase):
    @unittest.skipUnless(
        importlib.util.find_spec("numpy"), "use uv run --with numpy to test fitting"
    )
    def test_reference_still(self):
        import calibrate

        data = json.loads(Path(__file__).with_name("still.example.json").read_text())
        camera = calibrate.fit(data)
        for i, d in enumerate(calibrate.distances(data["ticks"], camera.project)):
            self.assertAlmostEqual(d, 100 * i, delta=0.5)
        # Changing the held-out data must not alter the fitted camera.
        data["ticks"][6] = [1000, 1000]
        del data["markers"]["3"]
        self.assertEqual(camera, calibrate.fit(data))

    @unittest.skipUnless(
        importlib.util.find_spec("numpy"), "use uv run --with numpy to test fitting"
    )
    def test_cross_tapes(self):
        import calibrate

        data = json.loads(Path(__file__).with_name("cross.example.json").read_text())
        camera = calibrate.fit(data)
        calibrate.validate(data, camera)
        self.assertAlmostEqual(camera.y_scale, 0.99617, places=4)
        for key, tolerance in [("ticks", 0.31), ("vertical_ticks", 1.3)]:
            errors = calibrate.tape_error(data[key], camera.project)
            self.assertLess(max(abs(errors)), tolerance)
        # Held-out marks detect movement without steering the fit.
        data["vertical_ticks"][3][1] += 25
        self.assertEqual(camera, calibrate.fit(data))
        with self.assertRaises(ValueError):
            calibrate.validate(data, camera)
        data["vertical_ticks"] = data["ticks"][:10]
        with self.assertRaises(ValueError):
            calibrate.fit(data)

    def test_tilted_plane(self):
        camera = calibration.Plane(640, 360, 900, 1500, 0.6, 0)
        self.assertEqual(camera.project(640, 360), (0, 0))
        # Centre ray crosses a 100 mm elevated plane 75 mm right of the origin.
        self.assertAlmostEqual(camera.project(640, 360, 100)[0], 75)
        self.assertAlmostEqual(camera.project(640, 264)[1], 200)
        self.assertLess(
            math.dist((0, 0), camera.project(740, 360)),
            math.dist((0, 0), camera.project(540, 360)),
        )

    def test_profile_scope(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "calibration.json"
            self.assertIsNone(calibration.load(b"usb", 120, file))
            data = {
                "devices": [calibration.device_key(b"usb")],
                "plane": asdict(calibration.Plane(640, 360, 900, 1500, 0, 0)),
                "modes": {"120": [[1, 0, 0], [0, 1, 0]]},
            }
            del data["plane"]["y_scale"]  # legacy single-tape profile
            file.write_text(json.dumps(data))
            self.assertIsNotNone(calibration.load(b"usb", 120, file))
            self.assertIsNone(calibration.load(b"other", 120, file))
            self.assertIsNone(calibration.load(b"usb", 30, file))
            data["plane"]["nx"] = 1
            file.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                calibration.load(b"usb", 120, file)

    def test_clock_subtracts_phone_wait_and_discards_late_tail(self):
        def row(ack, elapsed, outward, back):
            t = elapsed * 1_000_000_000 + 1
            offset = 100_000
            received = t + offset + outward
            sent = received + 12_000_000
            return {
                "t1": t,
                "t2": received,
                "t3": sent,
                "t4": sent - offset + back,
                "ack": ack,
                "elapsed": elapsed,
            }

        rows = [
            row(1, 0, 12, 8),
            row(2, 1, 5, 5),
            row(2, 2, 1, 1),
            row(3, 3, 10, 10),
            row(4, 6, 20, 50),
        ]
        self.assertEqual([p[0] for p in measure.clocks(rows)], [10, 20])
        for r in rows:
            self.assertEqual(r["offset"], 100_000)

    def test_no_clock_reply(self):
        with self.assertRaises(ValueError):
            measure.clocks([{"t1": None}])
