"""FW範囲検査、ST-Link確定順序・設定保持、CANホスト再送を実機なしで検証する。"""
from pathlib import Path
import struct
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zlib

import _tool_paths
import fw_image
import flash_firmware
import can_fw_update

def image(size=600):
    data = bytearray(struct.pack("<II", 0x20020000, fw_image.APP_ADDRESS+9) + b"\x5a"*(size-8))
    if size >= fw_image.TAG_OFFSET + 8:
        struct.pack_into('<II', data, fw_image.TAG_OFFSET, fw_image.HARDWARE, fw_image.FORMAT)
    return bytes(data)

def elf(address=fw_image.APP_ADDRESS, size=600):
    header = bytearray(84 + size)
    header[:6] = b"\x7fELF\x01\x01"
    struct.pack_into("<I", header, 28, 52)
    struct.pack_into("<HH", header, 42, 32, 1)
    struct.pack_into("<8I", header, 52, 1, 84, address, address, size, size, 5, 4)
    return bytes(header)

class ImageTests(unittest.TestCase):
    def test_vectors_size_and_crc(self):
        app = image()
        m = struct.unpack("<8I", fw_image.metadata(app))
        self.assertEqual(m[:4], (fw_image.MAGIC, fw_image.MAGIC ^ 0xFFFFFFFF, len(app), zlib.crc32(app)))
        for bad in (b"", b"\0"*7, b"\0"*600, image(fw_image.APP_SIZE+1),
                    struct.pack("<II", 0x20020004, fw_image.APP_ADDRESS+9)+b"\0"*10,
                    struct.pack("<II", 0x20020000, 0x08000009)+b"\0"*10):
            with self.assertRaises(ValueError):
                fw_image.validate_image(bad)

    def test_elf_rejects_loadable_settings_and_overflow(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"app.elf"
            p.write_bytes(elf())
            self.assertEqual(fw_image.elf_load_ranges(p), [(fw_image.APP_ADDRESS,600)])
            for address in (0x08000000, fw_image.SETTINGS_ADDRESS, 0xFFFFFFFF, 0x20000000):
                p.write_bytes(elf(address))
                with self.assertRaises(ValueError):
                    fw_image.elf_load_ranges(p)

    def test_frame_layout(self):
        self.assertEqual(can_fw_update.command(0x10,0x123456,0x89ABCDEF),bytes.fromhex("10 56 34 12 ef cd ab 89"))
        block = bytes(range(256))
        frames = can_fw_update.block_frames(block)
        self.assertEqual(len(frames),43)
        self.assertTrue(all(len(f)==8 for f in frames))
        self.assertEqual(b"".join(f[2:] for f in frames),block+b"\xff\xff")

class FlashTests(unittest.TestCase):
    def test_normal_update_preserves_settings_and_commits_last(self):
        self.run_update()

    def test_provision_preserves_legacy_and_settings(self):
        self.run_update(provision=True)

    def test_settings_mismatch_never_commits(self):
        self.run_update(corrupt_settings=True)

    def test_missing_boot_refuses_normal_update(self):
        self.run_update(missing_boot=True)

    def run_update(self, provision=False, corrupt_settings=False, missing_boot=False):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); app=root/"app.bin"; app.write_bytes(image()); app.with_suffix(".elf").write_bytes(elf())
            boot=root/"boot.bin"
            boot_data=bytearray(struct.pack("<II",0x20020000,0x08000009)+b"\xa6"*520)
            struct.pack_into('<3I',boot_data,fw_image.TAG_OFFSET,fw_image.HARDWARE,fw_image.FORMAT,0x34425444)
            boot.write_bytes(boot_data)
            memory=bytearray(b"\x35"*(128*1024))
            if not missing_boot and not provision:
                memory[:len(boot.read_bytes())]=boot.read_bytes()
            original=bytes(memory[0x1D000:]); wrote=[]
            def run(args, check):
                self.assertTrue(check)
                if "-u" in args:
                    at=args.index("-u"); physical=int(args[at+1],0); address=physical-0x08000000; size=int(args[at+2])
                    registers={0xE0042000:struct.pack('<I',0x469), 0x1FFF75E0:struct.pack('<HH',128,0),
                               0x40022020:struct.pack('<I',0xFBAFF8AA)+b'\0'*92}
                    Path(args[at+3]).write_bytes(registers.get(physical,memory[address:address+size]))
                if "-w" in args:
                    at=args.index("-w"); data=Path(args[at+1]).read_bytes(); address=int(args[at+2],0)-0x08000000
                    self.assertLessEqual(address+len(data),0x1D000)
                    if address == 0x4000:
                        self.assertEqual(memory[0x1C000:0x1C008],b"\xff"*8)
                    if address == 0x1C000:
                        self.assertEqual(memory[0x4000:0x4000+len(image())],image())
                        self.assertEqual(bytes(memory[0x1D000:]),original)
                        self.assertIn("--skipErase",args)
                    if "--skipErase" not in args:
                        start=address//4096*4096; end=(address+len(data)+4095)//4096*4096
                        memory[start:end]=b"\xff"*(end-start)
                    memory[address:address+len(data)]=data; wrote.append(address)
                    if corrupt_settings and address==0x4000:
                        memory[0x1D000]^=1
            with patch.object(flash_firmware.subprocess,"run",side_effect=run):
                if corrupt_settings or missing_boot:
                    with self.assertRaises(RuntimeError):
                        flash_firmware.update(Path("fake"),app,boot,root/"backup",provision=provision)
                    self.assertNotIn(0x1C000,wrote)
                    if missing_boot:
                        self.assertEqual(wrote,[])
                else:
                    flash_firmware.update(Path("fake"),app,boot,root/"backup",provision=provision)
                    self.assertEqual(wrote[-1],0x1C000)
                    self.assertEqual(bytes(memory[0x1D000:]),original)
                    self.assertEqual(bytes(memory[0x1C000:0x1C020]),fw_image.metadata(image()))

class CanTests(unittest.TestCase):
    def test_retry_and_node_filter(self):
        class Message:
            def __init__(self, arbitration_id, data, is_extended_id=False):
                self.arbitration_id=arbitration_id; self.data=data; self.is_extended_id=is_extended_id
                self.is_remote_frame=self.is_error_frame=self.is_fd=False
        class Bus:
            def __init__(self): self.sent=[]; self.rx=[]
            def recv(self,timeout): return self.rx.pop(0) if self.rx else None
            def send(self,message,timeout):
                self.sent.append(message)
                if len(self.sent)==2:
                    self.rx=[Message(0x602,bytes([2,0,0,0])+struct.pack("<I",123)),
                             Message(0x612,bytes([2,0,0,0])+struct.pack("<I",98304))]
        bus=Bus()
        with patch.dict(sys.modules,{"can":types.SimpleNamespace(Message=Message)}):
            self.assertEqual(can_fw_update.Updater(bus,16).exchange(can_fw_update.command(2)),98304)
        self.assertEqual(len(bus.sent),2)
        self.assertTrue(all(m.arbitration_id==0x610 for m in bus.sent))

if __name__ == "__main__":
    unittest.main()
