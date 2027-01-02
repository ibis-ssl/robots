"""Atlas A7ZのUSB 2.0の判定。実機や/dev/memへのアクセスは行わない。"""
from contextlib import ExitStack, nullcontext
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from atlas.sbc import usb2_role as usb

EMPTY = 0x4303F000
WIFI = 0x4703F000


class LineSelection(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)

        def mock(name, **kwargs):
            return stack.enter_context(patch.object(usb, name, **kwargs))

        self.read = Mock(return_value=WIFI)
        self.mapping = mock("status_register", return_value=nullcontext(self.read))
        self.supported = mock("supported", return_value=True)
        self.idle = mock("device_idle", return_value=True)
        self.switch = mock("switch")
        self.detect = mock("enumerated", return_value="35bc:0108")
        self.now = 0.0
        stack.enter_context(patch.object(usb.time, "monotonic", side_effect=lambda: self.now))
        stack.enter_context(patch.object(usb.time, "sleep", side_effect=self.advance))

    def advance(self, delay):
        self.now += delay

    def test_logic_levels(self):
        self.assertEqual([usb.lines(EMPTY | (i << 26)) for i in range(4)],
                         ["00", "10", "01", "11"])

    def test_measured_wifi(self):
        self.detect.side_effect = [None, None, "35bc:0108"]
        self.assertIn("35bc:0108", usb.choose(True))
        self.assertEqual(self.read.call_count, 64)
        self.switch.assert_called_once_with("usb_host")

    def test_pc_and_adapter_only(self):
        self.read.return_value = EMPTY
        self.assertIn("00=64", usb.choose(True))
        self.switch.assert_not_called()

    def test_one_bad_sample_or_unverified_setup(self):
        for word in (EMPTY, 0x4B03F000, 0x4F03F000, 0x4702F000, 0, 0xffffffff):
            with self.subTest(word=word):
                self.read.side_effect = [WIFI] * 63 + [word]
                usb.choose(True)
                self.switch.assert_not_called()

    def test_read_only(self):
        self.assertIn("Host候補", usb.choose(False))
        self.switch.assert_not_called()

    def test_no_mmio_for_wrong_kernel_or_busy_controller(self):
        self.supported.return_value = False
        usb.choose(True)
        self.supported.return_value = True
        self.idle.return_value = False
        usb.choose(True)
        self.mapping.assert_not_called()
        self.switch.assert_not_called()

    def test_lost_idle_or_sample_gap(self):
        self.idle.side_effect = [True] * 65 + [False]
        usb.choose(True)
        self.idle.side_effect = None
        with patch.object(usb, "PERIOD", 0.1):
            usb.choose(True)
        self.switch.assert_not_called()

    def test_no_register_access(self):
        self.mapping.side_effect = PermissionError
        with self.assertRaises(PermissionError):
            usb.choose(True)
        self.switch.assert_not_called()

    def test_missing_device_returns_once(self):
        self.detect.return_value = None
        with patch.object(usb, "role", return_value="usb_host"), patch.object(usb, "GADGETS") as cfg:
            cfg.iterdir.return_value = iter(())
            self.assertIn("復帰", usb.choose(True))
        self.assertEqual([c.args[0] for c in self.switch.call_args_list], ["usb_host", "usb_device"])

    def test_no_fallback_when_another_user_has_taken_over(self):
        self.detect.return_value = None
        with patch.object(usb, "role", return_value="usb_device"):
            with self.assertRaises(RuntimeError):
                usb.choose(True)
        self.switch.assert_called_once_with("usb_host")

    def test_no_retry_on_switch_error(self):
        self.switch.side_effect = RuntimeError
        with self.assertRaises(RuntimeError):
            usb.choose(True)
        self.switch.assert_called_once_with("usb_host")


class HardwareGuard(unittest.TestCase):
    def test_required_clock_and_idle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gadgets = root / "gadgets"
            gadgets.mkdir()
            for name, value in [("otg_role", "usb_device"), ("state", "not attached"),
                                ("function", ""), ("usb0-device/clk_enable_count", "1"),
                                ("usb0-ehci/clk_enable_count", "0"), ("usb0-ohci/clk_enable_count", "0")]:
                (root / name).parent.mkdir(exist_ok=True)
                (root / name).write_text(value)
            with patch.multiple(usb, PORT=root, UDC=root, GADGETS=gadgets, CLOCKS=root):
                self.assertTrue(usb.device_idle())
                for name, value in [("otg_role", "usb_host"), ("state", "configured"),
                                    ("function", "g_serial"), ("usb0-device/clk_enable_count", "0"),
                                    ("usb0-ohci/clk_enable_count", "1"), ("usb0-ehci/clk_enable_count", "1")]:
                    before = (root / name).read_text()
                    (root / name).write_text(value)
                    self.assertFalse(usb.device_idle())
                    (root / name).write_text(before)
                (gadgets / "test").mkdir()
                self.assertFalse(usb.device_idle())

    def test_direct_device_on_usb0_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("other/usb3/3-1", "ehci/usb7/7-2", "ohci/usb8/8-1"):
                child = root / name
                child.mkdir(parents=True)
                (child / "idVendor").write_text("35bc\n")
                (child / "idProduct").write_text("0108\n")
            with patch.object(usb, "CONTROLLERS", [root / "ehci"]):
                self.assertIsNone(usb.enumerated())
            with patch.object(usb, "CONTROLLERS", [root / "ehci", root / "ohci"]):
                self.assertEqual(usb.enumerated(), "35bc:0108")

    def test_no_otg_or_retry(self):
        with patch.object(usb, "PORT") as port, patch.object(usb, "role", return_value="usb_device"):
            with self.assertRaises(ValueError):
                usb.switch("usb_otg")
            with self.assertRaises(RuntimeError):
                usb.switch("usb_host")
            port.__truediv__.assert_called_once_with("usb_host")
            port.__truediv__.return_value.open.return_value.__enter__.return_value.read.assert_called_once()


if __name__ == "__main__":
    unittest.main()
