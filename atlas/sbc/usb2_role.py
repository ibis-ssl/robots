#!/usr/bin/python3
"""Atlas A7Zの起動時、機体だけがMainを給電する構成でUSB0の役割を選ぶ。

USB給電はA7Z単体に限定し、二重給電や通電中の給電元変更は禁止。
VBUS自体の向きは読めない。判定不能時にはDeviceのままにする。
"""
import argparse
import json
import os
from pathlib import Path
import socket
import struct
import sys
import time

PORT = Path("/sys/devices/platform/soc@3000000/10.usbc0")
UDC = Path("/sys/class/udc/4100000.udc-controller")
GROUP = Path("/sys/fs/cgroup/system.slice/atlas-spi.service/cgroup.procs")
BRIDGE = "robot_feedback.out"
SUBSCRIBE = ("127.0.0.1", 12360)
WAIT = 15.0
MAX_GAP = 0.05


def crc8(data):
    value = 0
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = ((value << 1) ^ (7 if value & 128 else 0)) & 255
    return value


def subscription(ttl):
    body = bytes((1, ttl, 0))
    return b"\xab\x5b" + bytes((crc8(body),)) + body


def device_idle():
    # usb_host/device/otg は読み出し自体が操作。状態は otg_role だけで確認。
    return (PORT.joinpath("otg_role").read_text().strip() == "usb_device"
            and UDC.joinpath("state").read_text().strip() == "not attached"
            and not UDC.joinpath("function").read_text().strip()
            and not any(Path("/sys/kernel/config/usb_gadget").iterdir()))


def supported():
    config = json.loads(Path("/etc/ibis-robot/device.json").read_text())
    return (config.get("profile") == "atlas-cubie-a7z"
            and Path("/proc/device-tree/model").read_bytes().rstrip(b"\0") == b"Radxa Cubie A7Z"
            and os.uname().release == "6.6.98-8-aw2511"
            and PORT.joinpath("of_node/usb_port_type").read_bytes() == bytes(4)
            and PORT.joinpath("of_node/compatible").read_bytes() == b"allwinner,sunxi-otg-manager\0")


def sender():
    """SPI2を所有する中継の購読受付と返信ソケットを同じPIDで照合する。"""
    ports = {}
    for line in Path("/proc/net/udp").read_text().splitlines()[1:]:
        fields = line.split()
        address, port = fields[1].split(":")
        if address == "00000000":
            ports["socket:[" + fields[9] + "]"] = int(port, 16)
    for pid in GROUP.read_text().split():
        proc = Path("/proc") / pid
        try:
            if Path(os.readlink(proc / "exe")).name != BRIDGE:
                continue
            fds = {os.readlink(entry) for entry in (proc / "fd").iterdir()}
        except FileNotFoundError:
            continue
        owned = {ports[fd] for fd in fds if fd in ports}
        if "/dev/spidev2.0" in fds and SUBSCRIBE[1] in owned and len(owned) == 2:
            return pid, ("127.0.0.1", (owned - {SUBSCRIBE[1]}).pop())
    return None


class Evidence:
    """単発、同じ帰還の繰り返し、通信断前の結果は採用しない。"""
    def __init__(self):
        self.count = 0
        self.last = self.start = 0.0
        self.seq = 0

    def push(self, frame, now):
        if (len(frame) != 128 or frame[:2] != b"\xab\xeb"
                or crc8(frame[3:]) != frame[2]):
            self.count = 0
            return False
        volts = struct.unpack_from("<f", frame, 24)[0]
        if not 18.0 <= volts <= 26.0:
            self.count = 0
            return False
        seq = frame[4]
        if not self.count or now - self.last > MAX_GAP or not 1 <= (seq - self.seq) % 256 <= 32:
            self.count = 0
            self.start = now
        self.last, self.seq = now, seq
        self.count += 1
        return self.count >= 64 and now - self.start >= 0.5


def observe():
    # 購読だけを行い、指令やSPI転送は発行しない。中継の起動待ちも有限。
    end = time.monotonic() + WAIT
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.1)
        while time.monotonic() < end:
            try:
                owner = sender()
            except FileNotFoundError:
                owner = None
            if not owner:
                time.sleep(0.25)
                continue
            evidence = Evidence()
            sock.sendto(subscription(2), SUBSCRIBE)
            try:
                until = min(time.monotonic() + 1.5, end)
                while time.monotonic() < until:
                    try:
                        data, peer = sock.recvfrom(2048)
                    except socket.timeout:
                        continue
                    if peer == owner[1] and evidence.push(data, time.monotonic()):
                        return owner, evidence.last, evidence.count, struct.unpack_from("<f", data, 24)[0]
            finally:
                sock.sendto(subscription(0), SUBSCRIBE)
    return None


def choose(apply):
    if not supported():
        return "対象外の機種・カーネル・起動設定。変更なし"
    if not device_idle():
        return "USBが使用中またはDevice以外。変更なし"
    result = observe()
    if result is None:
        return "機体給電を確認できず。変更なし"
    owner, last, count, voltage = result
    if sender() != owner or not device_idle() or time.monotonic() - last > MAX_GAP:
        return "中継・USBの状態変化または帰還失効。変更なし"
    detail = f"Main帰還 {count}件、{voltage:.2f} V"
    if not apply:
        return detail + "。Host候補（確認のみ）"
    # 読み出しは1回のみ。固定Device起動のsunxi_usbcでusb_otgを呼ばない。
    with (PORT / "usb_host").open("rb", buffering=0) as command:
        command.read(256)
    if PORT.joinpath("otg_role").read_text().strip() != "usb_host":
        raise RuntimeError("Host切り替えを確認できません。再試行なし")
    return detail + "。usb_hostを確認"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="条件を満たせばHostへ変更")
    try:
        print(choose(parser.parse_args().apply))
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(f"USB 2.0の判定を中止。再試行なし。{exc}")
