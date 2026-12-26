"""FW成果物の範囲・ベクタ・CRCを検証し、起動許可メタデータを作る。"""
from pathlib import Path
import argparse
import json
import struct
import zlib

# Boot/update_protocol.h と両リンカの配置・識別子に対応する。
# 変更時は doc/guides/development.md「FW変更時のFlashツール確認」を参照。
APP_ADDRESS = 0x08004000
APP_SIZE = 96 * 1024
META_ADDRESS = 0x0801C000
SETTINGS_ADDRESS = 0x0801D000
SETTINGS_SIZE = 12 * 1024
MAGIC = 0x34415050
HARDWARE = 0x34444344
FORMAT = 3
TAG_OFFSET = 0x200

def validate_image(image: bytes) -> None:
    if not 8 <= len(image) <= APP_SIZE:
        raise ValueError("アプリ長は8～98304 bytesです")
    sp, reset = struct.unpack_from("<II", image)
    if not 0x20000000 < sp <= 0x20020000 or sp % 8:
        raise ValueError("初期SPがRAM範囲外です")
    if not reset & 1 or not APP_ADDRESS <= reset & ~1 < APP_ADDRESS + len(image):
        raise ValueError("Reset_Handlerがアプリ範囲外です。新リンカーでビルドしてください")
    if len(image) < TAG_OFFSET + 8 or struct.unpack_from('<II', image, TAG_OFFSET) != (HARDWARE, FORMAT):
        raise ValueError('DualDCMotorDriver_V4 / V3 のイメージ識別子がありません。旧1軸FWは拒否します')

def metadata(image: bytes) -> bytes:
    validate_image(image)
    size, crc = len(image), zlib.crc32(image)
    return struct.pack("<8I", MAGIC, MAGIC ^ 0xFFFFFFFF, size, crc,
                       size ^ 0xFFFFFFFF, crc ^ 0xFFFFFFFF, HARDWARE, FORMAT)

def validate_boot(image: bytes) -> None:
    if not 8 <= len(image) <= 16 * 1024:
        raise ValueError("ブート長が16 KiBを超えています")
    sp, reset = struct.unpack_from("<II", image)
    if not 0x20000000 < sp <= 0x20020000 or sp % 8 or not reset & 1 or not 0x08000000 <= reset & ~1 < 0x08000000 + len(image):
        raise ValueError("ブートのベクタが無効です")
    if len(image) < TAG_OFFSET + 12 or struct.unpack_from('<3I', image, TAG_OFFSET) != (HARDWARE, FORMAT, 0x34425444):
        raise ValueError('V4専用ブートが必要です。旧ブートは新基板の停止GPIOに対応していません')

def elf_load_ranges(path: Path) -> list[tuple[int, int]]:
    """ELF32 little endianの実際のPT_LOAD物理範囲を追加ライブラリなしで検証する。"""
    data = path.read_bytes()
    if data[:6] != b"\x7fELF\x01\x01" or len(data) < 52:
        raise ValueError("ELF32 little endianが必要です")
    phoff = struct.unpack_from("<I", data, 28)[0]
    entsize, count = struct.unpack_from("<HH", data, 42)
    if entsize < 32 or phoff + entsize * count > len(data):
        raise ValueError("不正なELFプログラムヘッダーです")
    result = []
    for i in range(count):
        kind, offset, _, address, size, *_ = struct.unpack_from("<8I", data, phoff + i * entsize)
        if kind != 1 or not size:
            continue
        if offset + size > len(data) or not APP_ADDRESS <= address < APP_ADDRESS + APP_SIZE or size > APP_ADDRESS + APP_SIZE - address:
            raise ValueError(f"ELFロード領域がアプリ外です: {address:#x}+{size:#x}")
        result.append((address, size))
    if not result or min(a for a, _ in result) != APP_ADDRESS:
        raise ValueError("ELFにアプリ先頭のロード領域がありません")
    return result

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--elf", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    image = args.image.read_bytes()
    meta = metadata(image)
    ranges = elf_load_ranges(args.elf) if args.elf else []
    output = args.output or args.image.with_suffix(".metadata.bin")
    output.write_bytes(meta)
    print(json.dumps({"hardware": hex(HARDWARE), "format": FORMAT, "address": hex(APP_ADDRESS), "size": len(image), "crc32": hex(zlib.crc32(image)),
                      "metadata": str(output), "elf_load_ranges": ranges}, ensure_ascii=False))

if __name__ == "__main__":
    main()
