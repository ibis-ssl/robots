"""Read-only COM port smoke test for the Atlas single-channel 4way adapter."""

import argparse, binascii, serial, time


def exchange(port, op, address=0, param=0, corrupt=False, *, verbose=True):
    body = bytes((47, op, address >> 8, address & 255, 1, param))
    start = time.monotonic()
    port.write(body + (binascii.crc_hqx(body, 0) ^ int(corrupt)).to_bytes(2, "big"))
    header = port.read(5)
    if len(header) != 5 or header[:4] != b"." + body[1:4]:
        raise RuntimeError(f"Unexpected response to {op:02X}: {header!r}")
    n = header[4] or 256
    data = port.read(n + 3)
    if len(data) != n + 3 or binascii.crc_hqx(header + data, 0):
        raise RuntimeError("4way CRC or length")
    if verbose:
        print(
            f"{op:02X} {address:04X} ACK={data[-3]:02X} {n:3d} B {(time.monotonic() - start) * 1000:6.1f} ms",
            data[:-3] if n < 24 else "CRC OK",
        )
    if data[-3] != (3 if corrupt else 0):
        raise RuntimeError(f"4way {op:02X}: ACK={data[-3]:02X}")
    return data[:-3]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", required=True)
    args = p.parse_args()
    with serial.Serial(args.port, 38400, timeout=0.7) as port:
        port.reset_input_buffer()
        port.write(b"$M<\0\1\1")
        if port.read(9) != b"$M>\3\1\0\1\x28\x2b":
            raise RuntimeError("MSP handshake")
        print("MSP OK")
        exchange(port, 0x31, corrupt=True)
        for op in (0x31, 0x32, 0x33, 0x37, 0x30):
            exchange(port, op)
        for _ in range(3):
            if len(exchange(port, 0x3A, 0x7C00)) != 256:
                raise RuntimeError("Page length")
        exchange(port, 0x34)
