"""校正ストリームのTCP分割、連番欠落、受信独立性を実機接続なしで検証する。"""
import queue
import socket
import sys
import time
import unittest
from pathlib import Path
import _tool_paths
from calibration_stream import Decoder, Receiver, PACKET, next_sequence


def packet(seq, phase=6):
    return PACKET.pack(b'SCS1', seq, phase, seq, -123, 456, 457, seq, 0)


class StreamTest(unittest.TestCase):
    def test_fragmentation_and_coalescing(self):
        decoder = Decoder(); frames = []
        data = b'noise' + b''.join(packet(i) for i in range(3000))
        for i in range(0, len(data), 17): frames.extend(decoder.feed(data[i:i+17]))
        self.assertEqual(len(frames), 3000)
        self.assertEqual(frames[-1], (2999, 6, (2999, -123, 456, 457, 2999, 0)))
        self.assertEqual(PACKET.size, 32)

    def test_loss_and_wrap(self):
        self.assertEqual(next_sequence(0xffffffff, 0), 0)
        with self.assertRaises(ValueError): next_sequence(100, 102)
        with self.assertRaises(ValueError): next_sequence(100, 100)

    def test_invalid_phase(self):
        with self.assertRaises(ValueError): Decoder().feed(packet(1, 255))

    def test_receiver_runs_while_consumer_is_busy(self):
        sender, target = socket.socketpair(); receiver = Receiver(target)
        try:
            sender.sendall(b''.join(packet(i) for i in range(1000)))
            deadline = time.monotonic() + 2
            while receiver.frames.qsize() < 1000 and time.monotonic() < deadline: time.sleep(.001)
            self.assertEqual(len(receiver.drain()), 1000)
        finally: receiver.close(); sender.close()

    def test_closed_data_socket_reports_failure(self):
        sender, target = socket.socketpair(); receiver = Receiver(target)
        try:
            sender.close(); receiver.thread.join(timeout=2)
            with self.assertRaises(ConnectionError): receiver.drain()
        finally: receiver.close()

class GuiCaptureTest(unittest.TestCase):
    def test_complete_stream_is_used_without_per_sample_requests(self):
        import threading
        from unittest.mock import Mock, patch
        from encoder_calibration_gui import CalibrationApp, STATUS
        from maintenance_protocol import SETTINGS
        app = CalibrationApp.__new__(CalibrationApp)
        app.stop = threading.Event(); app.aborted = threading.Event()
        app.jobs = queue.Queue(); app.events = queue.Queue()
        app.jobs.put(('connect', None)); app.jobs.put(('lut', None))
        app.client = None
        transport = Mock()
        settings = {'counts_per_turn': 387286}
        identity = b'\0'*14 + SETTINGS.size.to_bytes(2, 'little') + b'\0\0'
        phases = iter((0, 4, 8))
        def request(op, *args, **kwargs):
            if op == 1: return identity
            if op == 13: return STATUS.pack(next(phases), 0, 0, 1000, 0, 0, -100, 100, 100., 123, 123, 600, 600, 0)
            return b''
        transport.request.side_effect = request
        frames = [(i, 5 if i == 0 else 8 if i == 599 else 6, (i, i, 123, 123, i, 0)) for i in range(600)]
        app.stream = Mock()
        app.stream.drain.side_effect = [[(0, 4, (0,)*6)], [], [], frames]
        app.open_connection = lambda config: setattr(app, 'client', transport)
        app.log_samples = Mock()
        app.log_record = lambda kind, record: app.stop.set() if record.get('event') == 'calculated' else None
        with patch('encoder_calibration_gui.unpack_settings', return_value=settings), \
                patch('encoder_calibration_gui.fit_automatic_calibration', return_value={'lut': [0]*256}) as fit:
            app.run_worker()
        self.assertEqual(len(fit.call_args.args[0]), 600)
        self.assertNotIn(9, [call.args[0] for call in transport.request.call_args_list])
        app.log_samples.assert_called_once()

if __name__ == '__main__': unittest.main()
