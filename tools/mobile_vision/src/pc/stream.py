"""Read the Android Link stream over ADB or paired Wi-Fi and forward detections."""

import socket
import struct
import subprocess
import threading
import time

import calibration
from delivery import CONTROL, DRAIN, FLAGS, MEASURE, Delivery
from google.protobuf.message import DecodeError
from protocol import Packet

usb_device = None


def adb(*args):
    try:
        return subprocess.run(
            ["adb", *(["-s", usb_device] if usb_device else []), *args],
            check=False,
            capture_output=True,
            creationflags=0x8000000,
            timeout=6,
        ).returncode
    except (OSError, subprocess.TimeoutExpired):
        return 1


def restore_usb():
    global usb_device
    if not usb_device:
        try:
            device = subprocess.check_output(
                ["adb", "get-serialno"],
                text=True,
                stderr=subprocess.DEVNULL,
                creationflags=0x8000000,
                timeout=5,
            ).strip()
        except (OSError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
            return False
        if not device or device == "unknown":
            return False
        usb_device = device
    return not adb("reverse", "localabstract:p20ssl", "tcp:19540")


def launch(mode):
    if not restore_usb():
        return False
    # An already running phone retries its socket every 500 ms. Let it reattach
    # instead of killing the camera process during an active capture.
    for _ in range(12):
        if active or capture_mode == 255:
            return True
        time.sleep(0.05)
    args = (
        ["local.ssl.home/.Main"]
        if mode == 30
        else ["local.ssl.home/.Fast", "--ei", "fps", str(mode)]
    )
    return not adb("shell", "am", "start", "-n", *args)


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


# Direct users of packets() keep the original framing unless they opt in.
delivery_mode = None
delivery_status = None
draining = False
HEARTBEAT = 1 << 18
send_lock = threading.Lock()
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
    send_control()


def drain():
    global draining
    with send_lock:
        if not active or not delivery_status or delivery_status.mode != MEASURE:
            return False
        try:
            draining = True
            active.sendall(DRAIN)
            return True
        except OSError:
            return False


def send_control():
    with send_lock:
        conn = active
        if not conn or draining:
            return
        try:
            conn.sendall(
                struct.pack(
                    ">I",
                    selected
                    | HEARTBEAT
                    | FLAGS[delivery_mode]
                    | (131072 if use_vp else 0)
                    | (65536 if preview else 0)
                    | (capture_mode << 20),
                )
            )
        except OSError:
            pass


calibrated = False
calibration_error = False


def filter_packet(p, mapping=None, *, all_sent=False):
    robots = p.detection.robots_yellow
    for k in reversed(range(len(robots))):
        if robots[k].robot_id >= 16 or (
            not all_sent and not selected & (1 << robots[k].robot_id)
        ):
            del robots[k]
        elif mapping:
            mapping.apply(robots[k])
    return p.detection


def plain_packet(b):
    # Android writes source first for VP, then detection field 1.
    # Vision.packet is capped at 1024 bytes (at most two length bytes).
    offset = 2 if b[0] == 24 else 0
    if len(b) < offset + 2:
        return None
    if b[offset] != 10:
        raise ValueError()
    if b[offset + 1] >= 128:
        if len(b) < offset + 3:
            return None
        if b[offset + 2] >= 128:
            raise ValueError("Oversized detection")
        end = offset + 3 + (b[offset + 1] & 127) + 128 * b[offset + 2]
    else:
        end = offset + b[offset + 1] + 2
    if end > 1024:
        raise ValueError("Oversized detection")
    if len(b) < end:
        return None
    return b[:end], b[end:]


def packets(s, forward=True):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
        yield from _receive(s, udp if forward else None)


def _receive(s, udp):
    global \
        active, \
        image_frame, \
        actual_engine, \
        calibrated, \
        calibration_error, \
        delivery_status
    while not draining:
        conn, _ = s.accept()
        with conn:
            conn.settimeout(4)
            b = b""
            mode = capture_mode
            identity = getattr(s, "certificate", None)
            if not isinstance(identity, bytes):
                identity = (usb_device or "").encode()
            try:
                mapping = calibration.load(identity, mode)
            except (OSError, KeyError, TypeError, ValueError, ArithmeticError):
                calibration_error = True
                time.sleep(0.5)
                continue
            calibration_error = False
            calibrated = mapping is not None
            link = Delivery(delivery_mode) if delivery_mode else None
            delivery_status = link
            active = conn
            send_control()
            next_update = time.monotonic() + 2
            try:
                if link:
                    with send_lock:
                        link.request(conn)
                while True:
                    block = conn.recv(65536)
                    arrived = time.perf_counter_ns()
                    if not block:
                        break
                    if mode != capture_mode:
                        # Ignore packets in flight until the new activity reconnects.
                        continue
                    if time.monotonic() >= next_update:
                        send_control()
                        next_update = time.monotonic() + 2
                    b += block
                    while len(b) >= 2 and mode == capture_mode:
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
                        if link and b[:2] == b"\x04\x00" and draining:
                            link.complete = True
                            return
                        pair = link.unpack(b, arrived) if link else plain_packet(b)
                        if not pair:
                            break
                        raw, b = pair
                        t = arrived / 1e9
                        if link and not draining:
                            with send_lock:
                                if not draining:
                                    link.request(conn)
                        p = Packet.FromString(raw)
                        if not p.IsInitialized():
                            raise ValueError()
                        actual_engine = (
                            (1 if p.source == 3 else 2) if raw[0] == 24 else 0
                        )
                        # Save every received detection before applying a changed PC selection.
                        if link and link.mode == MEASURE:
                            d = filter_packet(p, mapping, all_sent=True)
                            link.record(d, p.SerializeToString())
                            mapping_for_output = None
                        else:
                            mapping_for_output = mapping
                        if actual_engine != int(use_vp):
                            continue
                        d = filter_packet(p, mapping_for_output)
                        encoded = p.SerializeToString()
                        if link and link.mode == CONTROL:
                            link.record(d, encoded)
                            if not link.fresh(time.perf_counter_ns()):
                                link.rejected += 1
                                continue
                        if udp is not None:
                            try:
                                udp.sendto(encoded, ("127.0.0.1", 10006))
                            except OSError:
                                if not link:
                                    raise
                                link.udp_errors += 1
                        yield t, d
            except (OSError, ValueError, DecodeError) as exc:
                if link:
                    link.error = str(exc)
            finally:
                active = None
                if link:
                    try:
                        link.close()
                    except OSError as exc:
                        link.error = str(exc)
                calibrated = False
                image_frame = None
                actual_engine = -1
