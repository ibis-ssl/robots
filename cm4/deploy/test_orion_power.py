"""Orionの起動設定の再適用と対象外機器の保護を検証する。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cm4.deploy import orion_power as power


class PowerTest(unittest.TestCase):
    def test_settings(self):
        original = """# dtparam=audio=on
dtparam=audio=on,i2c_arm=on
dtoverlay=vc4-kms-v3d,cma-128,audio=on
[cm4]
otg_mode=1
[cm5]
dtparam=pcie=on
[all]
enable_uart=1
"""
        result = power.configure(original)
        self.assertIn("dtparam=audio=off,i2c_arm=on", result)
        self.assertIn("dtoverlay=vc4-kms-v3d,cma-128,noaudio", result)
        self.assertIn("otg_mode=1\n[cm5]\ndtparam=pcie=on\n[all]\nenable_uart=1", result)
        self.assertIn("dtparam=pcie=off\ndtoverlay=orion-no-ethernet", result)
        self.assertEqual(power.configure(result), result)
        self.assertNotIn("disable-bt", result)

    def test_install(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(power, "checked") as check, \
                patch.object(power.subprocess, "check_output", return_value=b"dtbo") as compile_dts:
            boot = Path(directory)
            pci = boot / "pci"
            pci.mkdir()
            (boot / "overlays").mkdir()
            config = boot / "config.txt"
            config.write_bytes(b"enable_uart=1\n")
            backup = boot / "config.txt.pre-orion-power"
            for profile, nic in [("atlas-cubie-a7z", "wlan0"), ("orion-cm4", "eth0"),
                                 ("orion-cm4", "wlan0")]:
                check.return_value = dict(profile=profile, interface=nic)
                if profile == "orion-cm4" and nic == "wlan0":
                    (pci / "endpoint").touch()
                with self.assertRaises(SystemExit):
                    power.apply(boot, pci)
            compile_dts.assert_not_called()
            self.assertFalse(backup.exists())
            (pci / "endpoint").unlink()
            power.apply(boot, pci)
            self.assertEqual((boot / "overlays/orion-no-ethernet.dtbo").read_bytes(), b"dtbo")
            first = config.read_bytes()
            self.assertIn(b"dtparam=audio=off", first)
            power.apply(boot, pci)
            self.assertEqual(config.read_bytes(), first)
            self.assertEqual(backup.read_bytes(), b"enable_uart=1\n")
