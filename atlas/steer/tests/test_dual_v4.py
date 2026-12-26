"""V4 wire settings, axis/UID isolation, image identity and cancellation contract tests."""
import json
import struct
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import _tool_paths
import dual_v4 as d
import fw_image
import dual_can_v4
import verify_dual_v4


def settings():
    axes = []
    for i in range(2):
        axes.append(dict(zip(d.FIELDS, (387286., 0., 0., -6.63, 6.63, 1, 1, 1, 0, 0, 5., 0., 0.025, 0.)), lut=[0]*256))
    return dict(hardware=d.HARDWARE, can_offset=16, enabled_mask=0, commissioned=0, axis=axes)


class DualTests(unittest.TestCase):
    def test_failed_reconnect_handshake_closes_socket(self):
        from unittest.mock import Mock
        sock = Mock()
        sock.recv.side_effect = TimeoutError('target is not running')
        with patch.object(d.socket, 'create_connection', return_value=sock):
            with self.assertRaises(TimeoutError):
                d.Client()
        sock.close.assert_called_once()

    def test_debug_duty_capability_validation_and_timeout_cleanup(self):
        c = object.__new__(d.Client)
        c.info = dict(no_motor_test=1, debug_duty=1, trial_guard=1)
        from unittest.mock import Mock
        c.request = Mock(); c.enter = Mock(); c.stop = Mock()
        with self.assertRaises(RuntimeError): c.begin_duty(1, 0.1, 0.2)
        c.request.assert_not_called()
        for duty, current in ((float('nan'), 0.2), (0.81, 0.2), (0.1, 0), (0.1, 0.501)):
            with self.assertRaises(ValueError): c.duty_arguments(duty, current)
        c.info['no_motor_test'] = 0
        c.begin_duty(1, -0.125, 0.2)
        self.assertEqual(c.request.call_args_list[-2].args, (20, 1))
        self.assertEqual(c.request.call_args_list[-1].args, (19, 1, 200, '-125'))
        c.begin_duty = Mock(side_effect=TimeoutError('disconnected'))
        with self.assertRaises(TimeoutError): c.drive_duty(1, 0.1, 0.2, 1)
        c.stop.assert_called_once()
    def test_no_motor_verifier_rejects_active_bus_and_timing(self):
        def sample(tick):
            return dict(tick=tick,can_active=False,error=0,fault_axis=255,isr_max_us=25,overruns=0,battery=12,
                        axis=[dict(count=0,duty=0,reference=0,sensor_age=0,spi_errors=0) for _ in range(2)])
        rows=[sample(0),sample(20000)]
        info=dict(hclk=168000000,control_hz=2000)
        self.assertFalse(verify_dual_v4.evaluate(info,rows,10))
        rows[1]['can_active']=True; rows[1]['isr_max_us']=130
        self.assertEqual(len(verify_dual_v4.evaluate(info,rows,10)),2)
    def test_can_axis_ids_and_board_status(self):
        self.assertEqual(dual_can_v4.command(16,1,'duty',0.2)[0],0x430)
        self.assertEqual(dual_can_v4.command(0,1,'home'),(0x428,bytes((1,0,0,0,0))))
        status=dual_can_v4.decode(16,0x43b,struct.pack('<BBBBHBB',1,0,3,1,1,0,0))
        self.assertEqual((status['axis'],status['board_mode'],status['fault_axis']),(1,3,0))
        self.assertIsNone(dual_can_v4.decode(16,0x423,b'\0'*4))
        with self.assertRaises(ValueError): dual_can_v4.command(0,1,'current',2.2)
    def test_wire_and_other_axis_preservation(self):
        s = settings()
        raw = d.pack_settings(s)
        self.assertEqual(len(raw), 1152)
        decoded = d.unpack_settings(raw)
        self.assertEqual(decoded['can_offset'], 16)
        decoded['axis'][1]['zero_trim_rad'] = 0.25
        changed = d.pack_settings(decoded)
        self.assertEqual(changed[:16+568], raw[:16+568])
        self.assertEqual(d.unpack_settings(changed)['axis'][1]['zero_trim_rad'], 0.25)

    def test_uid_axis_restore_rejects_and_preserves_board(self):
        c = object.__new__(d.Client)
        c.info = dict(uid=[1, 2, 3])
        source = dict(hardware=d.HARDWARE, version=3, uid=[1, 2, 3], axis_id=1, settings=settings())
        c.read_settings = lambda: d.pack_settings(settings())
        written = []
        c.write_settings = lambda data, axis: written.append((data, axis))
        for bad in (dict(source, axis_id=0), dict(source, uid=[1, 2, 4]), dict(source, version=2)):
            with self.assertRaises(ValueError): c.restore(bad, 1)
        self.assertFalse(written)
        source['settings']['axis'][1]['zero_trim_rad'] = 0.25
        source['settings']['can_offset'] = 0
        c.restore(source, 1)
        result = d.unpack_settings(written[0][0])
        self.assertEqual(result['can_offset'], 16)
        self.assertEqual(result['axis'][0]['zero_trim_rad'], 0)
        self.assertEqual(result['axis'][1]['zero_trim_rad'], 0.25)

    def test_stopped_request_never_sends(self):
        c = object.__new__(d.Client)
        c.cancel = threading.Event(); c.cancel.set()
        with self.assertRaises(InterruptedError): c.request(6)

    def test_old_or_other_hardware_images_rejected(self):
        image = bytearray(600)
        struct.pack_into('<II', image, 0, 0x20020000, fw_image.APP_ADDRESS+9)
        for tag in ((0, 0), (fw_image.HARDWARE, 2), (0x12345678, 3)):
            struct.pack_into('<II', image, fw_image.TAG_OFFSET, *tag)
            with self.assertRaises(ValueError): fw_image.metadata(image)
        struct.pack_into('<II', image, fw_image.TAG_OFFSET, fw_image.HARDWARE, fw_image.FORMAT)
        self.assertEqual(struct.unpack('<8I', fw_image.metadata(image))[-2:], (d.HARDWARE, 3))

    def test_fragmented_response_and_wrong_sequence(self):
        info = dict(v=3, seq=1, ok=1, hw=d.HARDWARE, axes=2, settings_size=1152, uid=[1, 2, 3])
        class Socket:
            def __init__(self):
                data = (json.dumps(dict(info, seq=0))+'\n'+json.dumps(info)+'\n').encode()
                self.parts = [data[:25], data[25:51], data[51:]]
            def setsockopt(self, *args): pass
            def settimeout(self, value): pass
            def sendall(self, data): self.sent = data
            def recv(self, size): return self.parts.pop(0)
            def close(self): pass
        sock = Socket()
        with patch.object(d.socket, 'create_connection', return_value=sock):
            c = d.Client()
            self.assertEqual(c.info['uid'], [1, 2, 3])
            self.assertEqual(sock.sent, b'D4 1 0 0 0 \n')


if __name__ == '__main__':
    unittest.main()
