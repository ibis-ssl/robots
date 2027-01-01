import hashlib
import hmac
import os
import socket
import ssl
import time
from pathlib import Path

# Preserve existing USB-pinned pairings in place, without copying credentials.
base = Path(os.environ["LOCALAPPDATA"])
folder = base / "MobileVision"
if not (folder / "wifi.pair").exists() and (base / "HomeSSL" / "wifi.pair").is_file():
    folder = base / "HomeSSL"


def address():
    return (folder / "address.txt").read_text().strip()


class Wireless:
    def __init__(self):
        self.error = None
        self.peer = address()
        self.auth = (folder / "wifi.pair").read_bytes()
        if len(self.auth) != 64:
            raise ValueError("Pair device over USB first")
        self.certificate = self.auth[:32]
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.ctx.check_hostname = False
        self.ctx.verify_mode = (
            ssl.CERT_NONE
        )  # authenticate by USB-pinned certificate before sending anything

    def connect(self):
        sock = socket.create_connection((self.peer, 19540), timeout=3)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock = self.ctx.wrap_socket(sock)
            if not hmac.compare_digest(
                hashlib.sha256(sock.getpeercert(True)).digest(), self.certificate
            ):
                raise ValueError("Phone certificate changed")
            sock.sendall(self.auth[32:])
            self.error = None
            return sock
        except Exception:
            sock.close()
            raise

    def accept(self):
        while True:
            try:
                return self.connect(), self.peer
            except (OSError, ValueError) as exc:
                self.error = (
                    "Certificate changed: pair via USB"
                    if isinstance(exc, ValueError)
                    else "Check phone Wi-Fi, app and IP"
                )
                time.sleep(0.6)


if __name__ == "__main__":
    with Wireless().connect() as c:
        print(c.getsockname(), c.getpeername(), c.version(), len(c.recv(2048)))
