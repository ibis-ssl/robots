"""CAN再送の冪等フレーム、応答照合、CANRush固有初期化をハードなしで確認する。"""
import struct
import unittest
from unittest.mock import Mock
import can
import socket,json,threading,time
from dual_debug.rpc import CanWire, RttWire, INFO, DUTY, RemoteError
from dual_debug.canrush import CanRushBus


class FakeBus:
    def __init__(self, fail=False):
        self.sent=[];self.fail=fail;self.replies=[]
    def send(self, frame, timeout):
        self.sent.append(bytes(frame.data))
        if len(self.sent)==1:return  # ACKを1回落とす
        magic,op,tag,seq,value=struct.unpack('<BBBBI',frame.data)
        self.replies.append(can.Message(arbitration_id=0x5d1,is_extended_id=False,data=struct.pack('<BBBBI',magic,op|(0x40 if self.fail else 0x80),tag,seq,4 if self.fail else value)))
    def recv(self, timeout):
        return self.replies.pop(0) if self.replies else None


class RpcTests(unittest.TestCase):
    def test_rtt_snapshot_is_one_complete_response(self):
        client,server=socket.socketpair();wire=RttWire(managed=False);wire.socket=client
        wire.last_ping=time.monotonic();requests=[]
        def serve():
            with server:
                line=b''
                while b'\n' not in line:line+=server.recv(4096)
                parts=line.decode().split();requests.append(parts)
                server.sendall((json.dumps({'v':3,'seq':int(parts[1]),'debug_code':0,'values':list(range(28))})+'\n').encode())
        worker=threading.Thread(target=serve);worker.start()
        try:
            self.assertEqual(wire.snapshot(),list(range(28)))
            self.assertEqual(len(requests),1)
            self.assertEqual(requests[0][2],'41')
        finally:wire.close();worker.join(1)
    def test_retry_uses_identical_sequence_and_frame(self):
        wire=CanWire('unused');wire.bus=FakeBus()
        self.assertEqual(wire.call(DUTY,1,150),150)
        self.assertEqual(len(wire.bus.sent),2)
        self.assertEqual(wire.bus.sent[0],wire.bus.sent[1])
    def test_nack_is_not_accepted_as_success(self):
        wire=CanWire('unused');wire.bus=FakeBus(fail=True)
        with self.assertRaises(RemoteError) as result:wire.call(INFO)
        self.assertEqual(result.exception.code,4)
    def test_canrush_initialise_does_not_send_unsupported_y_or_h(self):
        bus=CanRushBus.__new__(CanRushBus);bus._is_shutdown=True
        bus._write=Mock();bus._read=Mock(return_value='\r')
        bus.open()
        self.assertEqual([row.args[0] for row in bus._write.call_args_list],['C','M0','A0','S8','O'])
    def test_canrush_rejection_closes_serial(self):
        bus=CanRushBus.__new__(CanRushBus);bus._is_shutdown=True
        bus.serialPortOrig=Mock();bus._write=Mock();bus._read=Mock(side_effect=['\r','\x07'])
        with self.assertRaises(can.CanInitializationError):bus.open()
        bus.serialPortOrig.close.assert_called_once()

    def test_canrush_retries_close_when_usb_cdc_is_not_ready_yet(self):
        bus = CanRushBus.__new__(CanRushBus)
        bus._is_shutdown = True
        bus._write = Mock()
        bus._read = Mock(side_effect=[None, '\r', '\r', '\r', '\r', '\r'])
        bus.open()
        self.assertEqual([call.args[0] for call in bus._write.call_args_list],
                         ['C', 'C', 'M0', 'A0', 'S8', 'O'])

    def test_canrush_periodic_frame_does_not_wait_for_serial_flush(self):
        bus = CanRushBus.__new__(CanRushBus)
        bus._is_shutdown = True
        bus.serialPortOrig = Mock()
        bus._write('t20080000000000000000')
        bus.serialPortOrig.write.assert_called_once_with(b't20080000000000000000\r')
        bus.serialPortOrig.flush.assert_not_called()

    def test_canrush_bulk_read_keeps_frames_and_error_in_order(self):
        bus = CanRushBus.__new__(CanRushBus)
        bus._is_shutdown = False
        bus._buffer = bytearray()
        data = b't1230\rt1240\r\x07'
        bus.serialPortOrig = Mock(in_waiting=len(data))
        bus.serialPortOrig.read.return_value = data
        self.assertEqual(bus._read(0), 't1230\r')
        self.assertEqual(bus._read(0), 't1240\r')
        try:
            with self.assertRaises(can.CanOperationError):
                bus._read(0)
        finally:
            bus._is_shutdown = True
        bus.serialPortOrig.read.assert_called_once_with(len(data))


if __name__=='__main__':unittest.main()
