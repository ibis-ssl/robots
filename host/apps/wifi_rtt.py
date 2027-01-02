"""機体指令を送らず、PCとSBCの間で128バイトUDPの往復と欠損を測る。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext, suppress
import csv
import json
from pathlib import Path
import re
import secrets
import socket
import statistics
import subprocess
import threading
import time

from host.lib import wifi_echo, wifi_scan
from host.lib.feedback.receiver import CM4_IP_OFFSET

PORT = wifi_echo.PORT
PACKET = wifi_echo.PACKET


def measure(sock, token, hz, count):
    sent = [None] * count
    replies = [None] * count
    duplicates = [0] * count
    stop = threading.Event()

    def receive():
        while not stop.is_set():
            try:
                data = sock.recv(PACKET.size + 1)
            except socket.timeout:
                continue
            now = time.perf_counter_ns()
            if len(data) != PACKET.size:
                continue
            _, seq = PACKET.unpack(data)
            if seq >= count or data != PACKET.pack(token, seq):
                continue
            if replies[seq] is None:
                replies[seq] = now
            else:
                duplicates[seq] += 1

    sock.settimeout(0.1)
    with ThreadPoolExecutor(max_workers=1) as pool:
        receiver = pool.submit(receive)
        try:
            period = 1_000_000_000 // hz
            deadline = time.perf_counter_ns()
            for seq in range(count):
                if receiver.done():
                    receiver.result()
                packet = PACKET.pack(token, seq)
                wait = deadline - time.perf_counter_ns()
                if wait > 0:
                    time.sleep(wait / 1e9)
                now = time.perf_counter_ns()
                sock.send(packet)
                sent[seq] = now
                deadline += period
                if now >= deadline:  # PCの処理が止まっても未送信分をまとめて流さない。
                    deadline = now + period
            time.sleep(1.1)
        finally:
            stop.set()
            # 中断時も同じ試験ソケットにだけ終了を通知する。届かない場合は機体側の期限で閉じる。
            with suppress(OSError):
                sock.send(PACKET.pack(token, wifi_echo.END))
        receiver.result()
    return sent, replies, duplicates


def probe(host, number, hz, seconds, pause_wifi_scan=False):
    address = f"192.168.20.{CM4_IP_OFFSET + number}"
    token = secrets.token_bytes(16)
    count = hz * (seconds + wifi_echo.WARMUP)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((address, PORT))  # 経路の照会のみ。機体側の準備完了まで送信しない。
        ip, port = sock.getsockname()
        cmd = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
               "-o", "StrictHostKeyChecking=yes", host, "python3", "-I", "-u", "-",
               address, ip, str(port), token.hex(), str(hz), str(seconds)]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as ssh:
            # 停止したSSHの読み取りにも上限を設ける。SBC側は独立した期限を持つ。
            timer = threading.Timer(seconds + 30, ssh.kill)
            timer.start()
            try:
                ssh.stdin.write(Path(wifi_echo.__file__).read_bytes())
                ssh.stdin.close()
                line = ssh.stdout.readline()
                if not line:
                    raise RuntimeError("SSH接続先、機体IP、受信ポートの使用状況を確認してください")
                ready = json.loads(line)
                if ready["address"] != address:
                    raise RuntimeError("機体IPが一致しません")
                print(f"{ip} → {address} ({ready['interface']})  {hz} Hz × {seconds}秒", flush=True)
                with wifi_scan.pause_scan(address) if pause_wifi_scan else nullcontext():
                    pc = measure(sock, token, hz, count)
                line = ssh.stdout.readline()
                if not line:
                    raise RuntimeError("機体側の記録を取得できませんでした")
                remote = json.loads(line)
                if ssh.wait(timeout=5):
                    raise RuntimeError("機体側の測定が完了しませんでした")
            finally:
                timer.cancel()
                if ssh.poll() is None:
                    ssh.kill()
    return ready, pc, {int(k): v for k, v in remote.items()}


def summarize(pc, board, skip):
    sent, replies, duplicates = pc
    if not board.keys() <= set(range(len(sent))):
        raise ValueError("機体側の連番が不正です")
    rtts = []
    diffs = []
    previous = None
    up = down = dup = 0
    for seq in range(skip, len(sent)):
        dup += duplicates[seq]
        if seq in board:
            dup += board[seq][2]
        if replies[seq] is None:
            if seq in board:
                down += 1
            else:
                up += 1
            previous = None
            continue
        if seq not in board or replies[seq] < sent[seq]:
            raise ValueError("両端の記録が一致しません")
        rtt = (replies[seq] - sent[seq]) / 1e6
        rtts.append(rtt)
        if previous is not None:
            diffs.append(abs(rtt - previous))
        previous = rtt
    n = len(sent) - skip
    arrivals = [t for t in replies[skip:] if t is not None]
    result = dict(sent=n, received=len(rtts), uplink_lost=up, downlink_lost=down,
                  loss_pct=100 * (up + down) / n, duplicates=dup, over8_ms=sum(t > 8 for t in rtts),
                  over20_ms=sum(t > 20 for t in rtts),
                  rx_inversions=sum(b < a for a, b in zip(arrivals, arrivals[1:])))
    if n > 1:
        result["max_tx_gap_ms"] = max(b - a for a, b in zip(sent[skip:], sent[skip+1:])) / 1e6
    if len(arrivals) > 1:
        arrivals.sort()
        result["max_rx_gap_ms"] = max(b - a for a, b in zip(arrivals, arrivals[1:])) / 1e6
    if rtts:
        q = statistics.quantiles(rtts, n=1000, method="inclusive") if len(rtts) > 1 else rtts * 999
        result.update(mean_ms=statistics.mean(rtts), p50_ms=q[499], p95_ms=q[949],
                      p99_ms=q[989], p999_ms=q[998], max_ms=max(rtts))
    if diffs:
        result["jitter_ms"] = statistics.mean(diffs)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh", required=True, help="SSH設定の接続先（例 atlas-00）")
    parser.add_argument("--machine-no", type=int, choices=range(11), required=True)
    parser.add_argument("--rate-hz", type=int, choices=(100, 125, 250), default=125)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--output", type=Path, required=True, help="新規ディレクトリ")
    parser.add_argument("--pause-wifi-scan", action="store_true",
                        help="Windowsの機体宛てWi-Fiで測定中だけ定期スキャンを抑制（PC全体のAP移動に影響）")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*", args.ssh) or not 1 <= args.seconds <= 600:
        parser.error("SSH接続先名と測定秒数（1〜600）を確認してください")
    args.output.mkdir(parents=True, exist_ok=False)
    ready, pc, board = probe(args.ssh, args.machine_no, args.rate_hz, args.seconds, args.pause_wifi_scan)
    skip = args.rate_hz * wifi_echo.WARMUP
    with (args.output / "packets.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(("seq", "warmup", "pc_tx_ns", "pc_rx_ns", "pc_duplicates",
                         "sbc_rx_ns", "sbc_tx_ns", "sbc_duplicates",
                         "sbc_kernel_realtime_ns", "sbc_rx_realtime_ns"))
        for i, row in enumerate(zip(*pc)):
            writer.writerow((i, int(i < skip), *row, *board.get(i, (None, None, 0, None, None))))
    result = {**ready, "rate_hz": args.rate_hz, "seconds": args.seconds,
              "pc_scan_pause_requested": args.pause_wifi_scan, **summarize(pc, board, skip)}
    text = json.dumps(result, indent=2)
    (args.output / "summary.json").write_text(text + "\n", encoding="utf-8")
    print(text)
    if result["received"] == 0:
        raise SystemExit("応答がありません。SSHとUDPの経路、ファイアウォールを確認してください")


if __name__ == "__main__":
    main()
