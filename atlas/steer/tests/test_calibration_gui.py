"""Offline GUI checks: dedicated stop transport and construction without hardware."""
import queue
import socket
import threading
import time
import tkinter as tk
import unittest
import tempfile
import sys
from pathlib import Path
from unittest.mock import patch
import _tool_paths
from encoder_calibration_gui import CalibrationApp, STATUS


class Value:
    def set(self, value): self.value = value


class StopTests(unittest.TestCase):
    def setUp(self):
        # Fail immediately if a test accidentally attempts a hardware connection.
        for name in ('encoder_calibration_gui.Client', 'socket.create_connection'):
            blocker = patch(name, side_effect=AssertionError('hardware connection forbidden'))
            blocker.start()
            self.addCleanup(blocker.stop)

    def test_stop_bypasses_busy_normal_request_and_discards_jobs(self):
        app = CalibrationApp.__new__(CalibrationApp)
        app.aborted = threading.Event(); app.jobs = queue.Queue(); app.status = Value()
        app.jobs.put(('range', None)); app.jobs.put(('save', None))
        tx, rx = socket.socketpair()
        app.stop_socket = tx
        # A blocked normal transport must not be accessed by priority stop.
        class Busy:
            def close(self): raise AssertionError('normal transport accessed')
        app.client = Busy()
        try:
            # Logging may block on disk; the stop byte must already be delivered.
            rx.settimeout(0.1)
            with patch.object(app, 'log_record', side_effect=lambda *args: self.assertEqual(rx.recv(1), b'!')):
                start = time.monotonic(); app.emergency_stop()
            self.assertLess(time.monotonic()-start, 0.1)
            self.assertTrue(app.aborted.is_set()); self.assertTrue(app.jobs.empty())
        finally: tx.close(); rx.close()

    def test_window_constructs_and_closes_without_connection(self):
        root = tk.Tk(); root.withdraw()
        app = CalibrationApp(root)
        root.update()
        self.assertIsNone(app.client)
        self.assertIsNotNone(root.bind_all('<Escape>'))
        app.close()
        app.worker_thread.join(timeout=3)
        self.assertFalse(app.worker_thread.is_alive())
        root.mainloop()

    def test_status_wire_layout(self):
        self.assertEqual(STATUS.size, 44)

    def test_abort_preserves_original_settings_and_samples(self):
        app = CalibrationApp.__new__(CalibrationApp)
        app.log_lock = threading.Lock(); app.events = queue.Queue()
        with tempfile.TemporaryDirectory() as directory:
            with patch('encoder_calibration_gui.LOG_DIR', Path(directory)):
                app.start_log({'can_offset': 16}, 'test')
                app.log_record('samples', [1, 2, 3])
                app.log_record('events', {'event': 'error', 'reason': 'timeout'})
                self.assertTrue((app.session_dir / 'original_settings.json').exists())
                self.assertIn('timeout', (app.session_dir / 'events.jsonl').read_text())
                self.assertIn('[1, 2, 3]', (app.session_dir / 'samples.jsonl').read_text())

    def offline_app(self):
        app = CalibrationApp.__new__(CalibrationApp)
        app.client = app.stop_socket = app.openocd = app.logfile = None
        app.stop = threading.Event(); app.aborted = threading.Event()
        app.events = queue.Queue()
        return app

    def test_release_closes_transport_then_bridge_and_log(self):
        from unittest.mock import Mock
        app = self.offline_app()
        order = []
        app.client = Mock(); app.client.close.side_effect = lambda: order.append('client')
        app.stop_socket = Mock(); app.stop_socket.close.side_effect = lambda: order.append('stop')
        bridge = Mock(); bridge.poll.return_value = None
        bridge.close.side_effect = lambda: order.append('terminate')
        app.openocd = bridge
        log = Mock(); log.close.side_effect = lambda: order.append('log'); app.logfile = log
        with patch('encoder_calibration_gui.time.sleep', side_effect=lambda delay: order.append(delay)):
            app.release_connection()
        self.assertEqual(order, ['client', 'stop', 0.65, 'terminate', 'log'])
        bridge.close.assert_called_once()
        self.assertIsNone(app.openocd); self.assertIsNone(app.client)

    def test_connect_launches_and_retries_until_ready(self):
        from unittest.mock import Mock
        app = self.offline_app()
        bridge = Mock(); bridge.poll.return_value = None
        normal, priority = Mock(), Mock()
        with tempfile.TemporaryDirectory() as directory, \
                patch('encoder_calibration_gui.LOG_DIR', Path(directory)), \
                patch('encoder_calibration_gui.ManagedOpenOCD', return_value=bridge) as launch, \
                patch('encoder_calibration_gui.Client', side_effect=[ConnectionRefusedError(), normal]) as client, \
                patch('encoder_calibration_gui.socket.create_connection', return_value=priority), \
                patch('encoder_calibration_gui.Receiver') as receiver:
            app.open_connection(('localhost', 19021, 'openocd', 'SERIAL', threading.Event()))
            self.assertEqual(client.call_count, 2)
            self.assertIn('adapter serial SERIAL', launch.call_args.args[0])
            commands = launch.call_args.args[0][-1]
            self.assertIn('init; reset run; sleep 500; rtt setup', commands)
            self.assertLess(commands.index('reset run'), commands.index('rtt server start'))
            self.assertIs(app.client, normal); self.assertIs(app.stop_socket, priority)
            self.assertIs(app.stream, receiver.return_value)
            with patch('encoder_calibration_gui.time.sleep'):
                app.release_connection()
        bridge.close.assert_called_once()

    def test_reconnect_reinitializes_even_when_connected_and_rejects_stale_state(self):
        from unittest.mock import Mock
        from maintenance_protocol import SETTINGS
        app = self.offline_app()
        app.client = Mock()
        app.jobs = queue.Queue(); app.jobs.put(('connect', 'config'))
        app.log_record = Mock(); app.release_connection = Mock()
        app.open_connection = Mock()
        identity = bytearray(18)
        identity[14:16] = SETTINGS.size.to_bytes(2, 'little')
        # A stale LUT-complete state must never enable another operation.
        state = STATUS.pack(8, 0, 0, 0, 0, 0, 0, 0, 0., 0, 0, 0, 0, 0)
        app.client.request.side_effect = [bytes(identity), b'', state]
        messages = []
        def event(item):
            messages.append(item)
            if '再接続してください' in str(item): app.stop.set()
        app.events.put = event
        app.run_worker()
        app.open_connection.assert_called_once_with('config')
        self.assertTrue(any('リセット後の校正状態が待機ではありません' in str(m) for m in messages))
        self.assertIsNone(app.session_dir)
        self.assertIn(('curve', []), messages)
        self.assertIn(('lut_curve', []), messages)

    def test_failed_start_is_cleaned_up_by_worker(self):
        from unittest.mock import Mock
        app = self.offline_app()
        app.jobs = queue.Queue(); app.jobs.put(('connect', ('localhost', 19021, 'openocd', '', threading.Event())))
        app.log_record = Mock()
        bridge = Mock(); bridge.poll.return_value = 1
        with tempfile.TemporaryDirectory() as directory, \
                patch('encoder_calibration_gui.LOG_DIR', Path(directory)), \
                patch('encoder_calibration_gui.ManagedOpenOCD', return_value=bridge):
            # End after the worker publishes its connection failure.
            app.events.put = lambda event: app.stop.set() if '再接続' in event[1] else None
            app.worker()
        self.assertIsNone(app.openocd); self.assertIsNone(app.logfile)

    def test_cleanup_failure_keeps_process_and_log_for_retry(self):
        from unittest.mock import Mock
        app=self.offline_app()
        bridge=Mock();bridge.poll.return_value=None;bridge.close.side_effect=OSError('access denied')
        app.openocd=bridge;log=Mock();app.logfile=log
        with patch('encoder_calibration_gui.time.sleep'):
            with self.assertRaises(OSError):app.release_connection()
        self.assertIs(app.openocd,bridge);self.assertIs(app.logfile,log)
        log.close.assert_not_called()

    def test_cancelled_connect_does_not_launch(self):
        from unittest.mock import Mock
        app = self.offline_app(); cancelled = threading.Event(); cancelled.set()
        with patch('encoder_calibration_gui.ManagedOpenOCD') as launch:
            with self.assertRaises(InterruptedError):
                app.open_connection(('localhost', 19021, 'openocd', '', cancelled))
            launch.assert_not_called()


if __name__ == '__main__': unittest.main()

