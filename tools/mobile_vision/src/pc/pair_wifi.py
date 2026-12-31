import datetime
import os
import re
import shutil
import subprocess
from pathlib import Path

folder = Path(os.environ["LOCALAPPDATA"]) / "HomeSSL"
folder.mkdir(exist_ok=True)
data = subprocess.check_output(
    ["adb", "exec-out", "run-as", "local.ssl.home", "cat", "files/wifi.pair"]
)
if len(data) != 64:
    raise RuntimeError("Start Home SSL WiFi on the paired phone first")
addr = re.search(
    r"inet ([0-9.]+)/",
    subprocess.check_output(
        ["adb", "shell", "ip", "-4", "addr", "show", "wlan0"], text=True
    ),
)
if not addr:
    raise SystemExit("Connect phone to Wi-Fi first")
addr = addr[1]
pair = folder / "wifi.pair"
address = folder / "address.txt"
if pair.exists() and pair.read_bytes() != data:
    backup = folder / datetime.datetime.now().strftime("backup-%Y%m%d-%H%M%S-%f")
    backup.mkdir()
    shutil.copy2(pair, backup)
    if address.exists():
        shutil.copy2(address, backup)
    print("Previous pairing saved in", backup)
for dest, value in ((pair, data), (address, addr.encode("ascii"))):
    temporary = dest.with_suffix(".tmp")
    temporary.write_bytes(value)
    temporary.replace(dest)
print("Paired", addr)
