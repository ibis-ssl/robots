"""個体設定GUIのOpenOCD所有と終了を実機接続なしで検証する。"""
import queue
import sys
import tempfile
import threading
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import _tool_paths
from maintenance_gui import App


class MaintenanceGuiTests(unittest.TestCase):
    def test_window_closes_after_worker(self):
        with patch('maintenance_gui.ManagedOpenOCD',side_effect=AssertionError('no launch')), \
                patch('maintenance_gui.Client',side_effect=AssertionError('no hardware')):
            root=tk.Tk();root.withdraw();app=App(root)
            app.close();app.worker_thread.join(timeout=3)
            self.assertFalse(app.worker_thread.is_alive())
            root.mainloop()

    def test_release_retains_process_on_failure(self):
        app=App.__new__(App);app.client=None
        bridge=Mock();bridge.poll.return_value=None;bridge.close.side_effect=OSError('busy')
        app.openocd=bridge;app.logfile=Mock()
        with patch('maintenance_gui.time.sleep'):
            with self.assertRaises(OSError):app.release_connection()
        self.assertIs(app.openocd,bridge);app.logfile.close.assert_not_called()
        bridge.close.side_effect=None
        with patch('maintenance_gui.time.sleep'):app.release_connection()
        self.assertIsNone(app.openocd);self.assertIsNone(app.logfile)

    def test_cancelled_connection_does_not_start_openocd(self):
        app=App.__new__(App);app.client=app.openocd=app.logfile=None
        app.stop=threading.Event();cancelled=threading.Event();cancelled.set()
        with patch('maintenance_gui.ManagedOpenOCD') as launch:
            with self.assertRaises(InterruptedError):app.open_connection(('localhost',19021,'openocd','',cancelled))
            launch.assert_not_called()

if __name__=='__main__':unittest.main()
