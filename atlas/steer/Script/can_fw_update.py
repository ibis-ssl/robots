"""1 Mbps Classic CAN経由で256 byteブロックの停止待ち更新を実行する。"""
import argparse
from pathlib import Path
import struct
import time
import zlib
from fw_image import validate_image, HARDWARE, FORMAT

# V4方式専用。OFW転送と0x611版照会を同時に行わない（offset 16とIDが重複する）。
def command(opcode: int, argument=0, value=0) -> bytes:
    if not 0 <= argument <= 0xFFFFFF:
        raise ValueError("24 bit引数範囲外")
    return bytes([opcode]) + argument.to_bytes(3, "little") + struct.pack("<I", value)

def block_frames(block: bytes):
    if len(block) != 256:
        raise ValueError("ブロックは256 byte必要です")
    padded = block + b"\xff\xff"
    return [struct.pack("<H", i) + padded[i*6:i*6+6] for i in range(43)]

class Updater:
    def __init__(self, bus, offset=0, timeout=1.0, retries=3):
        if offset not in (0, 16):
            raise ValueError("offsetは0または16")
        self.bus, self.offset, self.timeout, self.retries = bus, offset, timeout, retries

    def exchange(self, payload, *, data=False, timeout=None):
        import can
        opcode = 0x20 if data else payload[0]
        index = struct.unpack_from("<H", payload)[0] if data else None
        # Drain replies from older requests; only one host may update each node.
        while self.bus.recv(0) is not None:
            pass
        for _ in range(self.retries):
            self.bus.send(can.Message(arbitration_id=(0x601 if data else 0x600)+self.offset,
                                      is_extended_id=False, data=payload), timeout=self.timeout)
            end = time.monotonic() + (timeout or self.timeout)
            while time.monotonic() < end:
                response = self.bus.recv(max(0, end-time.monotonic()))
                if response is None:
                    break
                if response.arbitration_id != 0x602+self.offset or response.is_extended_id or response.is_remote_frame or response.is_error_frame or response.is_fd or len(response.data) != 8:
                    continue
                d = response.data
                if d[0] != opcode or (index is not None and struct.unpack_from("<H", d, 2)[0] != index):
                    continue
                if d[1]:
                    raise RuntimeError(f"ブート拒否 opcode={opcode:#x}, status={d[1]}")
                return struct.unpack_from("<I", d, 4)[0]
        raise TimeoutError(f"CAN更新応答なし opcode={opcode:#x}; 次回BEGINから再実行できます")

    def write(self, image: bytes):
        validate_image(image)
        self.exchange(command(1), timeout=2)
        if self.exchange(command(5)) != HARDWARE:
            raise ValueError('接続先はDualDCMotorDriver_V4ではありません')
        self.exchange(command(6, FORMAT, HARDWARE))
        capacity = self.exchange(command(2))
        if len(image) > capacity:
            raise ValueError("接続先のアプリ領域を超えています")
        self.exchange(command(0x10, len(image), zlib.crc32(image)), timeout=10)
        for offset in range(0, len(image), 256):
            block = image[offset:offset+256].ljust(256, b"\xff")
            self.exchange(command(0x11, offset))
            for frame in block_frames(block):
                self.exchange(frame, data=True)
            received = self.exchange(command(0x12, offset, zlib.crc32(block)))
            if received != min(offset+256, len(image)):
                raise RuntimeError("受信済み長が一致しません")
        self.exchange(command(0x13), timeout=3)
        if self.exchange(command(3)) != len(image) or self.exchange(command(4)) != zlib.crc32(image):
            raise RuntimeError("確定済みイメージの長さ/CRCが一致しません")
        # FINISH confirms a durable bootable image; a lost reset ACK is harmless.
        try:
            self.exchange(command(0x14))
        except TimeoutError:
            print("更新確定済み。再起動応答は未受信です。ST-Link/RTTで起動を確認してください（起動後CANは監視専用）")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("image", type=Path)
    p.add_argument("--interface", default="slcan")
    p.add_argument("--channel", required=True)
    p.add_argument("--offset", type=lambda x: int(x, 0), default=0, choices=(0,16))
    a = p.parse_args()
    image = a.image.read_bytes()
    validate_image(image)
    import can
    with can.Bus(interface=a.interface, channel=a.channel, bitrate=1000000) as bus:
        Updater(bus, a.offset).write(image)
    print(f"更新確定: {len(image)} bytes, offset={a.offset:#x}")

if __name__ == "__main__":
    main()
