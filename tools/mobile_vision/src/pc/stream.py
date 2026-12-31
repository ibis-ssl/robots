"""Read the Android Link stream over ADB or paired Wi-Fi and forward detections."""

import socket
import struct
import subprocess
import time

from google.protobuf.message import DecodeError
from protocol import Packet


def adb(*args):
    return subprocess.run(
        ["adb", *args], check=False, capture_output=True, creationflags=0x8000000
    ).returncode


def launch(mode):
    if adb("reverse", "localabstract:p20ssl", "tcp:19540"):
        return False
    args = (
        ["local.ssl.home/.Main"]
        if mode == 30
        else ["local.ssl.home/.Fast", "--ei", "fps", str(mode)]
    )
    return not adb("shell", "am", "start", "-S", "-n", *args)


def server():
    s = socket.socket()
    s.bind(("127.0.0.1", 19540))
    s.listen(2)
    return s


use_vp = False
actual_engine = -1


def set_engine(enabled):
    global use_vp, image_frame
    use_vp = bool(enabled)
    image_frame = None
    configure(selected, preview)


capture_mode = 0
selected = 65535
preview = False
active = None
image_frame = None


def configure(mask, video):
    global selected, preview, image_frame
    selected = mask
    preview = video
    if not video:
        image_frame = None
    conn = active
    if conn:
        try:
            conn.sendall(
                struct.pack(
                    ">I",
                    mask
                    | (131072 if use_vp else 0)
                    | (65536 if video else 0)
                    | (capture_mode << 20),
                )
            )
        except OSError:
            pass


def filter_packet(p):
    robots = p.detection.robots_yellow
    for k in reversed(range(len(robots))):
        if robots[k].robot_id >= 16 or not selected & (1 << robots[k].robot_id):
            del robots[k]
    return p.detection


def packets(s, forward=True):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        yield from _receive(s, udp if forward else None)


def _receive(s, udp):
    global active, image_frame, actual_engine
    while True:
        conn, _ = s.accept()
        with conn:
            conn.settimeout(4)
            b = b""
            active = conn
            configure(selected, preview)
            try:
                while True:
                    block = conn.recv(65536)
                    if not block:
                        break
                    b += block
                    while len(b) >= 2:
                        # JPEG side channel: zero, big-endian size, metadata size, packet, image.
                        if b[0] == 0:
                            if len(b) < 7:
                                break
                            end = 5 + int.from_bytes(b[1:5], "big")
                            if end < 7 or end > 2500000:
                                raise ValueError()
                            if len(b) < end:
                                break
                            if preview:
                                j = 7 + int.from_bytes(b[5:7], "big")
                                if j >= end:
                                    raise ValueError("Missing preview image")
                                meta = Packet.FromString(b[7:j])
                                if meta.IsInitialized() and meta.source == (
                                    3 if use_vp else 0
                                ):
                                    image_frame = (
                                        time.perf_counter(),
                                        filter_packet(meta),
                                        b[j:end],
                                    )
                            b = b[end:]
                            continue
                        # Android writes source first for VP, then detection field 1.
                        # Vision.packet is capped at 1024 bytes (at most two length bytes).
                        offset = 2 if b[0] == 24 else 0
                        if len(b) < offset + 2:
                            break
                        if b[offset] != 10:
                            raise ValueError()
                        if b[offset + 1] >= 128:
                            if len(b) < offset + 3:
                                break
                            if b[offset + 2] >= 128:
                                raise ValueError("Oversized detection")
                            end = (
                                offset + 3 + (b[offset + 1] & 127) + 128 * b[offset + 2]
                            )
                        else:
                            end = offset + b[offset + 1] + 2
                        if end > 1024:
                            raise ValueError("Oversized detection")
                        if len(b) < end:
                            break
                        raw, b = b[:end], b[end:]
                        t = time.perf_counter()
                        p = Packet.FromString(raw)
                        if not p.IsInitialized():
                            raise ValueError()
                        actual_engine = (1 if p.source == 3 else 2) if offset else 0
                        if actual_engine != int(use_vp):
                            continue
                        d = filter_packet(p)
                        if udp is not None:
                            udp.sendto(p.SerializeToString(), ("127.0.0.1", 10006))
                        yield t, d
            except (OSError, ValueError, DecodeError):
                pass
            finally:
                active = None
                image_frame = None
                actual_engine = -1
