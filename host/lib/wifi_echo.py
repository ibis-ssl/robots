"""機体側のUDP往復試験。PCからSSHの標準入力で実行し、常駐・ファイル保存はしない。"""
import json
import os
import socket
import struct
import subprocess
import sys
import time

PORT = 40087
PACKET = struct.Struct("!16sI108x")
END = 0xFFFFFFFF
WARMUP = 2


def interface(address):
    links = json.loads(subprocess.check_output(["ip", "-j", "-4", "addr", "show"], timeout=3))
    names = [link["ifname"] for link in links
             if any(info["local"] == address for info in link["addr_info"])]
    if len(names) != 1:
        raise RuntimeError("機体IPの所有者を特定できません")
    return names[0]


def timestamp_option(sock):
    """検証できるLinuxの64ビットABIだけで受信時刻を取得する。"""
    if sys.platform != "linux" or struct.calcsize("@l") != 8 or os.uname().machine not in ("aarch64", "x86_64"):
        return None
    # Linux asm-generic/socket.h。Pythonの版によっては定数が公開されていない。
    option = getattr(socket, "SO_TIMESTAMPNS", 35)
    try:
        sock.setsockopt(socket.SOL_SOCKET, option, 1)
    except OSError:
        return None
    return option


def kernel_ns(control, option):
    for level, kind, data in control:
        if level == socket.SOL_SOCKET and kind == option and len(data) == 16:
            sec, ns = struct.unpack("=qq", data)
            if 0 <= ns < 1_000_000_000:
                return sec * 1_000_000_000 + ns
    return None


def serve(address, peer, port, token, rate, seconds):
    # 転送・踏み台経由や別の機体への誤送信を防ぐ。制御や購読のポートは開かない。
    client, _, local, _ = os.environ["SSH_CONNECTION"].split()
    if (local, client) != (address, peer) or not 1024 <= port <= 65535:
        raise RuntimeError("SSHとUDPの経路が一致しません")
    if not 1 <= seconds <= 600 or rate not in (100, 125, 250) or len(token) != 16:
        raise ValueError("試験条件が不正です")
    count = rate * (seconds + WARMUP)
    name = interface(address)
    # 受信中のコンテナ拡張を避け、終了後に送信用の辞書を組み立てる。
    rx = [None] * count
    tx = [None] * count
    duplicates = [0] * count
    kernel = [None] * count
    realtime = [None] * count
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, name.encode() + b"\0")
        sock.bind((local, PORT))
        sock.settimeout(4)
        option = timestamp_option(sock)
        print(json.dumps({"interface": name, "address": local, "sbc_timestampns": option is not None}), flush=True)
        deadline = time.monotonic() + seconds + WARMUP + 8
        while time.monotonic() < deadline:
            try:
                if option is None:
                    packet, source = sock.recvfrom(PACKET.size + 1)
                else:
                    packet, control, _, source = sock.recvmsg(PACKET.size + 1, socket.CMSG_SPACE(16))
            except socket.timeout:
                # 終了通知の欠損時も記録を返す。途中で受信を切り上げない。
                continue
            received = time.monotonic_ns()
            wall_time = time.time_ns() if option is not None else None
            if source != (peer, port) or len(packet) != PACKET.size:
                continue
            _, seq = PACKET.unpack(packet)
            if packet != PACKET.pack(token, seq):
                continue
            if seq == END:
                break
            if seq >= count:
                continue
            if rx[seq] is not None:
                duplicates[seq] += 1
                continue
            sock.sendto(packet, source)
            tx[seq] = time.monotonic_ns()
            rx[seq] = received
            if option is not None:
                kernel[seq] = kernel_ns(control, option)
                realtime[seq] = wall_time
    # 測定中のSSH通信を抑えるため、連番ごとの受信時刻・返信時刻・重複数を最後に返す。
    records = {i: (r, tx[i], duplicates[i], kernel[i], realtime[i])
               for i, r in enumerate(rx) if r is not None}
    print(json.dumps(records, separators=(",", ":")))


if __name__ == "__main__":
    target, host, source_port, nonce, hz, duration = sys.argv[1:]
    serve(target, host, int(source_port), bytes.fromhex(nonce), int(hz), int(duration))
