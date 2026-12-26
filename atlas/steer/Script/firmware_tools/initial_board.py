"""128 KiB G474の未書込基板を検査・退避し、連続Flash配置とFlash起動へ設定する。"""
import struct


# バンク・起動オプション変更時は、リンカと Boot/update_protocol.h の配置も照合する。
OPTR = 0x40022020
DBANK = 1 << 22
NSWBOOT0 = 1 << 26
NBOOT0 = 1 << 27


def prepare_initial_board(read, run):
    """readはバックアップ保存付き。既存データのある基板のバンク配置は変更しない。"""
    device = struct.unpack('<I', read(0xE0042000, 4, 'device_id.bin'))[0] & 0xFFF
    capacity = struct.unpack('<H', read(0x1FFF75E0, 4, 'flash_size.bin')[:2])[0]
    registers = read(OPTR, 96, 'option_registers_before.bin')
    option = struct.unpack_from('<I', registers)[0]
    if device != 0x469 or capacity not in (128, 256, 512):
        raise RuntimeError(f'Unsupported initial-flash target: device={device:03X}, Flash={capacity} KiB')
    if capacity != 128:
        return  # This preparation is specific to the verified 128 KiB G474 geometry.
    first = read(0x08000000, 65536, 'bank1_before.bin')
    second = read(0x08040000 if option & DBANK else 0x08010000,
                  65536, 'bank2_before.bin')
    blank = first == b'\xff' * 65536 and second == b'\xff' * 65536
    if not blank:
        if option & DBANK:
            raise RuntimeError('128 KiB dual-bank Flash contains data; bank conversion refused. Keep backups.')
        return
    expected = (option & ~(DBANK | NSWBOOT0)) | NBOOT0
    if expected == option:
        return
    if option & 0xFF != 0xAA:
        raise RuntimeError('Initial board preparation requires RDP level 0 (0xAA).')
    run('-ob', 'DBANK=0', 'nSWBOOT0=0', 'nBOOT0=1')
    actual = struct.unpack_from('<I', read(OPTR, 96, 'option_registers_after.bin'))[0]
    if actual != expected:
        raise RuntimeError(f'Option verification failed: expected {expected:08X}, got {actual:08X}')
    print('Blank 128 KiB board prepared: DBANK=0, nSWBOOT0=0, nBOOT0=1')
