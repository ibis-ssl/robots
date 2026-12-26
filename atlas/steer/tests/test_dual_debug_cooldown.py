"""Verify AI-only host cooldown, persistence, restart rejection and user operation."""
import tempfile
import unittest
from pathlib import Path
import _tool_paths
from dual_debug.cooldown import AiCooldown
from dual_debug.live import LegacyLiveBackend as LiveBackend
from dual_debug.model import CommandError
from dual_debug import rpc
from test_dual_debug_live import FakeWire


class CooldownTests(unittest.TestCase):
    def test_deadlines_survive_new_cli_and_are_per_axis(self):
        now=[1000.0]
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'cool.json'
            first=AiCooldown(path,clock=lambda:now[0])
            self.assertEqual(first.remaining(0),30)
            now[0]+=30
            first.require_ready((0,1))
            first.hold((0,))
            second=AiCooldown(path,clock=lambda:now[0])
            with self.assertRaises(CommandError):second.require_ready((0,))
            second.require_ready((1,))
            now[0]+=29.999
            with self.assertRaises(CommandError):second.require_ready((0,))
            now[0]+=.001
            second.require_ready((0,))

    def test_cli_blocks_before_sending_and_after_stop(self):
        now=[1000.0]
        wire=FakeWire()
        backend=LiveBackend(automatic_test=True,wire_factory=lambda:wire)
        backend._cooldown=AiCooldown(clock=lambda:now[0])
        backend._open()
        try:
            before=len(wire.calls)
            with self.assertRaises(CommandError):backend._motion('duty',{'axis':0,'value':10})
            self.assertEqual(len(wire.calls),before)
            now[0]+=30
            backend._motion('duty',{'axis':0,'value':10})
            # FakeWire reports the drive already stopped; the host starts 30 s.
            with self.assertRaises(CommandError):backend._motion('duty',{'axis':0,'value':10})
            self.assertGreater(backend.snapshot()['axes'][0]['cool'],29)
            backend._motion('stop',{'axis':0}) # Stopping is always permitted.
            now[0]+=30
            backend._poll()
            self.assertEqual(backend.snapshot()['axes'][0]['phase'],'idle')
            self.assertEqual(sum(op==rpc.DUTY for op,_,_ in wire.calls),1)
            backend._motion('duty',{'axis':0,'value':10}) # Only an explicit new command restarts.
        finally:backend.close()

    def test_user_backend_has_no_cooldown(self):
        wire=FakeWire();backend=LiveBackend(wire_factory=lambda:wire)
        backend._open()
        try:
            self.assertIsNone(backend._cooldown)
            backend._motion('duty',{'axis':0,'value':10})
            backend._motion('stop',{'axis':0})
            backend._motion('duty',{'axis':0,'value':10})
            self.assertEqual(backend.snapshot()['axes'][0]['cool'],0)
        finally:backend.close()

    def test_initialisation_resumes_only_after_host_cooldown(self):
        now=[1000.0]
        wire=FakeWire();backend=LiveBackend(automatic_test=True,wire_factory=lambda:wire)
        backend._cooldown=AiCooldown(clock=lambda:now[0]);backend._open()
        try:
            now[0]+=30
            backend._motion('initialize',{'axis':0})
            self.assertFalse(any(op==rpc.RESUME for op,_,_ in wire.calls))
            now[0]+=29.9;backend._poll()
            self.assertFalse(any(op==rpc.RESUME for op,_,_ in wire.calls))
            now[0]+=.1;backend._poll()
            self.assertEqual(sum(op==rpc.RESUME for op,_,_ in wire.calls),1)
        finally:backend.close()

    def test_realtime_updates_cannot_extend_ai_interval(self):
        now=[1000.0]
        backend=LiveBackend(automatic_test=True)
        backend._cooldown=AiCooldown(clock=lambda:now[0])
        now[0]+=30
        backend._begin_ai((0,));backend._active_axes.add(0)
        until=backend._cooldown.until[0]
        now[0]+=2
        backend._check_ai_live((0,));backend._begin_ai((0,))
        self.assertEqual(backend._cooldown.until[0],until)
        now[0]+=1
        with self.assertRaises(CommandError):backend._check_ai_live((0,))
