"""対象IDの取得、入力切替、待機中の観測の分離を検証する。"""

import unittest
from unittest.mock import Mock, patch

from host.lib.auto_vision import AutoVisionReceiver
from host.lib.test_ssl_vision import packet
from host.lib.test_tracker import packet as tracked_packet, robot


class AutoVisionTest(unittest.TestCase):
    def setUp(self):
        self.log = Mock()
        self.rx = AutoVisionReceiver(dict(robot_id=0, team="blue"), {}, self.log)
        self.addCleanup(self.rx.close)

    def mobile(self, i, **kwargs):
        self.rx.field.handle(packet(i, i/120, **kwargs), i/120, ("127.0.0.1", 1234))

    def field(self, i, **kwargs):
        self.rx.field.handle(packet(i, i/120, blue=True, **kwargs), i/120, ("192.168.20.8", 1234))

    def tracked(self, i, rid=0):
        data = tracked_packet(1000+i/120, [robot(rid, 2, 1, 0)], frame=i)
        self.rx.tracked.handle(data, i/120)

    def test_valid_target_required(self):
        self.tracked(0, rid=1)
        self.mobile(1, robot=2)
        self.field(2, confidence=.01)
        self.assertIsNone(self.rx.current(.1))
        self.log.record.assert_not_called()
        for i in range(3, 32):
            self.mobile(i)
        self.assertEqual(self.rx.current(.27), "mobile-vision")
        self.assertGreater(len(self.rx.history.snapshot()), 0)
        self.rx.select("blue", 1)
        self.assertFalse(self.rx.history.snapshot())
        self.mobile(32)
        self.assertIsNone(self.rx.current(.28))
        self.mobile(33, robot=1)
        self.assertEqual(self.rx.current(.28), "mobile-vision")

    def test_priority_timeout_and_history(self):
        for i in range(24):
            self.mobile(i)
        self.field(24)
        self.field(25)
        self.assertEqual(self.rx.current(.21), "mobile-vision")
        self.field(26)
        self.assertEqual(self.rx.current(.22), "ssl-vision")
        self.assertFalse(self.rx.history.snapshot())
        for i in range(27, 60):
            self.mobile(i)
            self.field(i)
        self.assertTrue(self.rx.history.snapshot())
        self.assertTrue(all(s.mono >= 26/120 for s in self.rx.history.snapshot()))
        for i in range(60, 63):
            self.tracked(i)
        self.assertEqual(self.rx.current(.53), "tracker")
        self.assertEqual(len(self.rx.history.snapshot()), 1)
        self.log.reset_mock()
        for i in range(63, 114):
            self.mobile(i)
            self.field(i)
        self.log.record.assert_not_called()
        self.assertIsNone(self.rx.current(1.04))
        self.mobile(126)
        self.assertEqual(self.rx.current(1.05), "mobile-vision")
        self.assertFalse(self.rx.history.snapshot())

    def test_custom_port_and_camera(self):
        rx = AutoVisionReceiver(dict(robot_id=0), dict(port=10400, camera_id=4))
        self.addCleanup(rx.close)
        self.assertIsNone(rx.field.local)
        rx.field.handle(packet(0, 0, blue=True), 0)
        self.assertIsNone(rx.current(0))
        rx.select_camera(0)
        rx.field.handle(packet(1, .01, blue=True), .01)
        self.assertEqual(rx.current(.01), "ssl-vision")
        rx.select_camera(1)
        self.assertIsNone(rx.current(.02))

    def test_fallback_without_multicast(self):
        with patch("host.lib.tracker.open_multicast_socket", side_effect=OSError("unreachable")), \
                patch.object(self.rx.mobile, "_open") as local:
            self.assertIs(self.rx.field._open(), local.return_value)
