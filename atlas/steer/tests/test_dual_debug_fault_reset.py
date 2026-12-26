"""Fault-only diagnostic sessions and MCU reset without replaying motion."""
import time
import unittest
import _tool_paths
from dual_debug import rpc
from dual_debug.live import LiveBackend
from dual_debug.model import CommandError
from test_dual_debug_live import FakeWire


class FaultWire(rpc.RpcWire):
    def __init__(self):
        super().__init__();self.fake=FakeWire();self.fault=1;self.resets=0
    def _exchange(self,op,axis,value):
        self.fake.calls.append(('exchange',op,value))
        if op==rpc.INFO:return 0x01000007
        if op==rpc.OPEN and self.fault:raise rpc.RemoteError(2)
        if op==rpc.BOARD and value in (1,18,19):return {1:self.fault,18:1 if self.fault else 255,19:3 if self.fault else 2}[value]
        if op==rpc.RESET:
            self.resets+=1;self.fault=0;self.fake.emergency_stop();return 0
        return self.fake.call(op,axis,value)
    def connect(self):self.session()
    def close(self):self.opened=False
    def flash_pending(self):return False
    def emergency_stop(self):self.fake.emergency_stop()


class FaultResetTests(unittest.TestCase):
    def test_fault_session_is_read_only_and_reset_reconnects_without_drive(self):
        wire=FaultWire();backend=LiveBackend(wire_factory=lambda:wire)
        try:
            backend.execute('connect')
            self.assertFalse(wire.opened)
            state=backend.snapshot()
            self.assertEqual((state['error'],state['fault_axis'],state['board_mode']),(1,1,3))
            with self.assertRaises(CommandError):backend.execute('initialize',{'axis':0})
            with self.assertRaises(CommandError):backend.execute('realtime',{'axis':0,'mode':'manual','value':10})
            backend.execute('reset')
            end=time.monotonic()+2
            while (not backend.snapshot()['connected'] or backend.snapshot().get('error')) and time.monotonic()<end:time.sleep(.01)
            self.assertEqual(wire.resets,1)
            self.assertEqual(backend.snapshot()['error'],0)
            self.assertTrue(all(a['duty']==0 and not a['initialised'] for a in backend.snapshot()['axes']))
            self.assertFalse(any(c[0] in (rpc.DUTY,rpc.INIT,rpc.LIVE_DUTY,rpc.LIVE_ANGLE) for c in wire.fake.calls))
        finally:backend.close()

    def test_reset_skips_ping_even_after_session_fault(self):
        wire=FaultWire();wire.opened=True;wire.last_ping=0
        wire.call(rpc.RESET)
        self.assertEqual(wire.resets,1)
        self.assertFalse(any(c[:2]==('exchange',rpc.PING) for c in wire.fake.calls))

    def test_non_fault_open_rejection_is_not_treated_as_diagnostic_connection(self):
        wire=FaultWire();wire.fault=0
        original=wire._exchange
        def exchange(op,axis,value):
            if op==rpc.OPEN:raise rpc.RemoteError(2)
            return original(op,axis,value)
        wire._exchange=exchange
        with self.assertRaises(rpc.RemoteError):wire.session()
