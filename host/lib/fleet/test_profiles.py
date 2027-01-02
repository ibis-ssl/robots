"""構成別の起動設定と配備前照合を機体へ接続せずに検証する。"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from cm4.deploy.device import API, TARGET, WIFI, ATLAS_WIFI, render, resolve
from host.lib.fleet import deploy, inventory


class Profiles(unittest.TestCase):
    def setUp(self):
        self.host = inventory.Host(0, "192.168.20.100", "radxa", profile="atlas-cubie-a7z")
        self.cfg = inventory.deployment_profile(self.host)

    def test_direct(self):
        units = render(self.cfg, "radxa", "/home/radxa", "/home/radxa/robots")
        self.assertEqual(set(units), {TARGET, ATLAS_WIFI})
        self.assertIn("/robots/atlas/sbc/atlas_spi.py 0", units[TARGET])
        self.assertNotIn("serial", units[TARGET])
        self.assertIn("SupplementaryGroups=spidev", units[TARGET])
        self.assertIn("Before=atlas-spi.service", units[ATLAS_WIFI])
        self.assertIn("atlas-usb2-role.service", units[ATLAS_WIFI])
        self.assertIn("RefuseManualStart=yes", units[ATLAS_WIFI])
        self.assertLess(units[TARGET].index("device.py check"),
                        units[TARGET].index("atlas_spi.py 0"))
        self.assertNotIn("addr show dev wlan0", units[TARGET])
        with self.assertRaises(ValueError):
            resolve(dict(profile="atlas-cubie-a7z", machine_no=0, serial="/dev/serial0"))

    def test_atlas_number_and_install_root(self):
        cfg = resolve(dict(profile="atlas-cubie-a7z", machine_no=7))
        self.assertEqual(cfg["board"], "Radxa Cubie A7Z")
        unit = render(cfg, "radxa", "/home/radxa", "/home/radxa/robots")[TARGET]
        self.assertIn("device.py check atlas-cubie-a7z 7", unit)
        self.assertIn("atlas_spi.py 7", unit)
        self.assertEqual(deploy.REMOTE_REPO_RELATIVE, "robots")

    def test_api(self):
        config = resolve(dict(machine_no=3, profile="orion-cm4", interface="wifi1"))
        units = render(config, "ibis", "/home/ibis", "/home/ibis/robots")
        self.assertEqual(set(units), {API, WIFI})
        self.assertIn("INTERFACE=wifi1", units[API])
        self.assertIn("ORION_MACHINE_NO=3", units[API])
        self.assertIn("/dev/serial0", units[API])

    def test_disabled_and_invalid(self):
        for profile, number in [("atlas-zero", 0), ("atlas-cubie-a7z", 11), ("../x", 0)]:
            with self.assertRaises(ValueError):
                resolve(dict(profile=profile, machine_no=number))
        with self.assertRaises(ValueError):
            inventory.deployment_profile(inventory.Host(-1, "192.168.20.100"))
        with self.assertRaises(ValueError):
            inventory.deployment_profile(inventory.Host(1, "192.168.20.100"))

    def test_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hosts.json"
            for row in [dict(machine_no=0), dict(machine_no=1, ip=self.host.ip)]:
                path.write_text(json.dumps({"hosts": [dict(machine_no=0), row]}))
                with self.assertRaises(ValueError):
                    inventory.load_inventory(path)

    @patch.object(deploy.ssh, "run")
    def test_state(self, run):
        for states, expected in [("active", "Running"), ("active\ninactive", "Degraded"),
                                 ("inactive", "Stopped"), ("", "Degraded")]:
            run.return_value.stdout = states
            self.assertEqual(deploy.service_state(None, self.host, self.cfg), expected)

    @patch.object(deploy.ssh, "sftp_put_atomic")
    @patch.object(deploy.ssh, "connect", return_value=Mock())
    @patch.object(deploy.ssh, "sftp_get_text")
    def test_force_never_bypasses_identity(self, read, connect, put):
        for value in [None, '{"machine_no":0,"profile":"orion-cm4"}',
                      '{"machine_no":2,"profile":"atlas-cubie-a7z"}']:
            read.return_value = value
            result = deploy.deploy_one(self.host, None, "abc", "HEAD", False, force=True)
            self.assertFalse(result.ok)
            self.assertEqual(result.stage, "preflight")
        put.assert_not_called()
