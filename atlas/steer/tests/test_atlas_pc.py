"""新PC経路の符号化、通常CAN送信、停止・再接続・RTT非駆動を実機なしで検証する。"""
import math
import queue
import socket
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch,Mock
from pathlib import Path
import _tool_paths
import can
from dual_debug.atlas_protocol import ANGLE,DUTY,encode_command,decode_feedback,decode_calibration
from dual_debug.atlas_live import AtlasBackend
from dual_debug.rtt_readonly import ReadWire
from dual_debug.recorder import NullRecorder
from dual_debug.cooldown import AiCooldown
from dual_debug.model import CommandError


class FakeLink:
    def __init__(self,board_id=0):
        self.board_id=board_id
        self.sent=[];self.queue=queue.Queue();self.last=0;self.closed=False;self.requests=[0,0];self.fail=False
        self.initialised=[False,False];self.init_at=[None,None]
    def connect(self):self.closed=False
    def close(self):self.closed=True
    def identity(self):return dict(board_id=self.board_id,uid=[1,2,3+self.board_id],error=0,fault_axis=255,board_mode=1)
    def normal_bus(self,ids):return self
    def shutdown(self):pass
    def send(self,frame,timeout):
        self.sent.append((time.monotonic(),frame.arbitration_id,bytes(frame.data)))
        if frame.arbitration_id==0x350+2*self.board_id:
            for i,r in enumerate(frame.data):
                if r==3 and self.requests[i]!=3:self.init_at[i]=time.monotonic();self.initialised[i]=False
            self.requests=list(frame.data)
    def recv(self,timeout):
        if self.fail:raise OSError('disconnected')
        try:return self.queue.get_nowait()
        except queue.Empty:pass
        now=time.monotonic()
        if now-self.last<.002:return None
        self.last=now
        for i in (0,1):
            if self.requests[i]==3 and self.init_at[i] is not None and now-self.init_at[i]>.12:self.initialised[i]=True
        d=bytearray()
        for i in (0,1):d+=struct.pack('<hBB',0 if self.initialised[i] else -32768,1 if self.initialised[i] else 0,3 if self.initialised[i] else 2 if self.requests[i]==3 else 1)
        self.queue.put(can.Message(arbitration_id=0x510+2*self.board_id,is_extended_id=False,data=d))
        return can.Message(arbitration_id=0x230+2*self.board_id,is_extended_id=False,data=struct.pack('<hHhH',0 if self.initialised[0] else -32768,250,0 if self.initialised[1] else -32768,500))
    def call(self,op,axis=0,value=0):
        if op==11:return 255 if value==18 else 1 if value==19 else 0
        if value==0:return (16 if self.initialised[axis] else 0)|(2<<24 if self.requests[axis]==3 and not self.initialised[axis] else 0)
        if value==7:return (-500000)&0xffffffff
        if value==8:return 500000
        return 0


class CodecTests(unittest.TestCase):
    def test_temperature_axes_invalid_and_timeout(self):
        backend=AtlasBackend(channel='fake',recorder=NullRecorder())
        self.addCleanup(backend.close)
        backend.board_id=1
        def values():
            return [axis['temperature'] for axis in backend.snapshot()['axes']]
        self.assertEqual(values(),[None,None])
        backend._receive(can.Message(arbitration_id=0x292,is_extended_id=False,data=struct.pack('<hh',250,-100)))
        self.assertEqual(values(),[25.,-10.])
        backend._receive(can.Message(arbitration_id=0x292,is_extended_id=False,data=struct.pack('<hh',-32768,500)))
        self.assertEqual(values(),[None,50.])
        def voltage(mv):
            backend._receive(can.Message(arbitration_id=0x292,is_extended_id=False,data=struct.pack('<hhH',250,-100,mv)))
            return backend.snapshot()['battery']
        self.assertEqual(voltage(23456),23.456)
        self.assertEqual(values(),[25.,-10.])
        self.assertIsNone(voltage(65535))
        self.assertEqual(voltage(0),0)
        backend._receive(can.Message(arbitration_id=0x292,is_extended_id=False,data=bytes(4)))
        self.assertIsNone(backend.snapshot()['battery'])
        self.assertEqual(voltage(23456),23.456)
        backend._temperature_at-=3
        self.assertIsNone(backend.snapshot()['battery'])
        self.assertEqual(values(),[None,None])


    def test_steering_gains_use_the_configured_multiplier_bounds(self):
        from dual_debug.atlas_protocol import format_gain, steering_profile
        low = steering_profile((.5, 0., .01, .1, 8.))
        high = steering_profile((25., 0., .5, 5., 8.))
        self.assertEqual((low[0], low[3], high[:4]), (.5, 1, (25., 0., .5, 50)))
        self.assertEqual(format_gain(low[2]), '0.01')
        for invalid in (math.nan, math.inf, 1e39, 25.1, .499):
            with self.assertRaises(CommandError):
                steering_profile((invalid, 0., .1, 1., 8.))
        with self.assertRaises(CommandError):
            steering_profile((5., .001, .1, 1., 8.))

    def test_monitor_decodes_both_boards_without_maintenance_offset(self):
        from dual_debug.transports import decode_can
        row=decode_can(0,0x232,struct.pack('<hHhH',100,250,-100,500))
        self.assertEqual(row['board_id'],1)
        self.assertEqual(row['axes'][0]['measured_current'],.25)
        row=decode_can(16,0x120,encode_command(ANGLE,[dict(value=5,current=.25,duty_limit=10)]*2))
        self.assertEqual(row['board_id'],0)
        self.assertAlmostEqual(row['axes'][1]['value'],4.9847328,places=5)
    def test_angle_full_duty_and_two_amp_limit(self):
        axes=[dict(value=5,current=2,duty_limit=100)]*2
        self.assertEqual(encode_command(ANGLE,axes)[2:4],bytes((200,200)))
        with self.assertRaises(CommandError):encode_command(DUTY,axes)

    def test_wire_examples_and_limit_floor(self):
        axes=[dict(value=90,current=.5,duty_limit=20),dict(value=-90,current=.25,duty_limit=80)]
        self.assertEqual(encode_command(ANGLE,axes).hex(' '),'23 06 32 28 dd f9 19 a0')
        axes[0].update(value=15,current=.256,duty_limit=20.3);axes[1]['value']=-10
        self.assertEqual(encode_command(DUTY,axes).hex(' '),'dc 05 19 28 18 fc 19 a0')
        for value in (float('nan'),float('inf'),81):
            axes[0]['value']=value
            with self.assertRaises(CommandError):encode_command(DUTY,axes)
    def test_invalid_measurements_and_flags(self):
        values=decode_feedback(bytes.fromhex('00 80 ff ff 00 00 f4 01'))
        self.assertIsNone(values[0]['actual']);self.assertIsNone(values[0]['measured_current']);self.assertEqual(values[1]['measured_current'],.5)
        with self.assertRaises(CommandError):decode_calibration(bytes.fromhex('00 80 01 01 00 80 00 01'))


class AtlasBackendTests(unittest.TestCase):
    def setUp(self):
        self.link=FakeLink();self.backend=AtlasBackend(channel='fake',recorder=NullRecorder(),link_factory=lambda:self.link)
        self.backend.execute('connect')
    def tearDown(self):self.backend.close()
    def wait(self,condition,seconds=2):
        until=time.monotonic()+seconds
        while not condition():
            self.assertLess(time.monotonic(),until);time.sleep(.005)
    def test_connection_and_snapshot_never_start_motion(self):
        time.sleep(.03)
        self.assertFalse(any(identifier in (0x120,0x130) for _,identifier,_ in self.link.sent))
        self.assertEqual(self.backend.snapshot()['uid'],[1,2,3])
        self.assertEqual(self.backend.snapshot()['axes'][0]['current_limit'],1)
        self.assertEqual(self.backend.snapshot()['axes'][0]['angle_duty_limit'],100)

    def test_selected_board_switches_offsets_without_accessing_other_outputs(self):
        links = {0: FakeLink(1), 16: FakeLink(0)}
        backend = AtlasBackend(channel='fake', recorder=NullRecorder())
        try:
            with patch.object(backend, '_new_link', side_effect=lambda: links[backend.offset]):
                for board, offset in ((1, 0), (0, 16), (1, 0)):
                    backend.execute('connect', {'board_id': board})
                    self.assertEqual(backend.snapshot()['uid'], [1, 2, 3 + board])
                    self.assertEqual(backend.offset, offset)
                    with self.assertRaises(CommandError):
                        backend.execute('connect', {'board_id': 1 - board})
                    self.assertFalse(backend.execute('disconnect')['connected'])
            for offset, link in links.items():
                control_id = 0x352 if offset == 0 else 0x350
                self.assertTrue(link.sent)
                self.assertTrue(all(identifier == control_id and payload == b'\0\0'
                                    for _, identifier, payload in link.sent))
        finally:
            backend.close()
    def test_flash_priority_discards_motion_and_reconnects_without_replay(self):
        pending=[False]
        with patch('dual_debug.atlas_live.flash_pending',side_effect=lambda:pending[0]):
            self.backend.execute('realtime',dict(axis=0,mode='manual',value=10,current=.25))
            self.wait(lambda:any(identifier==0x130 for _,identifier,_ in self.link.sent))
            pending[0]=True
            self.wait(lambda:not self.backend.snapshot()['connected'])
            self.assertEqual(self.backend._requests,[0,0])
            before=len([row for row in self.link.sent if row[1]==0x130])
            pending[0]=False;self.wait(lambda:self.backend.snapshot()['connected'])
            time.sleep(.03)
            self.assertEqual(len([row for row in self.link.sent if row[1]==0x130]),before)
    def test_lut_rejects_other_probe_uid(self):
        reader=Mock();reader.execute.side_effect=[{},dict(uid=[9,9,9])]
        with patch('dual_debug.rtt_readonly.ReadOnlyBackend',return_value=reader):
            with self.assertRaisesRegex(CommandError,'UID'):self.backend.execute('lut',dict(axis=0))
        self.assertEqual(reader.execute.call_count,2);reader.close.assert_called_once()
    def test_periodic_pairs_independent_stop_and_deadline(self):
        self.backend.execute('duty',dict(axis=0,value=15,current=.256,seconds=.12))
        self.backend.execute('duty',dict(axis=1,value=-10,current=.5,seconds=.2))
        self.wait(lambda:len([r for r in self.link.sent if r[1]==0x130])>10)
        self.assertEqual(self.backend.snapshot()['axes'][0]['current_limit'],.25)
        self.backend.execute('stop',dict(axis=0));self.assertEqual(self.backend._requests,[0,2])
        self.wait(lambda:self.backend._requests==[0,0])
        data=[r[2] for r in self.link.sent if r[1]==0x130]
        self.assertTrue(any(struct.unpack('<hBBhBB',r)[2]>0 for r in data))
    def test_mixed_mode_is_rejected_without_disturbing_other_axis(self):
        self.backend.execute('duty',dict(axis=0,value=10,current=.25,seconds=.2))
        with self.assertRaises(CommandError):self.backend.execute('initialize',dict(axis=1))
        self.assertEqual(self.backend._requests,[2,0])
    def test_initialization_complete_is_observed_and_does_not_repeat(self):
        self.assertEqual(self.backend.snapshot()['axes'][0]['init_current'],1.5)
        self.assertEqual(self.backend.snapshot()['axes'][0]['init_search_duty'],30)
        with self.assertRaisesRegex(CommandError,'1.5 A'):
            self.backend.execute('initialize',dict(axis=0,timeout=1,current=2.0))
        self.backend.execute('initialize',dict(axis=0,timeout=1,current=1.5,search_duty=30,neutral_duty=30))
        self.wait(lambda:self.backend._requests[0]==0 and self.backend.snapshot()['axes'][0]['initialised'])
        self.assertFalse(any(identifier in (0x120,0x130) for _,identifier,_ in self.link.sent))
    def test_unplug_discards_commands(self):
        self.backend.execute('realtime',dict(axis=0,mode='manual',value=10,current=.25))
        self.link.fail=True;self.wait(lambda:not self.backend.snapshot()['connected'])
        self.assertEqual(self.backend._requests,[0,0]);self.assertFalse(self.backend.snapshot()['axes'][0]['initialised'])
    def test_error_stops_both_axes(self):
        self.backend.execute('duty',dict(axis=0,value=10,current=.25,seconds=.2))
        self.link.queue.put(can.Message(arbitration_id=0,is_extended_id=False,data=struct.pack('<HHf',1,1,0)))
        self.wait(lambda:self.backend._requests==[0,0])
    def test_ai_deadline_cannot_be_extended_and_cooldown_survives_restart(self):
        now=[1000.]
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'cool.json'
            self.backend.automatic_test=True
            self.backend._cooldown=AiCooldown(path,clock=lambda:now[0])
            with self.assertRaises(CommandError):self.backend.execute('realtime',dict(axis=0,mode='manual',value=10,current=.25))
            self.assertEqual(self.backend._requests,[0,0])
            now[0]+=30
            self.backend.execute('realtime',dict(axis=0,mode='manual',value=10,current=.25))
            deadline=self.backend._deadlines[0]
            self.backend.execute('realtime',dict(axis=0,mode='manual',value=15,current=.25))
            self.assertEqual(self.backend._deadlines[0],deadline)
            self.backend.execute('stop')
            second=AiCooldown(path,clock=lambda:now[0])
            with self.assertRaises(CommandError):second.require_ready((0,))
            now[0]+=30;second.require_ready((0,))
        self.backend._cooldown=None
    def test_initialization_operation_has_bounded_deadline(self):
        self.backend.execute('initialize',dict(axis=0,timeout=240))
        self.assertLessEqual(self.backend._deadlines[0]-time.monotonic(),30)
        self.backend.execute('stop')
    def test_board_id_mismatch_is_rejected_before_normal_can(self):
        other=AtlasBackend(channel='fake',board_id=1,recorder=NullRecorder(),link_factory=FakeLink)
        try:
            with self.assertRaises(CommandError):other._open()
            self.assertIsNone(other._bus)
            self.assertFalse(other.snapshot()['connected'])
        finally:other.close()
    def test_two_boards_use_separate_normal_ids_and_disconnect_independently(self):
        link=FakeLink(1)
        other=AtlasBackend(channel='fake',board_id=1,recorder=NullRecorder(),link_factory=lambda:link)
        try:
            other.execute('connect')
            self.backend.execute('realtime',dict(axis=0,mode='manual',value=10,current=.25))
            other.execute('realtime',dict(axis=1,mode='manual',value=-10,current=.25))
            self.wait(lambda:any(identifier==0x132 for _,identifier,_ in link.sent))
            self.assertTrue(any(identifier==0x130 for _,identifier,_ in self.link.sent))
            self.backend.execute('disconnect');time.sleep(.03)
            self.assertTrue(other.snapshot()['connected'])
            self.assertEqual(other._requests,[0,2])
            self.assertFalse(any(identifier in (0x120,0x130,0x350) for _,identifier,_ in link.sent))
        finally:other.close()
    def test_rtt_read_does_not_use_common_rpc(self):
        import json
        client,server=socket.socketpair();wire=ReadWire(managed=False);wire.socket=client
        def serve():
            packet=server.recv(1024);self.assertEqual(packet.decode().split()[2],'9')
            seq=int(packet.split()[1]);server.sendall((json.dumps(dict(seq=seq,ok=1,offset=64,hex='00'*32))+'\n').encode());server.close()
        thread=threading.Thread(target=serve);thread.start()
        try:self.assertEqual(len(wire.read(9,64)['hex']),64)
        finally:wire.close();thread.join(1)


if __name__=='__main__':unittest.main()
