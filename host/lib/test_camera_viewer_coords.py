"""カメラの共通座標と原画像座標の表示を、機体接続なしで検証する。"""
import importlib.util
import os
import unittest
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6が必要です")
class CameraViewerCoordsTest(unittest.TestCase):
    def test_paired_and_multicast(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from host.apps import cam_viewer as viewer
        app = viewer.QApplication.instance() or viewer.QApplication([])
        with patch.object(viewer.threading.Thread, "start"), \
                patch.object(viewer, "build_debug_connection_config", return_value=dict(
                    api_server="local", mcast_group="group", mcast_port=5107)):
            window = viewer.CameraWindow(7)
        try:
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
                self.assertIn("中心 (-133, 60)", window.coords_label.text())
                window.common_coords.click()
                self.assertIn(f"画像 {xy}", window.coords_label.text())
                window.common_coords.click()
            window.paired_coords = (640, 360, 45)
            window.refresh_coords()
            self.assertIn("中心 (0, 0)", window.coords_label.text())
            window.paired_coords = (0, 0, 0)
            window.refresh_coords()
            self.assertIn("未検出", window.coords_label.text())
        finally:
            window.close()
            app.processEvents()
