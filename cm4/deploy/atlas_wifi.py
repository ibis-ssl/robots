#!/usr/bin/python3
"""Atlas A7Zの起動時だけTX20Uを優先する。保存済みの内蔵用設定は変更しない。"""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import time

NET = Path("/sys/class/net")
RTL_PROC = Path("/proc/net/rtl8852bu")
DEVICE = Path("/etc/ibis-robot/device.json")
ERRORS = (OSError, ValueError, subprocess.SubprocessError, RuntimeError)


def is_tx20u(name):
    """USBのバス番号、認識順、udevによる改名に依存しない。"""
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,15}", name, re.ASCII):
        return False
    try:
        alias = (NET / name / "device/modalias").read_text().strip()
        return alias.upper().startswith("USB:V35BCP0108D") and (NET / name / "phy80211").exists()
    except OSError:
        return False


def owners(address):
    data = subprocess.check_output(["ip", "-j", "-4", "addr", "show"], timeout=2)
    return [row["ifname"] for row in json.loads(data)
            for a in row["addr_info"] if a["local"] == address]


def nm(*args, wait=2):
    # 鍵はNetworkManagerに任せ、出力や引数に含めない。
    return subprocess.check_output(
        ["nmcli", "--wait", str(wait), "--escape", "no", *args],
        text=True, timeout=wait + 2, stderr=subprocess.PIPE).strip()


def find_usb(onboard):
    # 外付けがUSB 2.0のストレージから無線に切り替わるまでの猶予。
    until = max(15.0, time.monotonic() + 2)
    while time.monotonic() < until:
        found = sorted(p.name for p in NET.iterdir() if p.name != onboard and is_tx20u(p.name))
        for name in found:
            try:
                if nm("-g", "GENERAL.STATE", "dev", "show", name).split(" ")[0] == "30":
                    return name
            except subprocess.CalledProcessError:
                pass
        time.sleep(0.4)
    return None


def profile(onboard, address):
    # その機体の固定IPを持つ、自動接続可能な内蔵用プロファイルだけを使用する。
    matches = []
    for line in nm("-g", "UUID,TYPE", "con", "show").splitlines():
        uid, _, kind = line.partition(":")
        if kind != "802-11-wireless":
            continue
        fields = nm("-g", "connection.interface-name,connection.autoconnect,"
                    "802-11-wireless.mac-address,ipv4.method,ipv4.addresses",
                    "con", "show", "uuid", uid).splitlines()
        if fields == [onboard, "yes", "", "manual", address + "/24"]:
            matches.append(uid)
    if len(matches) != 1:
        raise RuntimeError("機体の内蔵用接続を一つに特定できません")
    return matches[0]


def activate(uid, name):
    # 同じUUIDを使用する。変更はNetworkManagerのメモリー内だけ。
    nm("con", "modify", "--temporary", "uuid", uid, "connection.interface-name", name)
    nm("con", "up", "uuid", uid, "ifname", name, wait=12)


def announce(name, address):
    # IPが同じでMACが変わるため、同一LANの近隣キャッシュを更新する。
    subprocess.run(["arping", "-q", "-U", "-I", name, "-c", "2", "-w", "2", address],
                   check=True, timeout=4)


def shorten_usb_rx_wait(usb):
    """検証したTX20Uの受信集約だけを短縮する。接続の成否は別途確認する。"""
    try:
        dev = NET / usb / "device"
        module = dev / "driver/module"
        if (platform.release() != "6.6.98-8-aw2511" or not is_tx20u(usb)
                or (dev / "modalias").read_text().strip() != "usb:v35BCp0108d0000dc00dsc00dp00icFFiscFFipFFin00"
                or (dev / "../speed").read_text().strip() != "480"
                or (module / "version").read_text().strip() != "v1.19.21-86-g85f01e54fa.20250826"
                or (module / "srcversion").read_text().strip() != "9DA0D3A3E330891F20638CF"):
            return "検証条件外のため変更なし"

        # rtl8852bu b6a299b の mac_reg_ax.h と _usb_8852b.c を参照。
        # read_reg のアドレスはドライバー内で共有される。アドレスを含めて照合する。
        proc = RTL_PROC / usb

        def read_rxagg():
            reg = proc / "read_reg"
            reg.write_text("8900 4\n")
            return reg.read_text().strip()

        expected = "reg_read32(0x8900)=0x80000104"
        before = read_rxagg()
        if before == expected:
            return "設定済み（1）"
        if before != "reg_read32(0x8900)=0x80002004":
            return "初期値不一致のため変更なし"
        # R_AX_RXAGG_0 の TIMEOUT_TH（bit 15..8）だけを32から1へ。
        # 集約の有効ビットとサイズは維持し、アドレスや値を外から受け取らない。
        (proc / "write_reg").write_text("8901 01 1\n")
        if read_rxagg() != expected:
            return "書き込み後の照合不一致。再試行なし"
        return "32 → 1、照合済み"
    except (OSError, ValueError) as error:
        return f"設定を確認できません（{type(error).__name__}）"


def verify_usb(usb, address, uid, before):
    if not is_tx20u(usb) or owners(address) != [usb]:
        raise RuntimeError("USB側に機体IPが一意に付きません")
    if nm("-g", "GENERAL.CON-UUID", "dev", "show", usb) != uid:
        raise RuntimeError("接続先が変わりました")
    group = "224.5.20." + address.split(".")[-1]
    route = json.loads(subprocess.check_output(
        ["ip", "-j", "route", "get", group, "from", address], timeout=2))
    if not route or route[0].get("dev") != usb:
        raise RuntimeError("診断マルチキャストの経路不一致")
    print(f"TX20U 受信集約の待ち設定　{shorten_usb_rx_wait(usb)}", flush=True)
    announce(usb, address)
    # ルーターがARPやICMPに応答しない閉域LANでも利用する。
    for _ in range(15):
        if ((NET / usb / "carrier").read_text().strip() == "1"
                and int((NET / usb / "statistics/rx_packets").read_text()) > before
                and owners(address) == [usb]):
            return
        time.sleep(0.2)
    raise RuntimeError("USBの受信を確認できません")


def select(onboard, address):
    usb = find_usb(onboard)
    if not usb:
        return f"USB無線なし、{onboard}を維持"
    uid = profile(onboard, address)
    active = nm("-g", "GENERAL.CON-UUID", "dev", "show", onboard)
    if active not in ("", "--", uid) or owners(address) not in ([], [onboard]):
        raise RuntimeError("機体IPまたは接続が競合しています")
    before = int((NET / usb / "statistics/rx_packets").read_text())
    try:
        # 起動中の自動再接続を抑え、旧アドレスが外れた後でのみUSBへ移す。
        nm("dev", "set", onboard, "autoconnect", "no")
        if nm("-g", "GENERAL.CON-UUID", "dev", "show", onboard) == uid:
            nm("dev", "disconnect", onboard, wait=5)
        if owners(address) or not is_tx20u(usb):
            raise RuntimeError("切替前に接続状態が変わりました")
        activate(uid, usb)
        verify_usb(usb, address, uid, before)
        return f"USB {usb} に {address} を設定、受信と経路を確認"
    except ERRORS as error:
        print(f"USB接続を中止し内蔵へ復帰。{error}", flush=True)
        # 失敗時の遅延した再接続も止めてから元のNICへ戻す。
        try:
            nm("con", "down", "uuid", uid, wait=5)
        except ERRORS:
            pass
        nm("con", "modify", "--temporary", "uuid", uid, "connection.interface-name", onboard)
        if owners(address) not in ([], [onboard]):
            raise RuntimeError("固定IPが残っているため二重割当を中止")
        nm("dev", "set", onboard, "autoconnect", "yes")
        nm("con", "up", "uuid", uid, "ifname", onboard, wait=12)
        if owners(address) != [onboard]:
            raise RuntimeError("内蔵の機体IPを確認できません")
        announce(onboard, address)
        return f"内蔵 {onboard} に {address} を復元"


def main():
    os.environ["LC_ALL"] = "C"
    device = json.loads(DEVICE.read_text())
    number = device.get("machine_no")
    onboard = device.get("interface", "wlan0")
    if (device.get("profile") != "atlas-cubie-a7z"
            or Path("/proc/device-tree/model").read_bytes().rstrip(b"\0") != b"Radxa Cubie A7Z"
            or type(number) is not int or not 0 <= number <= 10
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,15}", onboard)):
        raise RuntimeError("機種・機体設定が不一致")
    if not Path("/usr/bin/arping").is_file():
        raise RuntimeError("iputils-arping がありません。内蔵を維持")
    print(select(onboard, f"192.168.20.{100 + number}"), flush=True)


if __name__ == "__main__":
    main()
