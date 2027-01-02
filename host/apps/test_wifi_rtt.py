"""外部の機体・無線・SSHを必要としないUDP往復測定のテスト。"""
import contextlib
import csv
import io
import json
import os
import struct
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from host.apps import wifi_rtt
from host.lib import wifi_echo


class Echo(unittest.TestCase):
    def test_restrict_peer_length_token_and_range(self):
        token = bytes(range(16))
        peer = ("192.168.20.155", 51000)
        valid = wifi_echo.PACKET.pack(token, 3)
        self.assertEqual(len(valid), 128)
        stop = wifi_echo.PACKET.pack(token, wifi_echo.END)
        with patch.dict(os.environ, SSH_CONNECTION="192.168.20.155 42000 192.168.20.100 22"), \
                patch.object(wifi_echo, "interface", return_value="wlan0"), \
                patch.object(wifi_echo, "timestamp_option", return_value=None), \
                patch.object(wifi_echo.socket, "SO_BINDTODEVICE", 25, create=True), \
                patch.object(wifi_echo.socket, "socket") as make, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            sock = make.return_value.__enter__.return_value
            sock.recvfrom.side_effect = [
                (valid, (peer[0], 51001)), (valid, ("192.168.20.151", peer[1])),
                (stop[:-1], peer), (valid + b"X", peer), (bytes(128), peer),
                (valid[:-1] + b"x", peer), (wifi_echo.PACKET.pack(token, 300), peer),
                (valid, peer), (valid, peer), (stop, peer),
            ]
            wifi_echo.serve("192.168.20.100", *peer, token, 100, 1)
            sock.bind.assert_called_once_with(("192.168.20.100", 40087))
            sock.sendto.assert_called_once_with(valid, peer)
            records = json.loads(output.getvalue().splitlines()[1])
            self.assertEqual(list(records), ["3"])
            self.assertEqual(records["3"][2], 1)

    def test_kernel_realtime_is_separate_and_optional(self):
        level = wifi_echo.socket.SOL_SOCKET
        valid = struct.pack("=qq", 81, 7000)
        self.assertEqual(wifi_echo.kernel_ns([(level, 35, valid)], 35), 81_000_007_000)
        for bad in ([], [(level, 36, valid)], [(level, 35, valid[:-1])],
                    [(level, 35, struct.pack("=qq", 81, 1_000_000_000))]):
            self.assertIsNone(wifi_echo.kernel_ns(bad, 35))

    def test_timestamp_readback_and_fallback(self):
        with patch.object(wifi_echo.sys, "platform", "linux"), \
                patch.object(wifi_echo.os, "uname", create=True) as uname, \
                patch.object(wifi_echo.struct, "calcsize", return_value=8), \
                patch.object(wifi_echo.socket, "socket") as sock:
            uname.return_value.machine = "unknown"
            self.assertIsNone(wifi_echo.timestamp_option(sock))
            sock.setsockopt.assert_not_called()
            uname.return_value.machine = "aarch64"
            option = wifi_echo.timestamp_option(sock)
            self.assertIsInstance(option, int)
            sock.setsockopt.assert_called_once_with(wifi_echo.socket.SOL_SOCKET, option, 1)
            sock.setsockopt.side_effect = OSError("not supported")
            self.assertIsNone(wifi_echo.timestamp_option(sock))

    def test_route_mismatch_before_socket(self):
        with patch.dict(os.environ, SSH_CONNECTION="192.168.20.155 42000 192.168.20.101 22"), \
                patch.object(wifi_echo.socket, "socket") as make, self.assertRaises(RuntimeError):
            wifi_echo.serve("192.168.20.100", "192.168.20.155", 51000, bytes(16), 125, 1)
        make.assert_not_called()

    def test_no_unique_ip(self):
        with patch.object(wifi_echo.subprocess, "check_output", return_value=b"[]"):
            with self.assertRaises(RuntimeError):
                wifi_echo.interface("192.168.20.100")


class Report(unittest.TestCase):
    def test_missing_packets_break_jitter_and_warmup_excluded(self):
        # 最初の1件は除外。対象は1, 3, 未着, 10, 復路欠損, 4 ms。
        pc = ([0] * 7, [80_000_000, 1_000_000, 3_000_000, None, 10_000_000, None, 4_000_000],
              [3, 0, 0, 0, 0, 0, 1])
        board = {i: (0, 1, 0) for i in (0, 1, 2, 4, 5, 6)}
        result = wifi_rtt.summarize(pc, board, 1)
        self.assertEqual(result["sent"], 6)
        self.assertEqual(result["uplink_lost"], 1)
        self.assertEqual(result["downlink_lost"], 1)
        self.assertEqual(result["duplicates"], 1)
        self.assertEqual(result["rx_inversions"], 1)
        self.assertEqual(result["over8_ms"], 1)
        self.assertEqual(result["mean_ms"], 4.5)
        self.assertEqual(result["jitter_ms"], 2.0)
        self.assertEqual(result["max_rx_gap_ms"], 6.0)

    def test_single_reply_and_tx_stall(self):
        pc = ([0, 25_000_000], [None, 48_000_000], [0, 0])
        result = wifi_rtt.summarize(pc, {1: (2, 3, 0)}, 0)
        self.assertEqual(result["max_tx_gap_ms"], 25)
        self.assertEqual(result["p999_ms"], 23)
        self.assertEqual(result["over20_ms"], 1)
        self.assertNotIn("jitter_ms", result)

    def test_missing_all_and_inconsistent_data(self):
        result = wifi_rtt.summarize(([1], [None], [0]), {}, 0)
        self.assertEqual(result["loss_pct"], 100)
        self.assertNotIn("mean_ms", result)
        with self.assertRaises(ValueError):
            wifi_rtt.summarize(([1], [2], [0]), {}, 0)

    def test_cli_keeps_raw_timestamps_and_no_overwrite(self):
        count = 300
        pc = ([0] * count, [2_000_000] * count, [0] * count)
        board = {i: (5000, 6000, 0, 900000, 901000) for i in range(count)}
        with tempfile.TemporaryDirectory() as root, patch.object(wifi_rtt, "probe") as probe, \
                contextlib.redirect_stdout(io.StringIO()):
            output = Path(root) / "result"
            probe.return_value = ({"interface": "wlan0"}, pc, board)
            with patch("sys.argv", ["wifi-rtt", "--ssh", "atlas-00", "--machine-no", "0",
                                    "--rate-hz", "100", "--seconds", "1", "--output", str(output)]):
                wifi_rtt.main()
                with self.assertRaises(FileExistsError):
                    wifi_rtt.main()
            probe.assert_called_once_with("atlas-00", 0, 100, 1, False)
            with (output / "packets.csv").open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), count)
            self.assertEqual(rows[199]["warmup"], "1")
            self.assertEqual(rows[200]["warmup"], "0")
            self.assertEqual(rows[200]["sbc_tx_ns"], "6000")
            self.assertEqual(rows[200]["sbc_kernel_realtime_ns"], "900000")
            self.assertEqual(json.loads((output / "summary.json").read_text())["sent"], 100)

    def test_no_ssh_option_or_port_override(self):
        with patch.object(wifi_rtt, "probe") as probe, contextlib.redirect_stderr(io.StringIO()):
            for extra in (["--ssh=-V"], ["--ssh=atlas-00", "--port", "12345"]):
                with patch("sys.argv", ["wifi-rtt", "--machine-no", "0", "--output", "unused", *extra]), \
                        self.assertRaises(SystemExit):
                    wifi_rtt.main()
            probe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
