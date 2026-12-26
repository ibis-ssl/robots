"""Exercise Windows process ownership using harmless Python children only."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import _tool_paths
from firmware_tools import openocd_process as owned


@unittest.skipUnless(os.name == "nt", "Windows Job Object tests")
class ProcessOwnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)
        self.log = (self.directory / "child.log").open("wb")
        self.children = []

    def tearDown(self):
        for child in self.children:
            child.close()
        self.log.close()
        self.tmp.cleanup()

    def launch(self):
        child = owned.ManagedOpenOCD(
            [getattr(sys, '_base_executable', sys.executable), "-c", "import time; print('child', flush=True); time.sleep(60)"],
            self.log, serial="test", ports=(12345,), registry_dir=self.directory)
        self.children.append(child)
        return child

    def test_close_waits_and_removes_record(self):
        child = self.launch()
        self.assertIsNone(child.poll())
        with self.assertRaises(subprocess.TimeoutExpired):
            child.wait(0.01)
        record = json.loads(next(self.directory.glob("*.json")).read_text())
        self.assertEqual(record["serial"], "test")
        self.assertEqual(record["ports"], [12345])
        child.close()
        self.assertIsNotNone(child.poll())
        self.assertFalse(list(self.directory.glob("*.json")))
        self.assertFalse(self.log.closed)
        child.close()

    def test_assignment_failure_never_executes_child(self):
        marker = self.directory / "ran"
        captured = []
        def fail_assign(job, process):
            handle = owned.w.HANDLE()
            owned._check(owned._duplicate(owned._current(), process, owned._current(),
                                          ctypes.byref(handle), 0, False, 2))
            captured.append(handle.value)
            raise OSError("Injected job verification failure")
        with mock.patch.object(owned, "_verify_job", side_effect=fail_assign):
            with self.assertRaises(OSError):
                owned.ManagedOpenOCD([getattr(sys, '_base_executable', sys.executable), "-c",
                    f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')"],
                    self.log, registry_dir=self.directory)
        self.assertTrue(captured)
        try:
            self.assertEqual(owned._wait(captured[0], 0), 0)
        finally:
            owned._close(captured[0])
        self.assertFalse(marker.exists())
        self.assertFalse(list(self.directory.glob("*.json")))

    def test_mismatched_creation_and_live_owner_are_preserved(self):
        child = self.launch()
        record_path = next(self.directory.glob("*.json"))
        record = json.loads(record_path.read_text())
        with owned._RegistryLock(self.directory):
            owned._recover(self.directory)
        self.assertIsNone(child.poll())
        self.assertTrue(record_path.exists())
        record["created"] += 1
        record["parent_pid"] = 0xFFFFFFFE
        record_path.write_text(json.dumps(record))
        with owned._RegistryLock(self.directory):
            owned._recover(self.directory)
        self.assertIsNone(child.poll())
        self.assertTrue(record_path.exists())

    def test_killing_owner_kills_child(self):
        self.check_owner_death(False)

    def test_killing_owner_immediately_after_create_kills_suspended_child(self):
        self.check_owner_death(True)

    def check_owner_death(self, before_verification):
        pidfile = self.directory / "pid"
        injected = ""
        if before_verification:
            injected = f"""
from firmware_tools import openocd_process as owned
def stop_before_verification(job, process):
    get_pid = owned._api('GetProcessId', owned.w.DWORD, owned.w.HANDLE)
    open({str(pidfile)!r}, 'w').write(str(get_pid(process)))
    time.sleep(60)
owned._verify_job = stop_before_verification
"""
        owner_code = f"""
import sys, time
sys.path.insert(0, {str(Path(owned.__file__).resolve().parents[1])!r})
from firmware_tools.openocd_process import ManagedOpenOCD
{injected}
log = open({str(self.directory / 'owner.log')!r}, 'wb')
p = ManagedOpenOCD([getattr(sys, '_base_executable', sys.executable), '-c', 'import time; time.sleep(60)'], log,
                   registry_dir={str(self.directory)!r})
open({str(pidfile)!r}, 'w').write(str(p.pid))
time.sleep(60)
"""
        owner = subprocess.Popen([getattr(sys, '_base_executable', sys.executable), "-c", owner_code],
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        handle = None
        try:
            deadline = time.monotonic() + 10
            while not pidfile.exists() and time.monotonic() < deadline:
                if owner.poll() is not None:
                    self.fail("Owner exited before launching child")
                time.sleep(0.02)
            self.assertTrue(pidfile.exists())
            handle = owned._check(owned._open(0x100000 | 0x1000, False, int(pidfile.read_text())))
            owner.kill()
            owner.wait(5)
            self.assertEqual(owned._wait(handle, 5000), 0, "Child survived owner termination")
            with owned._RegistryLock(self.directory):
                owned._recover(self.directory)
            self.assertFalse(list(self.directory.glob("*.json")))
        finally:
            if owner.poll() is None:
                owner.kill()
                owner.wait(5)
            if handle:
                owned._close(handle)

    def test_job_attribute_failure_does_not_create_unprotected_child(self):
        with mock.patch.object(owned, "_attributes_update", return_value=0):
            with mock.patch.object(owned, "_create") as create:
                with self.assertRaises(OSError):
                    self.launch()
                create.assert_not_called()

    def test_verified_orphan_is_reclaimed(self):
        child = subprocess.Popen([getattr(sys, '_base_executable', sys.executable), "-c", "import time; time.sleep(60)"],
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            record = {"version": 1, "workspace": owned._WORKSPACE,
                      "pid": child.pid, "created": owned._created(int(child._handle)),
                      "exe": owned._executable(int(child._handle)),
                      "parent_pid": 0xFFFFFFFE, "parent_created": 1}
            path = self.directory / "orphan.json"
            path.write_text(json.dumps(record))
            # A matching PID/time with a different executable is also never killed.
            wrong = dict(record, exe=record["exe"] + ".different")
            path.write_text(json.dumps(wrong))
            with owned._RegistryLock(self.directory):
                owned._recover(self.directory)
            self.assertIsNone(child.poll())
            self.assertTrue(path.exists())
            path.write_text(json.dumps(record))
            with owned._RegistryLock(self.directory):
                owned._recover(self.directory)
            self.assertIsNotNone(child.wait(5))
            self.assertFalse(path.exists())
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(5)

    def test_close_failure_keeps_ownership_for_retry(self):
        child = self.launch()
        with mock.patch.object(child, "wait", side_effect=subprocess.TimeoutExpired(child.args, 5)):
            with self.assertRaises(subprocess.TimeoutExpired):
                child.close()
        self.assertIsNotNone(child._process)
        self.assertIsNotNone(child._job)
        self.assertTrue(child._record_path.exists())
        child.close()


if __name__ == "__main__":
    unittest.main()
