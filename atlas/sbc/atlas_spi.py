#!/usr/bin/env python3
"""AtlasのUDPブリッジを専用ソケットで接続し、片側の停止時は両方を止める。"""
import argparse
import os
from pathlib import Path
import signal
import socket
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("number", type=int, choices=range(11))
    number = parser.parse_args().number
    base = Path(__file__).resolve().parents[2] / "cm4/bin"
    children = []
    rx, tx = socket.socketpair(type=socket.SOCK_SEQPACKET)
    with rx, tx:
        try:
            for sock, args in ((rx, ["robot_feedback.out", "-n", str(100 + number)]),
                               (tx, ["ai_cmd_v2.out", "--machine", "atlas", "--robot-id", str(number),
                                     "--multicast-if", f"192.168.20.{100 + number}"])):
                fd = sock.fileno()
                children.append(subprocess.Popen(
                    [base / args[0], *args[1:]], pass_fds=(fd,),
                    env=dict(os.environ, ATLAS_SPI_FD=str(fd))))
                sock.close()
            pid, status = os.wait()
            for child in children:
                if child.pid == pid:
                    child.returncode = os.waitstatus_to_exitcode(status)
            raise SystemExit(1)
        finally:
            for child in children:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()


def stop(*_):
    raise SystemExit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    main()
