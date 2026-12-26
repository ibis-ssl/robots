"""FW更新優先のST-Link排他と既存RTTプロセスの引継ぎ。GUIの接続処理は含めない。"""
from pathlib import Path
import contextlib
import json
import msvcrt
import re
import socket
import subprocess
import threading
import time


ROOT = Path(__file__).resolve().parents[2]
LOCK_PATH = ROOT / 'Script/log/probe_access.lock'
_debug_gate_lock = threading.Lock()


class ProbeLock:
    """Separate handles/bytes provide crash-released cross-process ownership on Windows."""
    def __init__(self, byte, path=LOCK_PATH):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.file = open(path, 'a+b', buffering=0)
        self.byte, self.held = byte, False

    def acquire(self):
        if self.held:
            return True
        self.file.seek(self.byte)
        try:
            msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        self.held = True
        return True

    def close(self):
        if self.held:
            self.file.seek(self.byte)
            msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
            self.held = False
        self.file.close()


def flash_pending(path=LOCK_PATH):
    # 同じPCツールの基板別ポーリングが互いをFW書込みと誤認しないようにする。
    with _debug_gate_lock:
        gate = ProbeLock(0, path)
        try:
            return not gate.acquire()
        finally:
            gate.close()


def debug_lease(path=LOCK_PATH):
    with _debug_gate_lock:
        gate, probe = ProbeLock(0, path), ProbeLock(1, path)
        try:
            if gate.acquire() and probe.acquire():
                return probe
            probe.close()
            return None
        finally:
            gate.close()


def project_openocd_command(command, serial=''):
    command = command.replace('\\', '/').lower()
    configs = re.findall(r'(?:^|\s)-f\s+(?:"([^"]+)"|(\S+))', command)
    # Keep recognition of pre-migration sessions so a running GUI can release ST-Link.
    allowed = {name for relative in ('Script/openocd_dual_v4.cfg','Tool/openocd/openocd_dual_v4.cfg')
               for name in (relative.lower(),(ROOT/relative).as_posix().lower())}
    return any((quoted or plain) in allowed for quoted, plain in configs) and (not serial or serial.lower() in command)


def stop_legacy_openocd(serial=''):
    """Retire only V4-configured OpenOCD instances, verifying process identity before exit."""
    from . import openocd_process as owned
    command = (
        "Get-CimInstance Win32_Process -Filter \"Name='openocd.exe'\" | "
        "ForEach-Object { [pscustomobject]@{pid=$_.ProcessId;cmd=$_.CommandLine;"
        "created=$_.CreationDate.ToFileTimeUtc().ToString()} } | ConvertTo-Json -Compress"
    )
    result = subprocess.run(['powershell', '-NoProfile', '-Command', command],
                            capture_output=True, check=True, timeout=5,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    records = json.loads(result.stdout.decode('utf-8-sig').strip() or '[]')
    if isinstance(records, dict):
        records = [records]
    for record in records:
        if not project_openocd_command(record.get('cmd') or '', serial):
            continue
        handle = owned._open(0x1000 | 0x100000 | 1, False, int(record['pid']))
        if not handle:
            continue
        try:
            if owned._created(handle) // 10 != int(record['created']) // 10:
                continue
            if Path(owned._executable(handle)).name.lower() != 'openocd.exe':
                continue
            port = re.search(r'DUAL_RTT_PORT\s+(\d+)', record['cmd'])
            try:
                with socket.create_connection(('127.0.0.1', int(port[1]) + 1 if port else 19022), timeout=.3) as sock:
                    sock.sendall(b'!')
            except OSError:
                pass
            time.sleep(.55)  # Cover the 500 ms service lease even if STOP delivery fails.
            if owned._wait(handle, 0) != 0:
                owned._check(owned._terminate(handle, 1))
            if owned._wait(handle, 5000) != 0:
                raise RuntimeError('V4 OpenOCD did not release ST-Link')
        finally:
            owned._close(handle)


@contextlib.contextmanager
def flash_access(serial='', path=LOCK_PATH, timeout=15):
    gate, probe = ProbeLock(0, path), ProbeLock(1, path)
    try:
        deadline = time.monotonic() + timeout
        while not gate.acquire():
            if time.monotonic() >= deadline:
                raise TimeoutError('Another firmware writer is using this workspace')
            time.sleep(.05)
        # While holding the gate, GUI owners see pending=true and release their probe lease.
        while not probe.acquire():
            if time.monotonic() >= deadline:
                raise TimeoutError('Debug session did not release ST-Link')
            time.sleep(.05)
        stop_legacy_openocd(serial)
        yield
    finally:
        probe.close()
        gate.close()
