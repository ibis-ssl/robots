"""CLIの工程順序、異常時の駆動中断、停止とログ生成を実機なしで検証する。"""
import json
from pathlib import Path
import queue
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import _tool_paths
import can_motion_check as cli


class MotionTest(unittest.TestCase):
    def worker(self):
        w = Mock()
        w.lock = threading.Lock()
        w.view = dict(link='接続済み', values={11: ((0, 0, 0, 128, 0, 0), 0)}, mode='idle', note='')
        w.requests = queue.Queue()
        w.emergency = threading.Event(); w.quit = threading.Event()
        w.reset_requested = threading.Event()
        w.control = SimpleNamespace(sine_started=-10.)
        w.is_alive.side_effect = lambda: not w.quit.is_set()
        return w

    def test_sequence_order_and_stop(self):
        w = self.worker(); records = []
        with patch.object(cli, 'wait_for', return_value=w.view), patch.object(cli.time, 'sleep'):
            result = cli.run_sequence(w, lambda event, **data: records.append((event,data)))
        self.assertTrue(result['success'])
        self.assertEqual(list(w.requests.queue), [('limit', .9), ('home', None), ('sine', None)])
        self.assertTrue(w.emergency.is_set()); self.assertTrue(w.quit.is_set())
        self.assertEqual([data['name'] for event,data in records if event=='stage'], ['homing','sine','stop'])

    def test_homing_fault_stops_without_starting_sine(self):
        w = self.worker(); records = []
        with patch.object(cli, 'wait_for', side_effect=[w.view, w.view, RuntimeError('encoder mismatch')]), patch.object(cli.time, 'sleep'):
            result = cli.run_sequence(w, lambda event, **data: records.append((event,data)))
        self.assertFalse(result['success']); self.assertEqual(result['stage'], 'homing')
        self.assertNotIn(('sine', None), list(w.requests.queue))
        self.assertTrue(w.emergency.is_set()); self.assertTrue(w.quit.is_set())
        self.assertTrue(any(event=='failure' for event,data in records))

    def test_wait_rejects_fault_even_if_predicate_matches(self):
        w = self.worker()
        w.view['values'][11] = ((6, 3, 0, 0, 3, 4), cli.time.monotonic())
        with self.assertRaisesRegex(RuntimeError, 'detail=4'):
            cli.wait_for(w, lambda v,s: True, .1)

    def test_log_records_and_flushes_on_close(self):
        with tempfile.TemporaryDirectory() as directory:
            log = cli.Log(Path(directory)/'run')
            log('rx', offset=11, data=[6,3,0,0,3,4]); log.close()
            row=json.loads((log.path/'traffic.jsonl').read_text(encoding='utf-8'))
            self.assertEqual(row['data'][4],3)
            self.assertGreaterEqual(row['t'],0)


if __name__ == '__main__': unittest.main()
