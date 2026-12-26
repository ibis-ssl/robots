"""独立Pythonバックエンドの軸契約、CLI、通信を実機なしで検証する。"""
import io
import json
from pathlib import Path
import socket
import struct
import sys
import threading
import unittest
from unittest.mock import patch
import _tool_paths
from dual_debug.model import CommandError, MockBackend
from dual_debug.transports import RttBackend, CanBackend, create_backend, decode_snapshot
from dual_debug.cli import main


class ModelTests(unittest.TestCase):
    def test_user_operation_requires_new_start_but_no_cooling(self):
        backend=create_backend('mock')
        backend.execute('connect')
        backend.execute('duty',{'axis':0,'value':15})
        backend.execute('advance',{'seconds':3})
        axis=backend.snapshot()['axes'][0]
        self.assertEqual((axis['duty'],axis['cool'],axis['phase']),(0,0,'idle'))
        backend.execute('advance',{'seconds':1})
        self.assertEqual(backend.snapshot()['axes'][0]['duty'],0)
        backend.execute('duty',{'axis':0,'value':15})
        self.assertEqual(backend.snapshot()['axes'][0]['duty'],15)

    def test_route_preference_and_manual_selection(self):
        backend = MockBackend()
        backend.execute('adapter', {'present': False})
        self.assertEqual(backend.route, 'RTT')
        backend.execute('adapter', {'present': True})
        self.assertEqual(backend.route, 'CAN')
        backend.execute('route', {'route': 'RTT'})
        backend.execute('adapter', {'present': True})
        self.assertEqual(backend.route, 'RTT')

    def test_manual_ignores_initialisation_and_spi_difference(self):
        backend = MockBackend()
        backend.execute('connect')
        backend.axes[1].spi_error_degrees = 90
        backend.execute('duty', {'axis': 1, 'value': 15})
        backend.execute('advance', {'seconds': .1})
        self.assertEqual(backend.axes[1].duty, 15)
        self.assertFalse(backend.axes[1].initialised)
        self.assertEqual(backend.axes[0].duty, 0)

    def test_initialisation_neutral_margin_and_boundary(self):
        backend = MockBackend()
        backend.execute('connect')
        with self.assertRaisesRegex(CommandError, '初期化'):
            backend.execute('angle', {'axis': 0, 'value': 0})
        backend.execute('initialize', {'axis': 0})
        backend.execute('advance', {'seconds': 33})
        self.assertTrue(backend.axes[0].initialised)
        self.assertEqual(backend.axes[0].actual, 0)
        self.assertEqual(backend.axes[0].allowed, {'low': -470, 'high': 470})
        before = backend.snapshot()
        with self.assertRaisesRegex(CommandError, '指定可能'):
            backend.execute('angle', {'axis': 0, 'value': 470.1})
        self.assertEqual(before, backend.snapshot())
        backend.execute('angle', {'axis': 0, 'value': -470})

    def test_axes_stop_independently_and_never_restart_after_cooling(self):
        backend = MockBackend()
        backend.execute('connect')
        for axis in (0, 1):
            backend.execute('duty', {'axis': axis, 'value': 15})
        backend.execute('stop', {'axis': 0})
        self.assertEqual(backend.axes[1].phase, 'running')
        backend.execute('advance', {'seconds': 3})
        self.assertEqual(backend.axes[1].duty, 0)
        self.assertEqual(backend.axes[1].cool, 30)
        backend.execute('advance', {'seconds': 30})
        self.assertEqual(backend.axes[1].phase, 'idle')
        self.assertEqual(backend.axes[1].duty, 0)

    def test_connection_loss_cancels_both_and_angle_reference(self):
        backend = MockBackend()
        backend.execute('connect')
        backend.axes[0].initialised = True
        backend.execute('duty', {'axis': 0, 'value': 15})
        backend.execute('adapter', {'present': False})
        self.assertFalse(backend.connected)
        self.assertFalse(backend.axes[0].initialised)
        self.assertEqual(backend.route, 'RTT')
        self.assertEqual(backend.axes[0].duty, 0)

    def test_bad_parameters_do_not_mutate_state(self):
        backend = MockBackend()
        backend.execute('connect')
        for args in ({'value': float('nan')}, {'value': 81}, {'value': 15, 'current': 2.001}, {'value': 15, 'seconds': 3.1}):
            before = backend.snapshot()
            with self.assertRaises(CommandError):
                backend.execute('duty', {'axis': 0, **args})
            self.assertEqual(before, backend.snapshot())


class CommunicationTests(unittest.TestCase):
    def test_unimplemented_real_motion_is_rejected_before_socket_or_can_open(self):
        for backend in (RttBackend(port=1), CanBackend()):
            with self.assertRaisesRegex(CommandError, '未実装|受信専用'):
                backend.execute('duty', {'axis': 0, 'value': 15})

    def test_rtt_fragmented_response_on_loopback(self):
        frames = []
        with socket.socket() as server:
            server.bind(('127.0.0.1', 0))
            server.listen()
            def respond():
                connection, _ = server.accept()
                with connection:
                    data = b''
                    while b'\n' not in data:
                        data += connection.recv(4096)
                    frames.append(data.decode())
                    seq = int(data.split()[1])
                    response = json.dumps({'v': 3, 'seq': seq, 'ok': 1, 'axes': 2}).encode() + b'\n'
                    connection.sendall(response[:8])
                    connection.sendall(response[8:])
            worker = threading.Thread(target=respond, daemon=True)
            worker.start()
            result = RttBackend(port=server.getsockname()[1]).execute('info')
            worker.join(2)
        self.assertEqual(result['axes'], 2)
        self.assertRegex(frames[0], r'^D4 \d+ 0 0 0 \n$')

    def test_decode_float_and_nan(self):
        bits = struct.unpack('<I', struct.pack('<f', 24.9))[0]
        row = decode_snapshot({'battery': bits, 'axis': [{'angle': 0x7fc00000}]})
        self.assertAlmostEqual(row['battery'], 24.9, places=4)
        self.assertIsNone(row['axis'][0]['angle'])

    def test_auto_selection_uses_detector_without_gui(self):
        with patch('dual_debug.transports.detect', return_value={'adapters': [], 'selected': 'rtt'}):
            self.assertEqual(create_backend('auto').transport, 'rtt')
        with patch('dual_debug.transports.detect', return_value={'adapters': [{'channel': 'COM4'}], 'selected': 'can'}):
            self.assertEqual(create_backend('auto').transport, 'can')

    def test_cli_demo_succeeds_without_gui_import(self):
        # Use subprocess-style JSON emission while retaining StringIO for assertions.
        output = io.StringIO()
        with patch('dual_debug.cli.emit', side_effect=lambda value: output.write(json.dumps(value)+'\n')):
            self.assertEqual(main(['--transport', 'mock', 'demo']), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(len(result['steps']), 8)
        self.assertTrue(all(row['ok'] for row in result['steps']))


if __name__ == '__main__':
    unittest.main()
