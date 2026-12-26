"""カメラの共通座標と原画像座標の表示を、機体接続なしで検証する。"""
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
        self.assertTrue(window.common_coords.isChecked())
        window.update_coords("55,361,490,119,0,-133,60")
        self.assertIn("中心 (-133, 60)", window.coords_label.text())
        for mode, size, xy in [("fast", (640, 480), (55, 361)),
                               ("wide", (1280, 720), (111, 601))]:
            window.mode_size = size
            window.current_mode = mode
            window.paired_coords = (*xy, 200)
            window.refresh_coords()
            window.update_coords("320,240,40,119,0,0,0")
            expected = "-132.500, 60.500" if mode == "fast" else "-132.250, 60.250"
            self.assertIn(f"中心 ({expected})", window.coords_label.text())
            window.common_coords.click()
            self.assertIn(f"画像 ({xy[0]:.3f}, {xy[1]:.3f})", window.coords_label.text())
            window.common_coords.click()
        window.paired_coords = (640, 360, 45)
        window.refresh_coords()
        self.assertIn("中心 (0.000, 0.000)", window.coords_label.text())
        window.paired_coords = (0, 0, 0)
        window.refresh_coords()
        self.assertIn("未検出", window.coords_label.text())
