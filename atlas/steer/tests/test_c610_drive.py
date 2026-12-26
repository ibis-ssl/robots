"""C610の2バス振分け・PI出力・通信停止時の0 Aをハードなしで確認する。"""
import queue
import struct
import time
from types import SimpleNamespace
import unittest

import _tool_paths
import can

from dual_debug.c610_drive import C610Drive, SpeedTuning, WheelConfig
from dual_debug.model import CommandError
from dual_debug.c610_protocol import command_payload, decode_payload


class Link:
    def __init__(self, channel):
        self.key = channel
        self.hub = SimpleNamespace(error=None)
        self.receives = queue.Queue()
        self.sends = []

    def subscribe_latest(self, ids):
        return self

    def read_latest(self):
        while True:
            try:
                received, frame = self.receives.get_nowait()
            except queue.Empty:
                return
            yield received, frame, 1

    def send(self, message, timeout):
        self.sends.append((message.arbitration_id, bytes(message.data)))

    def feed(self, esc_id, rpm=0):
        frame = can.Message(arbitration_id=0x200 + esc_id, is_extended_id=False,
                            data=struct.pack('>Hhhxx', 2000, rpm, 55))
        self.receives.put((time.monotonic(), frame))

    def shutdown(self):
        pass


class C610DriveTests(unittest.TestCase):
    def setUp(self):
        self.links = [Link('COM12'), Link('COM46')]
        self.boards = [SimpleNamespace(c610_context=lambda link=link: (link, 0, True, False))
                       for link in self.links]
        self.drive = C610Drive(self.boards)
        self.addCleanup(self.drive.close)
        self.configs = (WheelConfig(1), WheelConfig(3, -1), WheelConfig(2), WheelConfig(3))

    def poll(self, condition, *, feed=False):
        end = time.monotonic() + 2
        while time.monotonic() < end:
            if feed:
                for wheel, config in enumerate(self.configs):
                    self.links[wheel // 2].feed(config.esc_id)
            if condition():
                return
            time.sleep(.004)
        self.fail('C610 worker did not reach expected state')

    def arm(self, wheels=(0, 1, 2, 3)):
        def ready():
            samples = self.drive.snapshot()['feedback']
            return len(samples) == 4 and all(sample.count >= 3 for sample in samples.values())
        self.poll(ready, feed=True)
        self.assertEqual([link.sends for link in self.links], [[], []])
        self.drive.start(wheels, self.configs, 1., .5)

    def test_payload_and_feedback_range(self):
        self.assertEqual(command_payload({1: .5, 3: -.1}), bytes.fromhex('01f40000ff9c0000'))
        self.assertEqual(decode_payload(bytes.fromhex('1fffff0000220000')), (8191, -256, 34))
        self.assertIsNone(decode_payload(bytes.fromhex('2000000000000000')))

    def test_same_esc_id_on_two_buses_has_independent_output(self):
        self.arm()
        self.poll(lambda: all(any(payload != bytes(8) for _, payload in link.sends)
                              for link in self.links), feed=True)
        a, b = [struct.unpack('>hhhh', link.sends[-1][1]) for link in self.links]
        self.assertGreater(a[0], 0)
        self.assertLess(a[2], 0)
        self.assertGreater(b[1], 0)
        self.assertGreater(b[2], 0)
        self.assertEqual((a[1], a[3], b[0], b[3]), (0, 0, 0, 0))
        self.assertTrue(all(identifier == 0x200 for link in self.links for identifier, _ in link.sends))
        self.drive.stop()
        self.assertEqual([link.sends[-1][1] for link in self.links], [bytes(8)] * 2)

    def test_full_scale_and_live_tuning_limit_wire_current(self):
        self.arm((0,))
        tuning = SpeedTuning(kp=.1, ramp=1000.)
        self.drive.configure(tuning, 10.)
        self.drive.set_target(300.)
        with self.assertRaises(CommandError):
            self.drive.set_target(300.01)
        with self.assertRaises(CommandError):
            self.drive.configure(tuning, 10.01)
        with self.assertRaises(CommandError):
            SpeedTuning(ki=float('nan'))
        sent = self.links[0].sends
        self.poll(lambda: any(payload[:2] == bytes.fromhex('2710') for _, payload in sent), feed=True)
        with self.drive.lock:
            self.drive.configure(SpeedTuning(kp=.05, ramp=1000.), .2)
            after = len(sent)
        self.poll(lambda: len(sent) > after, feed=True)
        self.assertEqual(sent[after][1], bytes.fromhex('00c8000000000000'))

    def test_one_wheel_feedback_timeout_disarms_without_replay(self):
        self.arm((2,))
        self.poll(lambda: any(payload != bytes(8) for _, payload in self.links[1].sends), feed=True)
        self.poll(lambda: not self.drive.snapshot()['active'])
        self.assertEqual(self.links[0].sends, [])
        self.assertEqual(self.links[1].sends[-1][1], bytes(8))
        self.assertIn('帰還', self.drive.snapshot()['message'])
        sent = len(self.links[1].sends)
        for _ in range(4):
            self.links[1].feed(2)
        time.sleep(.04)
        self.assertTrue(all(data == bytes(8) for _, data in self.links[1].sends[sent:]))
