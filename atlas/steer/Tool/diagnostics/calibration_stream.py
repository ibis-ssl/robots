"""校正専用RTTストリームの分割受信・連番検査用デコード。FWへの再送要求は行わない。"""
import queue
import socket
import struct
import threading

PACKET = struct.Struct('<4sIB3xIiHHII')
MAGIC = b'SCS1'


class Decoder:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data):
        self.buffer.extend(data)
        frames = []
        while len(self.buffer) >= PACKET.size:
            if self.buffer[:4] != MAGIC:
                index = self.buffer.find(MAGIC, 1)
                if index < 0:
                    del self.buffer[:-3]
                    break
                del self.buffer[:index]
                continue
            values = PACKET.unpack_from(self.buffer)
            if values[2] > 9 or self.buffer[9:12] != b'\0\0\0':
                raise ValueError('校正ストリーム形式が不正です')
            del self.buffer[:PACKET.size]
            frames.append((values[1], values[2], values[3:]))
        return frames


class Receiver:
    """通信要求・描画・ディスク保存と独立して受信する。満杯ならツール側の失敗とする。"""
    def __init__(self, connection):
        self.connection = connection
        self.connection.settimeout(0.05)
        self.frames = queue.Queue(maxsize=8192)
        self.error = None
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        decoder = Decoder()
        try:
            while not self.closed.is_set():
                try: data = self.connection.recv(16384)
                except socket.timeout: continue
                if not data: raise ConnectionError('校正データ回線が切断されました')
                for frame in decoder.feed(data):
                    try: self.frames.put_nowait(frame)
                    except queue.Full: raise RuntimeError('ツール側の校正受信バッファが満杯です。再試行してください')
        except Exception as error:
            if not self.closed.is_set(): self.error = error

    def drain(self):
        if self.error: raise self.error
        result = []
        for _ in range(8192):
            try: result.append(self.frames.get_nowait())
            except queue.Empty: break
        return result

    def close(self):
        self.closed.set()
        try: self.connection.shutdown(socket.SHUT_RDWR)
        except OSError: pass
        self.connection.close()
        self.thread.join(timeout=1)


def next_sequence(previous, current):
    if previous is not None and current != ((previous + 1) & 0xffffffff):
        raise ValueError('校正サンプルに欠落があります。範囲測定から再試行してください')
    return current
