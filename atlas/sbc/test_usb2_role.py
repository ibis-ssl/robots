"""Atlas USB 2.0の判定を模擬する。実機・実ネットワークを操作しない。"""
from contextlib import ExitStack
import struct
import unittest
from unittest.mock import patch

from atlas.sbc import usb2_role as usb


def frame(seq, volts=24.5):
    data = bytearray(128)
    data[:2] = b"\xab\xeb"
    data[4] = seq % 256
    struct.pack_into("<f", data, 24, volts)
    data[2] = usb.crc8(data[3:])
    return data


class PowerEvidence(unittest.TestCase):
    def test_sequence_wrap_and_duration(self):
        self.assertEqual(usb.crc8(b"123456789"), 0xf4)
        ev = usb.Evidence()
        for i in range(63):
            self.assertFalse(ev.push(frame(230 + i), i * 0.008))
        self.assertTrue(ev.push(frame(293), 0.504))
        ev = usb.Evidence()
        for i in range(200):
            self.assertFalse(ev.push(frame(i), i * 0.001))

    def test_invalid_or_unchanging_feedback(self):
        bad_crc = frame(63)
        bad_crc[19] ^= 1
        for sample in (b"", frame(63)[:-1], frame(63) + b"0", b"\xab\xea" + frame(63)[2:],
                       bad_crc, frame(62), frame(61), frame(126), frame(63, 5), frame(63, 35),
                       frame(63, float("nan")), frame(63, float("inf"))):
            with self.subTest(sample=sample[:5]):
                ev = usb.Evidence()
                for i in range(63):
                    self.assertFalse(ev.push(frame(i), i * 0.008))
                self.assertFalse(ev.push(sample, 0.504))
                self.assertFalse(ev.push(frame(64), 0.512))

    def test_gap_invalidates_window(self):
        ev = usb.Evidence()
        for i in range(63):
            ev.push(frame(i), i * 0.008)
        self.assertFalse(ev.push(frame(63), 0.60))


class USBState(unittest.TestCase):
    def test_only_unused_device(self):
        with patch.object(usb, "PORT") as port, patch.object(usb, "UDC") as udc, \
                patch.object(usb, "Path") as config:
            for role, state, function, gadgets, allowed in [
                ("usb_device", "not attached", "", [], True),
                ("usb_host", "not attached", "", [], False),
                ("usb_null", "not attached", "", [], False),
                ("usb_device", "configured", "", [], False),
                ("usb_device", "powered", "", [], False),
                ("usb_device", "not attached", "g_serial", [], False),
                ("usb_device", "not attached", "", ["g1"], False),
            ]:
                with self.subTest(role=role, state=state, function=function, gadgets=gadgets):
                    port.joinpath.return_value.read_text.return_value = role
                    udc.joinpath.return_value.read_text.side_effect = [state, function]
                    config.return_value.iterdir.return_value = iter(gadgets)
                    self.assertEqual(usb.device_idle(), allowed)
            port.__truediv__.assert_not_called()


class RoleSelection(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.port = stack.enter_context(patch.object(usb, "PORT"))
        self.port.joinpath.return_value.read_text.return_value = "usb_host"
        self.command = self.port.__truediv__.return_value.open
        self.supported = stack.enter_context(patch.object(usb, "supported", return_value=True))
        self.idle = stack.enter_context(patch.object(usb, "device_idle", return_value=True))
        self.owner = ("503", ("127.0.0.1", 45678))
        self.sender = stack.enter_context(patch.object(usb, "sender", return_value=self.owner))
        self.observe = stack.enter_context(patch.object(
            usb, "observe", return_value=(self.owner, 1.0, 64, 24.5)))
        stack.enter_context(patch.object(usb.time, "monotonic", return_value=1.01))

    def test_usb_only(self):
        self.observe.return_value = None
        usb.choose(True)
        self.command.assert_not_called()

    def test_device_in_use_or_unknown_board(self):
        self.supported.return_value = False
        usb.choose(True)
        self.supported.return_value = True
        self.idle.return_value = False
        usb.choose(True)
        self.observe.assert_not_called()
        self.command.assert_not_called()

    def test_abort_if_device_or_owner_changes_or_data_expires(self):
        self.idle.side_effect = [True, False, True, True, True]
        usb.choose(True)
        self.sender.return_value = None
        usb.choose(True)
        self.sender.return_value = self.owner
        self.observe.return_value = (self.owner, 0.8, 64, 24.5)
        usb.choose(True)
        self.command.assert_not_called()

    def test_check_only_then_one_host_request(self):
        usb.choose(False)
        self.command.assert_not_called()
        usb.choose(True)
        self.port.__truediv__.assert_called_once_with("usb_host")
        self.command.assert_called_once()
        self.command.return_value.__enter__.return_value.read.assert_called_once()

    def test_failed_switch_never_retries(self):
        self.port.joinpath.return_value.read_text.return_value = "usb_device"
        with self.assertRaises(RuntimeError):
            usb.choose(True)
        self.command.assert_called_once()


class Subscription(unittest.TestCase):
    def test_no_bridge_or_foreign_traffic(self):
        with patch.object(usb.socket, "socket") as factory, patch.object(usb, "sender") as sender, \
                patch.object(usb.time, "monotonic", side_effect=range(100)), \
                patch.object(usb.time, "sleep"):
            sock = factory.return_value.__enter__.return_value
            sender.return_value = None
            self.assertIsNone(usb.observe())
            sock.sendto.assert_not_called()
            sender.return_value = ("503", ("127.0.0.1", 45678))
            sock.recvfrom.return_value = (frame(1), ("127.0.0.1", 45679))
            with patch.object(usb, "Evidence") as gate:
                self.assertIsNone(usb.observe())
                gate.return_value.push.assert_not_called()
            sock.sendto.assert_called_with(usb.subscription(0), usb.SUBSCRIBE)


if __name__ == "__main__":
    unittest.main()
