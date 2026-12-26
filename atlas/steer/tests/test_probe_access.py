"""Check writer priority, cross-process leases and recovery after writer failure without hardware."""
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from unittest.mock import Mock

import _tool_paths
from firmware_tools import probe_access as p
from dual_debug.probe import DebugProbe


class ProbeAccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'probe.lock'

    def tearDown(self):
        self.tmp.cleanup()

    def test_pending_writer_prevents_debug_reacquisition(self):
        lease = p.debug_lease(self.path)
        self.assertIsNotNone(lease)
        entered, finish = threading.Event(), threading.Event()
        failures = []
        def write():
            try:
                with p.flash_access(path=self.path, timeout=3):
                    entered.set()
                    finish.wait(2)
            except BaseException as error:
                failures.append(error)
        with patch.object(p, 'stop_legacy_openocd'):
            worker = threading.Thread(target=write)
            worker.start()
            try:
                deadline = time.monotonic()+2
                while not p.flash_pending(self.path) and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue(p.flash_pending(self.path))
                self.assertFalse(entered.is_set())
                self.assertIsNone(p.debug_lease(self.path))
                lease.close(); lease = None
                self.assertTrue(entered.wait(2))
                self.assertIsNone(p.debug_lease(self.path))
            finally:
                if lease: lease.close()
                finish.set(); worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertFalse(failures)
        lease = p.debug_lease(self.path)
        self.assertIsNotNone(lease)
        lease.close()

    def test_concurrent_debug_checks_do_not_report_a_writer(self):
        original_acquire = p.ProbeLock.acquire
        first_acquired, second_started, release = (threading.Event() for _ in range(3))
        results = []

        def acquire(lock):
            acquired = original_acquire(lock)
            if threading.current_thread() is first and acquired:
                first_acquired.set()
                release.wait(2)
            return acquired

        def second_check():
            second_started.set()
            results.append(p.flash_pending(self.path))

        first = threading.Thread(target=lambda: results.append(p.flash_pending(self.path)))
        second = threading.Thread(target=second_check)
        with patch.object(p.ProbeLock, 'acquire', acquire):
            first.start()
            try:
                self.assertTrue(first_acquired.wait(1))
                second.start()
                self.assertTrue(second_started.wait(1))
                second.join(.05)
            finally:
                release.set()
                first.join(2)
                if second.ident is not None:
                    second.join(2)
        self.assertEqual(results, [False, False])

    def test_writer_failure_releases_both_locks(self):
        with patch.object(p, 'stop_legacy_openocd', side_effect=RuntimeError('failed')):
            with self.assertRaises(RuntimeError):
                with p.flash_access(path=self.path):
                    self.fail('must not start the programmer')
        self.assertFalse(p.flash_pending(self.path))
        lease = p.debug_lease(self.path)
        self.assertIsNotNone(lease)
        lease.close()

    def test_legacy_takeover_is_scoped_to_project_config_and_serial(self):
        command = 'openocd -c "set DUAL_STLINK_SERIAL ABC123" -f '
        self.assertTrue(p.project_openocd_command(command+'Tool/openocd/openocd_dual_v4.cfg', 'ABC123'))
        self.assertTrue(p.project_openocd_command(command+'"'+str(p.ROOT/'Tool/openocd/openocd_dual_v4.cfg')+'"'))
        self.assertFalse(p.project_openocd_command(command+'C:/other/Tool/openocd/openocd_dual_v4.cfg'))
        self.assertFalse(p.project_openocd_command(command+'Tool/openocd/openocd_dual_v4.cfg', 'DEF456'))
        self.assertFalse(p.project_openocd_command('openocd -f interface/stlink.cfg'))
        self.assertTrue(p.project_openocd_command(command+'Script/openocd_dual_v4.cfg','ABC123'))
        self.assertEqual(p.LOCK_PATH,p.ROOT/'Script/log/probe_access.lock')

    def test_dead_process_releases_lease(self):
        code = (
            'import sys,time;sys.path.insert(0,sys.argv[1]);'
            'from firmware_tools.probe_access import debug_lease;'
            'lease=debug_lease(sys.argv[2]);print(bool(lease),flush=True);time.sleep(60)'
        )
        # Windows venv python.exe is a redirector; kill the actual process owning the lock.
        child = subprocess.Popen([getattr(sys, '_base_executable', sys.executable), '-c', code, str(p.ROOT/'Script'), str(self.path)],
                                  stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), 'True')
            self.assertIsNone(p.debug_lease(self.path))
        finally:
            child.kill(); child.wait(3); child.stdout.close()
        lease = p.debug_lease(self.path)
        self.assertIsNotNone(lease)
        lease.close()

    def test_probe_releases_only_after_process_exit_and_motion_lease(self):
        probe = DebugProbe()
        events = []
        probe.process = Mock()
        probe.lease = Mock()
        probe.process.close.side_effect = lambda: events.append('exit')
        probe.lease.close.side_effect = lambda: events.append('release')
        with patch.object(p.time, 'sleep', side_effect=lambda seconds: events.append(seconds)):
            probe.close()
        self.assertEqual(events, ['exit', .55, 'release'])
        self.assertIsNone(probe.process)
        self.assertIsNone(probe.lease)


if __name__ == '__main__':
    unittest.main()
