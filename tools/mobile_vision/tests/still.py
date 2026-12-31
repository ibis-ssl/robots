"""Capture one full-resolution reference photo on an idle USB phone."""

import argparse
import io
import subprocess
import time
from pathlib import Path

from PIL import Image

APP = "local.ssl.home"


def adb(*args):
    return subprocess.check_output(["adb", *args], timeout=15)


def private(*args):
    return adb("shell", "run-as", APP, *args)


def capture(path):
    if path.exists():
        raise FileExistsError(path)
    request, photo = "files/still.request", "files/still.jpg"
    if b"localabstract:p20ssl" in adb("reverse", "--list"):
        raise RuntimeError("Close the viewer before capturing")
    private("mkdir", "-p", "files")
    if {b"still.jpg", b"still.request"}.intersection(private("ls", "files").split()):
        raise RuntimeError("A calibration capture is already pending on this phone")
    private("touch", request)
    try:
        adb("shell", "am", "start", "-W", "-n", APP + "/.Main")
        for _ in range(30):
            time.sleep(0.4)
            if b"still.jpg" not in private("ls", "files").split():
                continue
            data = adb("exec-out", "run-as", APP, "cat", photo)
            if not data.endswith(b"\xff\xd9"):
                continue
            with Image.open(io.BytesIO(data)) as image:
                image.load()
                print(image.size, path)
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("xb") as f:
                f.write(data)
            private("rm", photo)
            return
        raise TimeoutError("Check the app version and camera availability")
    finally:
        private("rm", "-f", request)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    capture(parser.parse_args().path)
