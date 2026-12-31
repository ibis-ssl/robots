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

    @unittest.skipUnless(
        importlib.util.find_spec("numpy"), "use uv run --with numpy for odometry"
    )
    def test_feedback_integral_and_validation(self):
        import compare_odometry as odom
        import numpy as np

        p = {
            "mouse_odom_x": 0.05,
            "mouse_odom_y": 0,
            "global_odom_speed_x": 0.1,
            "global_odom_speed_y": 0,
            "local_odom_speed_mvf_x": 0.1,
            "local_odom_speed_mvf_y": 0,
            "imu_yaw_deg": 0,
        }
        fb = [
            (i * 0.008, {**p, "tx_cycle_count": (254 + i) % 256}, "hold")
            for i in (0, 1, 3, 4)
        ]
        _, xy, period, ticks = odom.reconstruct(fb)
        self.assertAlmostEqual(period, 0.008)
        self.assertEqual(ticks.tolist(), [1, 2, 1])
        np.testing.assert_allclose(xy[-1, :, 0], [50, 3.2, 3.2, 3.2])
        with self.assertRaises(ValueError):
            odom.reconstruct([*fb, fb[-1]])
        ref = np.array([[100.0, 0.0], [0.0, 100.0], [-100.0, 0.0], [0.0, -100.0]])
        runs = {k: np.stack([ref, ref / 2, ref * 1.1], axis=1) for k in (1, 2)}
        results = list(odom.cross_validate(runs))
        self.assertEqual(len(results), 4)
        for result in results:
            self.assertAlmostEqual(result[-1], 0.0)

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

    def test_save_keeps_other_connections(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "calibration.json"
            old = {
                "devices": [calibration.device_key(d) for d in (b"first", b"wifi")],
                "plane": asdict(calibration.Plane(640, 360, 900, 1500, 0, 0)),
                "modes": {"120": [[1, 0, 0], [0, 1, 0]]},
            }
            file.write_text(json.dumps(old))
            other = {
                **old,
                "devices": [calibration.device_key(b"second")],
                "plane": {**old["plane"], "height": 1400},
            }
            calibration.save(other, file)
            self.assertEqual(calibration.load(b"first", 120, file).plane.height, 1500)
            self.assertEqual(calibration.load(b"second", 120, file).plane.height, 1400)
            calibration.save(
                {**other, "devices": [calibration.device_key(b"wifi")]}, file
            )
            self.assertEqual(calibration.load(b"first", 120, file).plane.height, 1500)
            self.assertEqual(calibration.load(b"wifi", 120, file).plane.height, 1400)
            self.assertIsNone(calibration.load(b"third", 120, file))

    @unittest.skipUnless(
        importlib.util.find_spec("numpy"), "use uv run --with numpy to test fitting"
    )
    def test_crop_maps_visible_pixels_to_original_still(self):
        import calibrate
        import numpy as np

        matrix = np.array([[3.0, 0.1], [0.0, 3.0], [10.0, 30.0]])

        def row(z):
            return {
                "poses": {
                    "7": [
                        100 * 1450 / 950,
                        -50 * 1450 / 950,
                        0,
                        640 + 100 * z,
                        360 + 50 * z,
                        90,
                    ]
                }
            }

        for z in (1.0, 1.445):
            m = calibrate.pixel_affine(matrix, [row(z)])
            np.testing.assert_allclose(
                np.array(m) @ [640 + 100 * z, 360 + 50 * z, 1], [740, 410, 1] @ matrix
            )
        with self.assertRaises(ValueError):
            calibrate.pixel_affine(matrix, [row(1), row(1.445)])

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


@unittest.skipUnless(
    importlib.util.find_spec("numpy"), "use uv run --with numpy to test odometry"
)
class HeadingComparison(unittest.TestCase):
    def test_turn_rotates_calibration_not_displacement(self):
        import numpy as np
        from compare_headings import mean_yaw, rotate_correction

        matrix = np.array([[0.91, 0.07], [0.06, 0.89]])
        east = np.array([100, 0])
        for delta, expected in [
            (0, [91, 6]),
            (math.pi / 2, [89, -7]),
            (math.pi, [91, 6]),
        ]:
            np.testing.assert_allclose(rotate_correction(east, matrix, delta), expected)
        self.assertAlmostEqual(abs(mean_yaw(np.radians([179, -179]))), math.pi)
        with self.assertRaises(ValueError):
            mean_yaw([0, math.pi / 2])

    def test_lap_boundaries_and_aborted_start(self):
        from compare_headings import laps

        phases = ["stop_sync"]
        for name in ("east", "north", "west", "south"):
            phases.extend([name, name + "_decel", name + "_hold"])
        sequence = (
            phases
            + ["turn", "turn_stop"]
            + phases
            + ["turn", "stop_sync", "east", "final_stop"]
        )
        rows = [[i, {}, p] for i, p in enumerate(sequence)]
        runs = list(laps({"fb": rows, "vis": rows}))
        self.assertEqual(len(runs), 2)
        for run in runs:
            for source in ("fb", "vis"):
                self.assertEqual([r[-1] for r in run[source]], phases)
        self.assertLess(runs[0]["vis"][-1][0], runs[1]["fb"][0][0])

    def test_existing_mouse_correction_is_not_applied_twice(self):
        import numpy as np
        from compare_turns import residual_offset, rotation

        offset = np.array([-48.0, 3.0])
        center = np.array([1.5, -2.0])
        forward = rotation(math.pi / 2) - rotation(0)
        sample = (90, forward, center, center + forward @ offset)
        fitted = residual_offset([sample])
        reverse = rotation(-math.pi / 2) - rotation(0)
        np.testing.assert_allclose(center + reverse @ offset - reverse @ fitted, center)
        np.testing.assert_allclose(
            residual_offset([(90, forward, center, center)]), [0, 0]
        )

    def test_offline_loss_limit_and_corrupt_speed(self):
        from compare_odometry import reconstruct

        fields = dict.fromkeys(
            (
                "global_odom_speed_x",
                "global_odom_speed_y",
                "imu_yaw_deg",
                "mouse_odom_x",
                "mouse_odom_y",
                "local_odom_speed_mvf_x",
                "local_odom_speed_mvf_y",
            ),
            0.0,
        )
        rows = [
            [i * 0.008, dict(fields, tx_cycle_count=i), "west"] for i in (0, 1, 6, 7, 8)
        ]
        with self.assertRaises(ValueError):
            reconstruct(rows)
        self.assertAlmostEqual(reconstruct(rows, max_missing=4)[2], 0.008)
        five_lost = [rows[0], rows[2], rows[3], rows[4]]
        with self.assertRaises(ValueError):
            reconstruct(five_lost, max_missing=4)
        self.assertAlmostEqual(reconstruct(five_lost, max_missing=5)[2], 0.008)
        rows[2][1]["global_odom_speed_x"] = -2.687e24
        with self.assertRaises(ValueError):
            reconstruct(rows, max_missing=4)
