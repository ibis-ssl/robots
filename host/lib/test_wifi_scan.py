"""無線操作を模擬し、要求の解放とエラー時の処理を検証する。"""
import unittest
from unittest.mock import call, patch

from host.lib import wifi_scan


class WindowsScan(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(wifi_scan, "_Session", autospec=True)
        self.session = patcher.start().return_value
        self.addCleanup(patcher.stop)

    def test_release_on_success(self):
        self.session.read.side_effect = [1, 1, 0, 1, 0, 1, 1]
        with wifi_scan.pause_scan("192.168.20.100"):
            self.session.request.assert_called_once_with(False)
        self.assertEqual(self.session.request.call_args_list, [call(False), call(True)])
        self.session.close.assert_called_once()

    def test_release_even_on_error(self):
        self.session.read.side_effect = [1, 1, 0, 1, 1]
        with self.assertRaises(KeyboardInterrupt):
            with wifi_scan.pause_scan("192.168.20.100"):
                raise KeyboardInterrupt
        self.assertEqual(self.session.request.call_args_list, [call(False), call(True)])
        self.session.close.assert_called_once()

    def test_preserve_other_client(self):
        self.session.read.side_effect = [1, 0]
        with wifi_scan.pause_scan("192.168.20.100"):
            pass
        self.session.request.assert_not_called()
        self.session.close.assert_called_once()

    def test_disconnected(self):
        self.session.read.return_value = 4
        with self.assertRaises(OSError), wifi_scan.pause_scan("192.168.20.100"):
            self.fail("無線未接続")
        self.session.request.assert_not_called()
        self.session.close.assert_called_once()

    def test_change_failed(self):
        self.session.read.side_effect = [1, 1, 1, 1, 1]
        with self.assertRaises(OSError), wifi_scan.pause_scan("192.168.20.100"):
            self.fail("抑制失敗")
        self.assertEqual(self.session.request.call_args_list, [call(False), call(True)])
        self.session.close.assert_called_once()

    def test_connection_lost(self):
        self.session.read.side_effect = [1, 1, 0, 4, 4]
        with self.assertRaises(OSError), wifi_scan.pause_scan("192.168.20.100"):
            pass
        self.session.request.assert_called_once_with(False)
        self.session.close.assert_called_once()
