"""Verify read-only RTT requests, fragmented replies and trace conversions."""
import struct
import unittest
from unittest.mock import Mock

from main_diagnostics.read_steer_observer import decode, decode_fault, read_chunk


class ObserverTests(unittest.TestCase):
    def test_current_steps_keep_phase(self):
        for step, ma in enumerate((1000, 1250, 1500, 1800)):
            header = [0]*12
            header[2] = 2
            row, = decode([100, 0, 0, 0, (step << 22) | (3 << 20) | (1 << 19)], header)
            self.assertEqual((row["start_assist"], row["pwm_mask"]), (1, 0))
            self.assertEqual((row["phase"], row["init_limit_ma"]), (3, ma))

    def test_fault_input_and_previous(self):
        words = [0x464c5401, 0x03010004, 33, 6, 6000, 0x03060202, 0xffffffff, 1,
                 65536+1861, 0x3f800001, 100, 5900, 1824, 0x7fc00000, 99, 5400]
        event = decode_fault(3, words)
        self.assertEqual((event["fault_axis"], event["reason"], event["phase"]), (3, "overcurrent", 2))
        self.assertGreater(event["adc"]["ma"], 1000)
        self.assertEqual(event["adc"]["raw"], 1861)
        self.assertIsNone(event["previous_adc"]["ma"])
        self.assertEqual(event["ab"], -1)
        words[1] = 0x00ff0006
        self.assertIsNone(decode_fault(2, words)["fault_axis"])
        self.assertIsNone(decode_fault(0, [0]*16))
        with self.assertRaises(ValueError):
            decode_fault(0, [1]*16)

    def test_retry_partial_reply(self):
        sock = Mock()
        sock.recv.side_effect = [b"REJECT obs\n", b"OBS 3 15 ", b"FFFFFFFF12345678\n"]
        self.assertEqual(read_chunk(sock, 3, 1, 15, 2), [0xffffffff, 0x12345678])
        self.assertEqual(sock.sendall.call_count, 2)
        sock.sendall.assert_called_with(b"obs 3 1 0015 02\n")

    def test_decode_wrap_and_invalid(self):
        header = [0]*12
        header[8] = 0x7fffffff
        header[9] = struct.unpack("<I", struct.pack("<f", -.001))[0]
        first = [2000, 0x80000001, 0x8000FFFF, 0x80008000, 0]
        second = [4000, 0x80000002, 0x00030001, 0xFFFEFFFC, 1 << 24]
        a, b = list(decode(first + second, header))
        self.assertAlmostEqual(a["deg"], -.002)
        self.assertEqual(a["duty_permille"], -1)
        self.assertIsNone(a["ma"])
        self.assertIsNone(a["residual_ma"])
        self.assertEqual((b["ma"], b["deg_s"], b["residual_ma"]), (3, -.4, -2))
        with self.assertRaises(ValueError):
            list(decode(second + first, header))
