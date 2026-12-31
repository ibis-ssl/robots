import os
import re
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
(folder / "wifi.pair").write_bytes(data)
(folder / "address.txt").write_text(addr)
print("Paired", addr)
