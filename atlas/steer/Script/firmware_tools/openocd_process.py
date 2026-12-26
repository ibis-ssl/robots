"""Own OpenOCD's Windows process/job lifetime and recover verified orphan records.

The caller owns the log file. The process is atomically assigned to its job at creation.
Only records written by this workspace are candidates for orphan recovery.
"""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading

_WORKSPACE = os.path.normcase(str(Path(__file__).resolve().parents[2]))
_DEFAULT_REGISTRY = Path(__file__).resolve().parents[1] / "log" / "openocd_processes"
_LOCK = threading.RLock()

if os.name == "nt":
    import msvcrt

    class _Startup(c.Structure):
        _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR),
                    ("title", w.LPWSTR), ("x", w.DWORD), ("y", w.DWORD),
                    ("xs", w.DWORD), ("ys", w.DWORD), ("xc", w.DWORD),
                    ("yc", w.DWORD), ("fill", w.DWORD), ("flags", w.DWORD),
                    ("show", w.WORD), ("reserved_size", w.WORD),
                    ("reserved_ptr", c.c_void_p), ("stdin", w.HANDLE),
                    ("stdout", w.HANDLE), ("stderr", w.HANDLE)]

    class _Process(c.Structure):
        _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE),
                    ("pid", w.DWORD), ("tid", w.DWORD)]

    class _StartupEx(c.Structure):
        _fields_ = [("startup", _Startup), ("attributes", c.c_void_p)]

    class _BasicLimit(c.Structure):
        _fields_ = [("per_process", c.c_int64), ("per_job", c.c_int64),
                    ("flags", w.DWORD), ("min_working", c.c_size_t),
                    ("max_working", c.c_size_t), ("active", w.DWORD),
                    ("affinity", c.c_size_t), ("priority", w.DWORD),
                    ("scheduling", w.DWORD)]

    class _ExtendedLimit(c.Structure):
        _fields_ = [("basic", _BasicLimit), ("io", c.c_uint64 * 6),
                    ("process_memory", c.c_size_t), ("job_memory", c.c_size_t),
                    ("peak_process", c.c_size_t), ("peak_job", c.c_size_t)]

    _k = c.WinDLL("kernel32", use_last_error=True)
    def _api(name, restype, *args):
        fn = getattr(_k, name)
        fn.restype, fn.argtypes = restype, args
        return fn

    _close = _api("CloseHandle", w.BOOL, w.HANDLE)
    _job_create = _api("CreateJobObjectW", w.HANDLE, c.c_void_p, w.LPCWSTR)
    _job_set = _api("SetInformationJobObject", w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD)
    _in_job = _api("IsProcessInJob", w.BOOL, w.HANDLE, w.HANDLE, c.POINTER(w.BOOL))
    _attributes_init = _api("InitializeProcThreadAttributeList", w.BOOL,
                            c.c_void_p, w.DWORD, w.DWORD, c.POINTER(c.c_size_t))
    _attributes_update = _api("UpdateProcThreadAttribute", w.BOOL, c.c_void_p,
                              w.DWORD, c.c_size_t, c.c_void_p, c.c_size_t,
                              c.c_void_p, c.POINTER(c.c_size_t))
    _attributes_delete = _api("DeleteProcThreadAttributeList", None, c.c_void_p)
    _create = _api("CreateProcessW", w.BOOL, w.LPCWSTR, w.LPWSTR, c.c_void_p,
                   c.c_void_p, w.BOOL, w.DWORD, c.c_void_p, w.LPCWSTR,
                   c.POINTER(_Startup), c.POINTER(_Process))
    _resume = _api("ResumeThread", w.DWORD, w.HANDLE)
    _wait = _api("WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
    _exit_code = _api("GetExitCodeProcess", w.BOOL, w.HANDLE, c.POINTER(w.DWORD))
    _terminate = _api("TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
    _terminate_job = _api("TerminateJobObject", w.BOOL, w.HANDLE, w.UINT)
    _open = _api("OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    _times = _api("GetProcessTimes", w.BOOL, w.HANDLE, c.POINTER(w.FILETIME),
                  c.POINTER(w.FILETIME), c.POINTER(w.FILETIME), c.POINTER(w.FILETIME))
    _image = _api("QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD,
                  w.LPWSTR, c.POINTER(w.DWORD))
    _current = _api("GetCurrentProcess", w.HANDLE)
    _duplicate = _api("DuplicateHandle", w.BOOL, w.HANDLE, w.HANDLE, w.HANDLE,
                      c.POINTER(w.HANDLE), w.DWORD, w.BOOL, w.DWORD)
    _mutex = _api("CreateMutexW", w.HANDLE, c.c_void_p, w.BOOL, w.LPCWSTR)
    _release_mutex = _api("ReleaseMutex", w.BOOL, w.HANDLE)


def _check(result):
    if not result:
        raise c.WinError(c.get_last_error())
    return result


def _created(handle):
    values = [w.FILETIME() for _ in range(4)]
    _check(_times(handle, *(c.byref(v) for v in values)))
    return (values[0].dwHighDateTime << 32) | values[0].dwLowDateTime


def _executable(handle):
    buf, size = c.create_unicode_buffer(32768), w.DWORD(32768)
    _check(_image(handle, 0, buf, c.byref(size)))
    return os.path.normcase(os.path.abspath(buf.value))


def _verify_job(job, process):
    associated = w.BOOL()
    _check(_in_job(process, job, c.byref(associated)))
    if not associated.value:
        raise RuntimeError("OpenOCD process was not assigned to its lifetime job")


class _RegistryLock:
    def __init__(self, directory):
        self.name = "Local\\SWCLDOpenOCD_" + hashlib.sha256(
            os.path.normcase(str(directory)).encode()).hexdigest()

    def __enter__(self):
        _LOCK.acquire()
        self.handle = None
        try:
            self.handle = _check(_mutex(None, False, self.name))
            status = _wait(self.handle, 10000)
            if status not in (0, 0x80):
                raise RuntimeError("OpenOCD process registry is busy")
        except BaseException:
            if self.handle:
                _close(self.handle)
            _LOCK.release()
            raise

    def __exit__(self, *exc):
        _release_mutex(self.handle)
        _close(self.handle)
        _LOCK.release()


def _recover(directory):
    """Called under registry lock; uncertainty always preserves the process."""
    for path in directory.glob("*.json"):
        child = parent = None
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("workspace") != _WORKSPACE or record.get("version") != 1:
                continue
            child = _open(0x1000 | 0x100000 | 1, False, int(record["pid"]))
            if not child:
                if c.get_last_error() == 87:  # PID no longer exists.
                    path.unlink(missing_ok=True)
                continue
            if _created(child) != record["created"]:
                continue
            if _wait(child, 0) == 0:
                path.unlink(missing_ok=True)
                continue
            if _executable(child) != record["exe"]:
                continue
            parent = _open(0x1000 | 0x100000, False, int(record["parent_pid"]))
            if parent:
                if _created(parent) == record["parent_created"] and _wait(parent, 0) != 0:
                    continue
            elif c.get_last_error() != 87:
                continue
            if _wait(child, 0) != 0:
                _check(_terminate(child, 1))
                if _wait(child, 5000) != 0:
                    raise RuntimeError("Orphan OpenOCD did not exit")
            path.unlink(missing_ok=True)
        except (OSError, ValueError, KeyError, TypeError):
            # Malformed records, access denied, and unknown identities are never killed.
            continue
        finally:
            if parent:
                _close(parent)
            if child:
                _close(child)


class ManagedOpenOCD:
    """Popen-like owner whose non-inherited job handle dies with the GUI."""
    def __init__(self, args, logfile, *, serial="", ports=(), registry_dir=None):
        if os.name != "nt":
            raise OSError("ManagedOpenOCD requires Windows")
        self.args = [os.fspath(arg) for arg in args]
        self._logfile = logfile
        self._process = self._job = None
        self._record_path = None
        self.returncode = None
        self._guard = threading.RLock()
        directory = Path(registry_dir or _DEFAULT_REGISTRY).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        exe = shutil.which(self.args[0])
        if exe is None:
            raise FileNotFoundError(self.args[0])
        with _RegistryLock(directory):
            _recover(directory)
            self._launch(os.path.abspath(exe), logfile, directory, serial, ports)

    def _launch(self, exe, logfile, directory, serial, ports):
        pi = _Process()
        inherited = []
        attributes = None
        try:
            self._job = _check(_job_create(None, None))
            limits = _ExtendedLimit()
            limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            _check(_job_set(self._job, 9, c.byref(limits), c.sizeof(limits)))
            logfile.flush()
            with open(os.devnull, "rb") as null:
                for file in (null, logfile):
                    handle = w.HANDLE()
                    _check(_duplicate(_current(), msvcrt.get_osfhandle(file.fileno()),
                                      _current(), c.byref(handle), 0, True, 2))
                    inherited.append(handle.value)
                extended = _StartupEx()
                si = extended.startup
                si.cb, si.flags, si.show = c.sizeof(extended), 0x101, 0
                si.stdin, si.stdout, si.stderr = inherited[0], inherited[1], inherited[1]
                size = c.c_size_t()
                _attributes_init(None, 2, 0, c.byref(size))
                if not size.value:
                    raise c.WinError(c.get_last_error())
                storage = c.create_string_buffer(size.value)
                _check(_attributes_init(storage, 2, 0, c.byref(size)))
                attributes = storage
                extended.attributes = c.cast(storage, c.c_void_p)
                jobs = (w.HANDLE * 1)(self._job)
                handles = (w.HANDLE * len(inherited))(*inherited)
                # JOB_LIST removes the owner-death window between creation and assignment.
                # HANDLE_LIST prevents inheriting unrelated GUI handles (including other jobs).
                _check(_attributes_update(storage, 0, 0x2000D, jobs, c.sizeof(jobs), None, None))
                _check(_attributes_update(storage, 0, 0x20002, handles, c.sizeof(handles), None, None))
                command = c.create_unicode_buffer(subprocess.list2cmdline(self.args))
                _check(_create(exe, command, None, None, True, 0x08080004,
                               None, None, c.cast(c.byref(extended), c.POINTER(_Startup)), c.byref(pi)))
            self._process, self.pid = pi.process, pi.pid
            _verify_job(self._job, self._process)
            record = {"version": 1, "workspace": _WORKSPACE, "pid": self.pid,
                      "created": _created(self._process), "parent_pid": os.getpid(),
                      "parent_created": _created(_current()), "exe": _executable(self._process),
                      "serial": serial, "ports": list(ports)}
            self._record_path = directory / f"{self.pid}-{record['created']}.json"
            temporary = self._record_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(record), encoding="utf-8")
            os.replace(temporary, self._record_path)
            if _resume(pi.thread) == 0xFFFFFFFF:
                raise c.WinError(c.get_last_error())
        except BaseException:
            if self._process:
                # The child is still suspended; confirm its termination before releasing handles.
                _check(_terminate(self._process, 1))
                self.wait(timeout=5)
            self.close()
            raise
        finally:
            if attributes is not None:
                _attributes_delete(attributes)
            if pi.thread:
                _close(pi.thread)
            for handle in inherited:
                _close(handle)

    def poll(self):
        with self._guard:
            if self._process and _wait(self._process, 0) == 0:
                code = w.DWORD()
                _check(_exit_code(self._process, c.byref(code)))
                self.returncode = code.value
            return self.returncode

    def terminate(self):
        with self._guard:
            if self.poll() is None and self._process:
                _check(_terminate_job(self._job, 1))

    kill = terminate

    def wait(self, timeout=2):
        with self._guard:
            if self._process:
                status = _wait(self._process, 0xFFFFFFFF if timeout is None else
                               min(0xFFFFFFFE, max(0, int(timeout * 1000))))
                if status == 258:
                    raise subprocess.TimeoutExpired(self.args, timeout)
                if status != 0:
                    raise c.WinError(c.get_last_error())
            return self.poll()

    def close(self):
        with self._guard:
            if self._process:
                self.terminate()
                self.wait(timeout=5)
            if self._record_path:
                self._record_path.unlink(missing_ok=True)
                self._record_path = None
            if self._job:
                _check(_close(self._job))
                self._job = None
            if self._process:
                _check(_close(self._process))
                self._process = None
