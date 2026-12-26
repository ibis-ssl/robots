"""機体の認識設定の移行、試行・復元、固定画像での編集を検証する。"""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from cm4.camera import calibration as cal, cam_server_v3 as server


from host.lib.ball_calibration import (
    BackgroundScan, background_colors, front_roi, merge_exclusions, register_ball,
)


class ColorTest(unittest.TestCase):
    def setUp(self):
        hsv = np.zeros((480, 640, 3), np.uint8)
        hsv[:] = (55, 130, 180)
        cv2.circle(hsv, (320, 380), 25, (179, 215, 240), -1)
        hsv[320:425, 460:580] = (2, 190, 150)
        self.frame = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        self.p = dict(cal.DEFAULT, **register_ball(self.frame, [front_roi(self.frame)]))

    def test_manual_exclusion(self):
        def detect():
            return cal.detect(self.frame, self.p, server.camera_accel.color_mask)
        self.assertGreater(detect()[0], 450)
        colors = background_colors(self.frame, self.p)
        removed, added, protected = merge_exclusions(self.p, colors)
        self.assertEqual((added, protected), (1, 1))
        self.p.update(exclude_bins=removed)
        self.assertEqual(detect()[:2], (320, 380))
        self.assertEqual(merge_exclusions(self.p, colors)[1], 0)
        self.frame[:, :420] = 0
        self.assertEqual(detect()[2], 0)
        with self.assertRaises(ValueError):
            front_roi(self.frame)

    def test_scan_and_validation(self):
        scan = BackgroundScan("fast")
        for _ in range(2):
            scan.add(np.array([12, 13]))
        self.assertFalse(scan.colors())
        scan.add(np.array([13]))
        self.assertEqual(scan.colors(), [13])
        for ids in [[-1], [cal.BIN_COUNT], [1.2], self.p["ball_bins"]]:
            with self.assertRaises(ValueError):
                cal.normalize(dict(self.p, exclude_bins=ids))
        with self.assertRaises(ValueError):
            register_ball(self.frame, [(0, 0, 50, 50)])

    def test_endpoints(self):
        hsv = np.array([[[0, 0, 0], [179, 255, 255]]], dtype=np.uint8)
        bgr = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        self.assertEqual(cal.color_bins(bgr).tolist(), [0, cal.BIN_COUNT - 1])


class CalibrationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "cam_server_v3_hsv.json"
        self.old = dict(hsv_min=[175, 150, 80], hsv_max=[12, 255, 255])
        self.path.write_text(json.dumps(self.old), encoding="utf8")
        self.enterContext(patch.dict(os.environ, ORION_CAMERA_EXPOSURE="78",
                                     ORION_CAMERA_GAIN="35", ORION_CAMERA_POWER_LINE="2"))
        self.enterContext(patch.multiple(server, saved=server.saved, active=server.active,
                                        hsv_config_path=None, deadline=0, history_since=0,
                                        hsv_min=server.hsv_min.copy(), hsv_max=server.hsv_max.copy()))
        server.load_hsv_config(str(self.path))
        self.api = server.app.test_client()
        self.cfg = self.api.get("/params").json["config"]

    def post(self, action):
        return self.api.post("/params", json=dict(action=action, config=self.cfg))

    def test_original_trial_restore(self):
        self.assertEqual(self.cfg["exposure"], 78)
        self.cfg.update(opening=3, gain=38)
        with patch.object(server, "configure_uvc") as uvc:
            self.assertEqual(self.post("trial").status_code, 200)
            self.assertEqual(server.current(False)["opening"], 3)
            self.assertTrue(server.deadline)
            self.assertEqual(json.loads(self.path.read_text()), self.old)
            self.assertEqual(self.post("restore").status_code, 200)
            self.assertEqual(uvc.call_count, 2)
            self.assertEqual(server.current(False)["opening"], 5)
            self.assertFalse(server.deadline)

    def test_modes_save_reload_and_legacy(self):
        self.cfg["modes"]["wide"] = dict(min_radius=3, hsv_min=[1, 2, 3])
        self.assertEqual(self.post("save").status_code, 200)
        server.load_hsv_config(str(self.path))
        self.assertEqual(server.current(True)["min_radius"], 3)
        self.assertEqual(server.current(False)["min_radius"], 0)
        self.assertEqual(self.api.post("/params", json=self.old).status_code, 200)
        self.assertEqual(server.current(True)["min_radius"], 3)
        self.assertEqual(server.current(True)["hsv_min"], self.old["hsv_min"])

    def test_failed_save(self):
        self.cfg["gain"] = 40
        with patch.object(server, "configure_uvc") as uvc, patch.object(server.os, "replace", side_effect=OSError):
            self.assertEqual(self.post("save").status_code, 500)
            self.assertEqual(uvc.call_args.kwargs["config"]["gain"], 35)
        self.assertEqual(server.current(False)["gain"], 35)
        self.assertEqual(json.loads(self.path.read_text()), self.old)

    def test_invalid_values(self):
        for key, value in [("opening", 6), ("gain", 200), ("circularity", float("nan")),
                           ("min_area", -1), ("hsv_min", [1, 500, 0]), ("modes", {"other": {}})]:
            with self.assertRaises(ValueError):
                cal.normalize(dict(self.cfg, **{key: value}))

    def test_one_target(self):
        for scale in [2, 4]:
            mask = np.zeros((180 * scale, 320 * scale), np.uint8)
            cv2.rectangle(mask, (0,0), (100 * scale, 10 * scale), 255, -1)
            cv2.circle(mask, (150 * scale, 60 * scale), 10 * scale, 255, -1)
            p = dict(self.cfg, circularity=0.7, min_radius=9)
            self.assertEqual(cal.select(mask, p)[:2], (150 * scale, 60 * scale))
            self.assertEqual(cal.select(mask, dict(p, max_area=200))[2], 0)

    def test_snapshot(self):
        frame = np.random.default_rng(4).integers(0, 256, (480, 640, 3), dtype=np.uint8)
        with patch.object(server, "last_frame", frame):
            png = self.api.get("/calibration/frame").data
            np.testing.assert_array_equal(cv2.imdecode(np.frombuffer(png, np.uint8), 1), frame)

    def test_timeout(self):
        self.cfg["opening"] = 3
        self.post("trial")
        server.deadline = 1
        with patch.object(server.time, "sleep", side_effect=[None, StopIteration]), self.assertRaises(StopIteration):
            server.expire_trials()
        self.assertEqual(server.current(False)["opening"], 5)

    def test_offline_edit(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from host.apps import cam_viewer as viewer
        app = viewer.QApplication.instance() or viewer.QApplication([])
        with patch.object(viewer.threading.Thread, "start"), patch.object(
                viewer, "build_debug_connection_config", return_value=dict(api_server="x", mcast_group="x", mcast_port=1)):
            window = viewer.CameraWindow(7)
            self.addCleanup(window.close)
            panel = window.calibration
            panel.connect_server(self.api.get("/params").json)
            frame = np.zeros((480, 640, 3), np.uint8)
            frame[100:200, 100:150] = (178, 220, 220)
            frame[100:200, 150:200] = (2, 220, 220)
            frame = cv2.cvtColor(frame, cv2.COLOR_HSV2BGR)
            panel.finish(window._params_cancel, "frame", cv2.imencode(".png", frame)[1].tobytes())
            panel.region((120, 120, 60, 20))
            panel.region((0, 0, 20, 20), True)
            panel.suggest()
            self.assertGreater(panel.config["hsv_min"][0], panel.config["hsv_max"][0])
            self.assertGreater(window.paired_coords[2], 0)
            panel.scope.setCurrentIndex(2)
            panel.fields["gain"].setValue(41)
            self.assertEqual(panel.config["modes"]["wide"]["gain"], 41)
            self.assertEqual(panel.config["gain"], 35)
            self.assertEqual(json.loads(self.path.read_text()), self.old)
            panel.pause()
            app.processEvents()

    def test_exclusion_widgets(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from host.apps import cam_viewer as viewer
        from host.apps.camera_calibration import recognize_live
        app = viewer.QApplication.instance() or viewer.QApplication([])
        with patch.object(viewer.threading.Thread, "start"), patch.object(
                viewer, "build_debug_connection_config", return_value=dict(api_server="x", mcast_group="x", mcast_port=1)):
            window = viewer.CameraWindow(7)
            self.addCleanup(window.close)
            panel = window.calibration
            panel.connect_server(self.api.get("/params").json)
            frame = np.zeros((480, 640, 3), np.uint8)
            cv2.circle(frame, (320, 300), 25, (179, 220, 230), -1)
            frame[200:300, 440:570] = (2, 195, 145)
            frame = cv2.cvtColor(frame, cv2.COLOR_HSV2BGR)
            panel.finish(window._params_cancel, "frame", cv2.imencode(".png", frame)[1].tobytes())
            panel.front()
            self.assertTrue(panel.config["ball_bins"])
            panel.region((465, 250, 5, 5), True)
            panel.exclude_regions()
            self.assertEqual(window.paired_coords[:2], (320, 300))
            panel.clear_exclusions()
            panel.begin_scan()
            self.assertIsNotNone(panel.scan)
            self.assertFalse(panel.freeze.isEnabled())
            frame[:, :400] = 0
            raw = cv2.imencode(".png", frame)[1].tobytes()
            for _ in range(4):
                panel.display_live(panel.stats_generation, recognize_live(raw, panel.config, False, True))
            panel.end_scan(True)
            self.assertTrue(panel.config["exclude_bins"])
            panel.fields["gain"].setValue(36)
            self.assertTrue(panel.config["exclude_bins"])
            self.assertEqual(recognize_live(raw, panel.config, False)[2][2], 0)
            panel.begin_scan()
            panel.end_scan(False)
            self.assertTrue(panel.config["exclude_bins"])
            self.assertEqual(json.loads(self.path.read_text()), self.old)
            app.processEvents()
