#!/usr/bin/python3
"""Atlas A7ZのUSB0で、Device待機中のD+/D-からTX20Uの接続候補を検出する。

VBUSの向きは判別できない。給電は排他、変更は電源断中に限定する。
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import json
import mmap
import os
from pathlib import Path
import sys
import time

PORT = Path("/sys/devices/platform/soc@3000000/10.usbc0")
UDC = Path("/sys/class/udc/4100000.udc-controller")
NODE = UDC / "device/of_node"
CLOCKS = Path("/sys/kernel/debug/clk")
GADGETS = Path("/sys/kernel/config/usb_gadget")
CONTROLLERS = (Path("/sys/bus/platform/devices/4101000.ehci0-controller"),
               Path("/sys/bus/platform/devices/4101400.ohci0-controller"))
BASE = 0x04100000
SIZE = 4096
ISCR = 0x400
SAMPLES = 64
PERIOD = 0.005
MAX_GAP = 0.05
# 0番で測ったISCRの全ビットを照合。未確認の設定・状態では許可しない。
ATTACH = 0x4703F000


def supported():
    config = json.loads(Path("/etc/ibis-robot/device.json").read_text())
    return (config.get("profile") == "atlas-cubie-a7z"
            and Path("/proc/device-tree/model").read_bytes().rstrip(b"\0") == b"Radxa Cubie A7Z"
            and os.uname().release == "6.6.98-8-aw2511"
            and sys.byteorder == "little" and mmap.PAGESIZE == SIZE
            and PORT.joinpath("of_node/usb_port_type").read_bytes() == bytes(4)
            and PORT.joinpath("of_node/compatible").read_bytes() == b"allwinner,sunxi-otg-manager\0"
            and (NODE / "compatible").read_bytes() == b"allwinner,sunxi-udc\0"
            and (NODE / "reg").read_bytes()[:16] == BASE.to_bytes(8, "big") + SIZE.to_bytes(8, "big"))


def role():
    # usb_host/device/otg は読み出し自体が操作。状態は otg_role だけで確認。
    return (PORT / "otg_role").read_text().strip()


def device_idle():
    return (role() == "usb_device"
            and (UDC / "state").read_text().strip() == "not attached"
            and not (UDC / "function").read_text().strip()
            and not any(GADGETS.iterdir())
            and all(int((CLOCKS / ("usb0-" + name) / "clk_enable_count").read_text()) == value
                    for name, value in (("device", 1), ("ehci", 0), ("ohci", 0))))


@contextmanager
def status_register():
    # 対象UDCの1ページだけを読み取り専用でマップ。アドレスを外から受け取らない。
    fd = os.open("/dev/mem", os.O_RDONLY | os.O_SYNC)
    try:
        page = mmap.mmap(fd, SIZE, flags=mmap.MAP_SHARED, prot=mmap.PROT_READ, offset=BASE)
    finally:
        os.close(fd)
    with page, memoryview(page).cast("I") as words:
        yield lambda: words[ISCR // 4]


def lines(word):
    # この版のUSBC_GetStatus_DpとUSBC_GetStatus_Dmに対応。表記はD+、D-の順。
    return ("1" if word & (1 << 26) else "0") + ("1" if word & (1 << 27) else "0")


def observe():
    if not device_idle():
        return False, "Device待機条件外"
    counts = Counter()
    previous = None
    stable = True
    with status_register() as read:
        for i in range(SAMPLES):
            if i:
                time.sleep(PERIOD)
            if not device_idle():
                return False, "USBの状態変化"
            now = time.monotonic()
            if previous is not None and now - previous > MAX_GAP:
                return False, "サンプル途絶"
            previous = now
            word = read()
            stable &= word == ATTACH
            counts[lines(word)] += 1
    detail = "D+/D- " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
    return stable and device_idle() and time.monotonic() - previous <= MAX_GAP, detail + f" ISCR={word:08x}"


def enumerated():
    # 内蔵無線やUSB 3側、バス番号の変化と混同しない。USB0直結に限定。
    for controller in CONTROLLERS:
        for root in controller.iterdir():
            if not root.name.startswith("usb") or not root.name[3:].isdigit():
                continue
            child = root / (root.name[3:] + "-1")
            try:
                return ":".join((child / k).read_text().strip() for k in ("idVendor", "idProduct"))
            except FileNotFoundError:
                continue
    return None


def switch(target):
    if target not in ("usb_host", "usb_device"):
        raise ValueError("未対応のUSB操作")
    # 操作は一度だけ。USBコントローラー停止中はレジスターを読まない。
    with (PORT / target).open("rb", buffering=0) as command:
        command.read(256)
    if role() != target:
        raise RuntimeError(f"{target}を確認できません。再試行なし")


def choose(apply):
    if not supported():
        return "対象外の機種・カーネル・起動設定。変更なし"
    candidate, detail = observe()
    if not candidate:
        return detail + "。変更なし"
    if not apply:
        return detail + "。Host候補（確認のみ）"
    switch("usb_host")
    deadline = time.monotonic() + 4.0
    while True:
        ident = enumerated()
        if ident:
            return detail + f"。usb_host、USB0で{ident}を認識"
        if time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    if role() != "usb_host" or any(GADGETS.iterdir()):
        raise RuntimeError("確認中にUSBの状態が変化。操作中止")
    switch("usb_device")
    return detail + "。列挙なし、usb_deviceに復帰。再試行なし"


def main():
    import fcntl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="起動時の判定を適用する")
    apply = parser.parse_args().apply
    # 役割切替と手動の判定が重ならないよう、同じポートで排他する。
    fd = os.open(PORT, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if apply:
            # 0番は起動後約4秒でDevice初期化。初期化と周辺機器の起動を待つ。
            time.sleep(max(0, 8.0 - time.monotonic()))
        print(choose(apply))
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(f"USB 2.0の判定を中止。再試行なし。{exc}")
