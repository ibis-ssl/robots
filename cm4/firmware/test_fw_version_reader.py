"""FW version応答とバイナリdescriptor読出しのホスト単体試験を行う。"""

import datetime as dt
import struct
import fw_identity as fw
import tempfile
import unittest
from pathlib import Path

from fw_version_reader import FW_VERSION_MAGIC, crc32c, image_identity, request_packet


class FirmwareVersionReaderTest(unittest.TestCase):
    def test_date_version(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "VERSION"
            path.write_text("2")
            self.assertEqual(struct.pack("<I", fw.build_id(directory, dt.date(2020, 1, 2))).hex(), "02000180")
            path.write_text("65535")
            self.assertEqual(fw.build_id(directory, fw.EPOCH + dt.timedelta(days=32767)), 0xffffffff)
            for day in (-1, 32768):
                with self.assertRaises(ValueError):
                    fw.build_id(directory, fw.EPOCH + dt.timedelta(days=day))
            for bad in ("0", "65536", "-1", "1.0", ""):
                path.write_text(bad)
                with self.assertRaises(ValueError):
                    fw.build_id(directory)
        self.assertEqual(fw.describe(0x803b0001), "2020-02-29 v1")
        self.assertEqual(fw.describe(1798305387), "2026-12-27 legacy")
        self.assertEqual(fw.describe(0), "-")
        self.assertEqual(fw.describe(0x80000000), "INVALID")
        self.assertFalse(fw.valid(0x80010000))
        self.assertTrue(fw.valid(0x80010001))
        self.assertTrue(fw.valid(0x70000000))

    def test_request_checksum(self) -> None:
        packet = request_packet()
        self.assertEqual(len(packet), 72)
        self.assertEqual(packet[:5], b"\xFEFWVR")
        self.assertEqual(packet[-1], sum(packet[:-1]) & 0xFF)

    def test_image_identity(self) -> None:
        image = bytearray(0x500)
        struct.pack_into("<II", image, 0x400, FW_VERSION_MAGIC, 123456789)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "app.bin"
            path.write_bytes(image)
            self.assertEqual(image_identity(path), (123456789, crc32c(image)))


if __name__ == "__main__":
    unittest.main()
