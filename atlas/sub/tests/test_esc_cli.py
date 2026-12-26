"""Check 4way error handling and Atlas telemetry parsing without hardware."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Script"))
import esc


class Diagnostics(unittest.TestCase):
    def test_stale(self):
        lines = [
            b"Atlas mV=24000 cmd=0 ball=0 us=1500 sw5=0\n",
            b"ESC fresh=0 crc=10 T=39 cV=2400 cA=123 mAh=99 eRPM=0\n",
        ]
        (row,) = esc.samples(lines)
        self.assertEqual(row["pwm_us"], 1500)
        self.assertIsNone(row["eRPM"])
        self.assertIsNone(row["temperature_C"])
        self.assertEqual(row["crc_errors"], 10)

    def test_fresh(self):
        lines = [
            b"Atlas mV=24000 cmd=1 ball=0 us=1600 sw5=0\n",
            b"ESC fresh=1 crc=0 T=39 cV=2390 cA=123 mAh=99 eRPM=8000\n",
        ]
        (row,) = esc.samples(lines)
        self.assertEqual((row["esc_A"], row["esc_V"], row["eRPM"]), (1.23, 23.9, 8000))
        self.assertTrue(row["command"])

    def test_exit_on_failure(self):
        class Port:
            port = "test"

        with patch.object(
            esc,
            "exchange",
            side_effect=[
                b"l",
                b"4wARm328P16",
                bytes([200, 7]),
                bytes.fromhex("06376d04"),
                b"\0",
                b"bad",
                b"\0",
            ],
        ) as mocked:
            with self.assertRaises(ValueError):
                esc.check(Port(), 2)
            self.assertEqual(
                [c.args[1] for c in mocked.call_args_list],
                [0x31, 0x32, 0x33, 0x37, 0x30, 0x3A, 0x34],
            )


if __name__ == "__main__":
    unittest.main()
