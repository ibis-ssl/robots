"""分割可動範囲試験の接続・軸指定・明示再開をホスト検証する。"""
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, call
import _tool_paths
from dual_v4 import Client

class RangeClientTests(unittest.TestCase):
    def client(self):
        c=object.__new__(Client)
        c.info=dict(segmented_range=1,no_motor_test=0)
        c.request=Mock();c.enter=Mock();c.heartbeat=Mock();c.service=True
        return c

    def test_new_trial_disables_can_then_selects_axis(self):
        c=self.client();c.begin_range(1)
        self.assertEqual(c.request.call_args_list,[call(14,argument=0),call(5,1),call(21,1)])
        c.enter.assert_called_once()

    def test_first_search_can_be_restricted_to_remaining_budget(self):
        c=self.client();c.info['range_budget']=1
        c.begin_range(0,10000)
        self.assertEqual(c.request.call_args_list[-1],call(21,0,10000))

    def test_lut_requires_same_service_connection(self):
        c=self.client();c.info['segmented_lut']=1;c.begin_lut(1)
        c.request.assert_called_once_with(24,1);c.enter.assert_not_called()
        c.service=False
        with self.assertRaises(RuntimeError):c.begin_lut(1)

    def test_resume_never_reenters_or_reselects(self):
        c=self.client();c.resume_range(0)
        c.heartbeat.assert_called_once();c.request.assert_called_once_with(22,0)
        c.enter.assert_not_called()

    def test_reconnect_cannot_resume_previous_measurement(self):
        c=self.client();c.service=False
        with self.assertRaises(RuntimeError):c.resume_range(1)
        c.request.assert_not_called()

    def test_pause_preserves_service(self):
        c=self.client();c.pause_range(1)
        c.request.assert_called_once_with(23,1);self.assertTrue(c.service)

    def test_old_or_inhibited_firmware_rejected(self):
        for info in ({},dict(segmented_range=1,no_motor_test=1)):
            c=self.client();c.info=info
            with self.assertRaises(RuntimeError):c.begin_range(0)
            c.request.assert_not_called()

if __name__=='__main__':unittest.main()
