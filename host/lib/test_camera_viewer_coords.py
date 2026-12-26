"""カメラの共通座標の表示を、機体接続なしで検証する。"""
import importlib.util
import os
import unittest
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6が必要です")
class CameraViewerCoordsTest(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from host.apps import cam_viewer as viewer
        app = viewer.QApplication.instance() or viewer.QApplication([])
        with patch.object(viewer.threading.Thread, "start"), \
                patch.object(viewer, "build_debug_connection_config", return_value=dict(
                    api_server="local", mcast_group="group", mcast_port=5107)):
            window = viewer.CameraWindow(7)
        self.app = app
        self.window = window

    def tearDown(self):
        self.window.close()
        self.app.processEvents()

    def test_display_geometry(self):
        import cv2
        import numpy as np
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        window = self.window
        window.show()
        raw, mask = window.raw_label, window.mask_label
        raw.roi_selected.disconnect()
        selected = []
        raw.roi_selected.connect(selected.append)
        origins = []
        for w, h, x, y, top in [(640, 480, 240, 300, 0), (1280, 720, 480, 480, 45)]:
            packet = cv2.imencode(".png", np.zeros((h, w), np.uint8))[1].tobytes()
            window.update_pair(7, packet, packet, (x, y, 100))
            self.app.processEvents()
            origins.append([label.parentWidget().pos() for label in (raw, mask)])
            for label in (raw, mask):
                self.assertEqual(label.geometry().getRect(), (0, top, 480, 360 - 2 * top))
                image = label.parentWidget().grab().toImage()
                self.assertEqual(image.pixelColor(180, 225).name(), "#ff0000")
                if top:
                    self.assertEqual(image.pixelColor(180, 20).name(), "#202020")
        self.assertEqual(*origins)
        QTest.mouseClick(raw.parentWidget(), Qt.LeftButton, pos=QPoint(80, 20))
        self.assertEqual(selected, [])
        QTest.mousePress(raw, Qt.LeftButton, pos=QPoint(60, 30))
        QTest.mouseRelease(raw, Qt.LeftButton, pos=QPoint(119, 89))
        self.assertEqual(selected, [(160, 80, 160, 160)])

    def test_paired_and_multicast(self):
        window = self.window
        self.assertFalse(hasattr(window, "common_coords"))
        window.update_coords("55,361,490,119,0,-133,60")
        self.assertIn("中心 (-133.000, 60.000)", window.coords_label.text())
        for mode, size, xy in [("fast", (640, 480), (55, 361)),
                               ("wide", (1280, 720), (111, 601))]:
            window.mode_size = size
            window.current_mode = mode
            window.paired_coords = (*xy, 200)
            window.refresh_coords()
            window.update_coords("320,240,40,119,0,0,0")
            expected = "-132.500, 60.500" if mode == "fast" else "-132.250, 60.250"
            self.assertIn(f"中心 ({expected})", window.coords_label.text())
        window.paired_coords = (640, 360, 45)
        window.refresh_coords()
        self.assertIn("中心 (0.000, 0.000)", window.coords_label.text())
        window.paired_coords = (0, 0, 0)
        window.refresh_coords()
        self.assertIn("未検出", window.coords_label.text())

    def test_live_preview_stays_on_pc(self):
        import cv2
        import numpy as np
        import time
        from cm4.camera import calibration as cal
        w = self.window
        panel = w.calibration
        panel.connect_server(dict(config=cal.normalize(cal.DEFAULT), defaults=cal.DEFAULT, trial=False))

        def feed(width, height):
            frame = np.zeros((height, width, 3), np.uint8)
            cv2.circle(frame, (width//2 - width//8, height//2), width//32, (0, 85, 255), -1)
            raw = cv2.imencode(".jpg", frame)[1].tobytes()
            w.update_pair(7, raw, b"unused", (0, 0, 0))
            end = time.monotonic() + 2
            while panel.processing and time.monotonic() < end:
                self.app.processEvents()
                time.sleep(0.002)
            self.assertFalse(panel.processing)

        with patch.object(panel, "request") as request:
            panel.live.click()
            w.update_coords("100,200,10,120,0,10,20")
            self.assertIn("映像待ち", w.coords_label.text())
            panel.tabs.setCurrentIndex(3)
            panel.outlines.setChecked(True)
            feed(640, 480)
            self.assertGreater(w.paired_coords[2], 0)
            self.assertAlmostEqual(panel.samples[-1][0], -40, delta=1)
            self.assertIn("PC試行", w.coords_label.text())
            feed(1280, 720)
            self.assertEqual(len(panel.samples), 1)
            self.assertAlmostEqual(panel.samples[-1][0], -40, delta=1)
            panel.fields["min_radius"].setValue(100)
            self.assertFalse(panel.samples)
            feed(1280, 720)
            panel.poll()
            self.assertIn("未検出", w.coords_label.text())
            self.assertIn("PC 検出率 0.0%", panel.metrics.text())
            panel.reset_stats()
            self.assertFalse(panel.samples)
            panel.live.click()
            panel.display_live(panel.stats_generation - 1, None)
            self.assertFalse(panel.samples)
            request.assert_not_called()
