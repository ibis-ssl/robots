"""Atlasの起動時のWi-Fi選択と配備時のNIC照合を模擬する。"""
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cm4.deploy import atlas_wifi as wifi, device

IP = "192.168.20.100"
USB = "wlx0123456789ab"
UID = "atlas-test"


class Selection(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        net = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(wifi, "NET", net))
        self.usb = net / USB
        (self.usb / "device").mkdir(parents=True)
        (self.usb / "device/modalias").write_text("usb:v35BCp0108d0000dc00dsc00\n")
        (self.usb / "phy80211").mkdir()
        (self.usb / "statistics").mkdir()
        (self.usb / "statistics/rx_packets").write_text("0")
        self.owner = ["wlan0"]
        self.calls = []
        self.current = "wlan0"
        self.fail = False
        stack.enter_context(patch.object(wifi, "nm", side_effect=self.nm))
        stack.enter_context(patch.object(wifi, "owners", side_effect=lambda _: self.owner))
        self.verify = stack.enter_context(patch.object(wifi, "verify_usb"))
        self.arp = stack.enter_context(patch.object(wifi, "announce"))

    def nm(self, *args, **kwargs):
        self.calls.append(args)
        if args[0] == "-g":
            if args[1] == "GENERAL.STATE":
                return "30 (disconnected)"
            if args[1] == "UUID,TYPE":
                return UID + ":802-11-wireless"
            if args[1] == "GENERAL.CON-UUID":
                return UID
            return "wlan0\nyes\n\nmanual\n" + IP + "/24"
        if args[:2] in [("dev", "disconnect"), ("con", "down")]:
            self.owner = []
        if args[:2] == ("con", "modify"):
            self.assertEqual(args[2], "--temporary")
            self.current = args[-1]
        if args[:2] == ("con", "up"):
            self.assertEqual(self.current, args[-1])
            self.assertEqual(self.owner, [])
            if self.fail and self.current == USB:
                raise RuntimeError("authentication failed")
            self.owner = [self.current]

    def test_prefer_usb(self):
        self.assertIn(USB, wifi.select("wlan0", IP))
        self.assertEqual(self.owner, [USB])
        self.verify.assert_called_once_with(USB, IP, UID, 0)

    def test_absent_or_wrong_device(self):
        (self.usb / "device/modalias").write_text("usb:v0BDAp1A2Bd0000")
        with patch.object(wifi.time, "monotonic", side_effect=[30, 31, 33]), patch.object(wifi.time, "sleep"):
            self.assertIn("wlan0", wifi.select("wlan0", IP))
        self.assertEqual(self.calls, [])
        self.assertFalse(wifi.is_tx20u("../" + USB))

    def test_auth_failure(self):
        self.fail = True
        self.assertIn("復元", wifi.select("wlan0", IP))
        self.assertEqual(self.owner, ["wlan0"])
        self.arp.assert_called_once_with("wlan0", IP)

    def test_verification_timeout(self):
        self.verify.side_effect = wifi.subprocess.TimeoutExpired(["ip"], 2)
        self.assertIn("復元", wifi.select("wlan0", IP))
        self.assertEqual(self.owner, ["wlan0"])

    def test_conflicting_ip(self):
        self.owner.append(USB)
        with self.assertRaises(RuntimeError):
            wifi.select("wlan0", IP)
        self.assertFalse(any(call[0] != "-g" for call in self.calls))

    def test_device_check_requires_one_known_ip_owner(self):
        with patch.object(device, "DEVICE") as config, patch.object(device, "Path") as path:
            config.read_text.return_value = '{"profile":"atlas-cubie-a7z","machine_no":0}'
            path.return_value.read_text.return_value = "Radxa Cubie A7Z"
            path.return_value.is_char_device.return_value = True
            for names in (["wlan0"], [USB]):
                self.owner = names
                self.assertEqual(device.checked()["interface"], names[0])
            for names in ([], ["eth0"], [USB, "wlan0"]):
                self.owner = names
                with self.assertRaises(ValueError):
                    device.checked()


class UsbRxWait(unittest.TestCase):
    """procの共有読み出し先、固定値、版の違いを模擬する。"""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(wifi, "NET", root / "net"))
        stack.enter_context(patch.object(wifi, "RTL_PROC", root / "proc"))
        self.release = stack.enter_context(patch.object(wifi.platform, "release", return_value="6.6.98-8-aw2511"))
        nic = wifi.NET / USB
        module = nic / "device/driver/module"
        module.mkdir(parents=True)
        (nic / "phy80211").mkdir()
        self.alias = nic / "device/modalias"
        self.alias.write_text("usb:v35BCp0108d0000dc00dsc00dp00icFFiscFFipFFin00")
        self.speed = nic / "speed"
        self.speed.write_text("480\n")
        self.version = module / "version"
        self.version.write_text("v1.19.21-86-g85f01e54fa.20250826\n")
        self.source = module / "srcversion"
        self.source.write_text("9DA0D3A3E330891F20638CF\n")
        self.proc = wifi.RTL_PROC / USB
        self.proc.mkdir(parents=True)
        self.read = self.proc / "read_reg"
        self.write = self.proc / "write_reg"
        self.write.touch()
        self.initial = "reg_read32(0x8900)=0x80002004\n"
        self.tuned = "reg_read32(0x8900)=0x80000104\n"

    def apply(self, *replies):
        read_text = Path.read_text
        values = iter(replies)

        def read(path):
            if path == self.read:
                self.assertEqual(read_text(path), "8900 4\n")
                return next(values)
            return read_text(path)

        with patch.object(Path, "read_text", read):
            return wifi.shorten_usb_rx_wait(USB)

    def test_write_timeout_only_and_verify(self):
        self.assertIn("照合済み", self.apply(self.initial, self.tuned))
        self.assertEqual(self.write.read_text(), "8901 01 1\n")

    def test_never_overwrite_unknown_or_already_tuned(self):
        for response in (self.tuned, "reg_read32(0x8904)=0x80002004",
                         "reg_read32(0x8900)=0x80002005", "", "bad value"):
            self.apply(response)
            self.assertEqual(self.write.read_text(), "")

    def test_other_devices_builds_and_speeds(self):
        self.release.return_value = "other"
        self.apply()
        self.release.return_value = "6.6.98-8-aw2511"
        for path, other in ((self.speed, "5000"), (self.source, "new"),
                            (self.version, "old"), (self.alias, "usb:v35BCp0108d0001"),
                            (self.alias, "usb:v0BDAp1A2B")):
            old = path.read_text()
            path.write_text(other)
            self.apply()
            path.write_text(old)
        self.assertFalse(self.read.exists())
        self.assertEqual(self.write.read_text(), "")

    def test_missing_proc_interface_or_failed_readback(self):
        self.assertIn("照合不一致", self.apply(self.initial, self.initial))
        with patch.object(wifi, "RTL_PROC", self.proc / "absent"):
            self.assertIn("確認できません", self.apply())


class Link(unittest.TestCase):
    def test_lease_and_route(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nic = root / USB
            (nic / "statistics").mkdir(parents=True)
            (nic / "carrier").write_text("1")
            (nic / "statistics/rx_packets").write_text("1")
            with patch.object(wifi, "NET", root), patch.object(wifi, "nm", return_value=UID), \
                    patch.object(wifi, "owners", return_value=[USB]), patch.object(wifi, "announce"), \
                    patch.object(wifi, "is_tx20u", return_value=True), patch.object(wifi.time, "sleep"), \
                    patch.object(wifi, "shorten_usb_rx_wait", return_value="検証条件外") as shorten, \
                    patch.object(wifi.subprocess, "check_output") as route:
                route.return_value = '[{"dev":"wlan0"}]'
                with self.assertRaises(RuntimeError):
                    wifi.verify_usb(USB, IP, UID, 0)
                shorten.assert_not_called()
                route.return_value = '[{"dev":"' + USB + '"}]'
                with self.assertRaises(RuntimeError):
                    wifi.verify_usb(USB, IP, UID, 1)
                wifi.verify_usb(USB, IP, UID, 0)
                self.assertEqual(shorten.call_count, 2)
                shorten.assert_called_with(USB)
                self.assertIn("224.5.20.100", route.call_args.args[0])

    def test_duplicate_address(self):
        sample = [{"ifname": name, "addr_info": [{"local": IP}]} for name in ("wlan0", USB)]
        with patch.object(wifi.subprocess, "check_output", return_value=wifi.json.dumps(sample)):
            self.assertEqual(wifi.owners(IP), ["wlan0", USB])


if __name__ == "__main__":
    unittest.main()
