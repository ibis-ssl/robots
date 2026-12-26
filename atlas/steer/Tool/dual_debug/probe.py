"""GUI/CLI用のST-Link接続。OpenOCDの所有と起動、FW更新前の解放を担当する。"""
import re
import threading
import time
from firmware_tools.openocd_process import ManagedOpenOCD
from firmware_tools.probe_access import ROOT, debug_lease, stop_legacy_openocd

_lease_lock = threading.RLock()
_active_serials = set()
_workspace_lease = None


class _ProbeLease:
    """同一プロセスの異なるST-Linkだけで既存のFW更新排他を共有する。"""
    def __init__(self, serial):
        self.serial = serial
        self.closed = False

    def close(self):
        global _workspace_lease
        with _lease_lock:
            if self.closed:
                return
            self.closed = True
            _active_serials.remove(self.serial)
            if not _active_serials:
                _workspace_lease.close()
                _workspace_lease = None


def _acquire_probe(serial):
    global _workspace_lease
    serial = serial.upper()
    with _lease_lock:
        if serial in _active_serials or (not serial and _active_serials) or '' in _active_serials:
            return None
        if _workspace_lease is None:
            _workspace_lease = debug_lease()
            if _workspace_lease is None:
                return None
        _active_serials.add(serial)
        return _ProbeLease(serial)


class DebugProbe:
    def __init__(self, executable='openocd', serial='', port=19021):
        self.executable, self.serial, self.port = executable, serial, port
        self.lease = self.process = self.log = None

    def start(self):
        if self.lease:
            return True
        self.lease = _acquire_probe(self.serial)
        if not self.lease:
            return False
        try:
            stop_legacy_openocd(self.serial)
            log = ROOT / 'Tool/log' / f'dual_v4_openocd_{self.port}.log'
            log.parent.mkdir(parents=True, exist_ok=True)
            self.log = log.open('ab')
            args = [self.executable, '-c', f'set DUAL_RTT_PORT {self.port}',
                    '-c', 'gdb_port disabled; tcl_port disabled; telnet_port disabled']
            if self.serial:
                if not re.fullmatch(r'[A-Za-z0-9]+', self.serial):
                    raise ValueError('ST-Link serial must be alphanumeric')
                args += ['-c', f'set DUAL_STLINK_SERIAL {self.serial}']
            args += ['-f', str(ROOT / 'Tool/openocd/openocd_dual_v4.cfg')]
            self.process = ManagedOpenOCD(args, self.log, serial=self.serial,
                                          ports=(self.port, self.port+1, self.port+2))
            return True
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.process:
            self.process.close()
            self.process = None
            # OpenOCD may have exited before forwarding DOWN1 STOP. Keep the probe
            # until the longest motion lease (calibration: 500 ms) has expired.
            time.sleep(.55)
        if self.log:
            self.log.close()
            self.log = None
        if self.lease:
            self.lease.close()
            self.lease = None
