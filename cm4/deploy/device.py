"""SBCの個体設定と配線を照合し、機体ごとのsystemd設定を生成する。"""
import argparse
import json
from pathlib import Path
import re
from string import Template
import subprocess

if __package__:
    from . import atlas_wifi
else:
    import atlas_wifi

HERE = Path(__file__).resolve().parent
DEVICE = Path("/etc/ibis-robot/device.json")
TARGET = "atlas-spi.service"
API = "control_server.service"
WIFI = "orion-wifi-no-bgscan.service"
ATLAS_WIFI = "atlas-wifi.service"


def resolve(device):
    if not isinstance(device, dict) or set(device) - {"machine_no", "profile", "serial", "interface"}:
        raise ValueError("個体設定のキーが不正です")
    number = device.get("machine_no")
    name = device.get("profile")
    if type(number) is not int or not 0 <= number <= 10:
        raise ValueError("制御対象の機体番号は0～10です")
    if not isinstance(name, str) or not re.fullmatch("[a-z0-9-]+", name):
        raise ValueError("構成名が不正です")
    path = HERE / "profiles" / (name + ".json")
    if not path.is_file():
        raise ValueError("未知の構成です")
    cfg = json.loads(path.read_text(encoding="utf-8"))
    if not cfg["enabled"]:
        raise ValueError("実機確認前の構成は使用できません")
    if name not in ("orion-cm4", "atlas-cubie-a7z"):
        raise ValueError("未対応の構成です")
    if cfg["machine"] == "atlas" and "serial" in device:
        raise ValueError("AtlasのMain接続はSPI2専用です")
    cfg.update(device)
    if cfg["machine"] == "orion" and not re.fullmatch(r"/dev/[A-Za-z0-9_-]+", cfg["serial"]):
        raise ValueError("UARTの指定が不正です")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,15}", cfg["interface"]):
        raise ValueError("NICの指定が不正です")
    return cfg


def checked(profile=None, number=None):
    cfg = resolve(json.loads(DEVICE.read_text(encoding="utf-8")))
    if profile is not None and (profile, number) != (cfg["profile"], cfg["machine_no"]):
        raise ValueError("個体設定と指定された構成・番号が一致しません")
    model = Path("/proc/device-tree/model").read_text().rstrip("\0\n")
    if not (model == cfg["board"] or model.startswith(cfg["board"] + " Rev ")):
        raise ValueError("SBC不一致: " + model)
    port = "/dev/spidev2.0" if cfg["machine"] == "atlas" else cfg["serial"]
    if not Path(port).is_char_device():
        raise ValueError("接続先がありません " + port)
    if cfg["machine"] == "atlas":
        # 起動後にインターフェイス名を固定しない。個体設定は内蔵側の名前を保持する。
        names = atlas_wifi.owners(f"192.168.20.{100 + cfg['machine_no']}")
        if len(names) != 1 or (names[0] != cfg["interface"] and not atlas_wifi.is_tx20u(names[0])):
            raise ValueError("機体IPの所有者が内蔵またはTX20Uの1台に一致しません")
        cfg["interface"] = names[0]
        return cfg
    addresses = json.loads(subprocess.check_output(["ip", "-j", "-4", "addr", "show", "dev", cfg["interface"]]))
    ips = [info["local"] for row in addresses for info in row["addr_info"]]
    if not ips or ips[0] != "192.168.20." + str(100 + cfg["machine_no"]):
        raise ValueError("機体番号とNICのIPv4が一致しません")
    return cfg


def render(cfg, user, home, root):
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]*", user) or not all(
        re.fullmatch(r"/[a-zA-Z0-9_./-]+", s) for s in (home, root)
    ):
        raise ValueError("ユーザー名または設置先が不正です")
    number = cfg["machine_no"]

    def unit(name, **extra):
        text = (HERE / "systemd" / name).read_text(encoding="utf-8")
        return Template(text).substitute(cfg, user=user, home=home, root=root, number=number, **extra)

    if cfg["startup"] == "api":
        return {API: unit(API), WIFI: unit(WIFI)}
    return {TARGET: unit(TARGET), ATLAS_WIFI: unit(ATLAS_WIFI)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "register"))
    parser.add_argument("profile", nargs="?")
    parser.add_argument("number", type=int, nargs="?")
    args = parser.parse_args()
    if (args.profile is None) != (args.number is None):
        parser.error("構成名と機体番号を組で指定してください")
    if args.action == "register":
        data = {"profile": args.profile, "machine_no": args.number}
        resolve(data)
        DEVICE.parent.mkdir(parents=True, exist_ok=True)
        with DEVICE.open("x", encoding="utf-8") as f:
            json.dump(data, f)
            f.write("\n")
        try:
            checked()
        except Exception:
            DEVICE.unlink()
            raise
    print(checked(args.profile, args.number)["startup"])
