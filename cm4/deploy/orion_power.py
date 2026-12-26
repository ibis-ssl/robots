"""Orion CM4の未使用機能を次回の起動から無効にする。"""
from pathlib import Path
import re
import subprocess
import tempfile

if __package__:
    from .device import HERE, checked
else:
    from device import HERE, checked


def configure(text):
    lines = text.replace("# Enable audio (loads snd_bcm2835)", "# Orion uses no audio").splitlines()
    section = "all"
    ethernet = "dtoverlay=orion-no-ethernet"
    missing = ["dtparam=audio=off", "dtparam=pcie=off", ethernet]
    for i, line in enumerate(lines):
        code = line.partition("#")[0].strip()
        if code.startswith("["):
            section = code.strip("[]").lower()
        if section not in ("all", "cm4"):
            continue
        if code.startswith("dtparam="):
            updated = re.sub(r"([=,])(audio|pcie)=[^,]+", r"\1\2=off", code)
            for key in ("audio", "pcie"):
                option = f"dtparam={key}=off"
                if option in missing and key + "=off" in updated[8:].split(","):
                    missing.remove(option)
        elif code.split(",")[0] in ("dtoverlay=vc4-kms-v3d", "dtoverlay=vc4-kms-v3d-pi4"):
            params = [p for p in code.split(",") if p.split("=")[0] not in ("audio", "noaudio")]
            updated = ",".join(params + ["noaudio"])
        else:
            if code == ethernet and ethernet in missing:
                missing.remove(ethernet)
            continue
        lines[i] = line.replace(code, updated, 1)
    if missing and "[cm4]" in lines:
        index = lines.index("[cm4]") + 1
        lines[index:index] = missing
    elif missing:
        lines.extend(["", "[cm4]", *missing, "[all]"])
    return "\n".join(lines) + "\n"


def replace_if_changed(path, data):
    if path.exists() and path.read_bytes() == data:
        return False
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        tmp = Path(directory) / path.name
        tmp.write_bytes(data)
        tmp.replace(path)
    return True


def apply(boot=Path("/boot/firmware"), pci=Path("/sys/bus/pci/devices")):
    cfg = checked()
    if cfg["profile"] != "orion-cm4" or cfg["interface"] != "wlan0":
        raise SystemExit("省電力設定の対象はwlan0を使うOrion CM4のみです")
    # BCM2711本体のルートブリッジだけなら外付け機器はない。
    if any(p.name != "0000:00:00.0" for p in pci.glob("*")):
        raise SystemExit("PCIデバイスがあるため、起動設定を変更しません")
    config = boot / "config.txt"
    original = config.read_bytes()
    updated = configure(original.decode()).encode()
    overlay = "orion-no-ethernet"
    blob = subprocess.check_output(["dtc", "-@", "-I", "dts", "-O", "dtb",
                                    str(HERE / (overlay + ".dts"))])
    backup = boot / "config.txt.pre-orion-power"
    if not backup.exists():
        replace_if_changed(backup, original)
    changed = replace_if_changed(boot / "overlays" / (overlay + ".dtbo"), blob)
    if replace_if_changed(config, updated) or changed:
        print("CM4の省電力設定を更新しました。機体を停止した状態で再起動してください。")
    else:
        print("CM4の省電力設定は変更ありません。")


if __name__ == "__main__":
    apply()
