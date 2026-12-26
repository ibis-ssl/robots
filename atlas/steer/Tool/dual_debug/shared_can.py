"""同一CANRushを基板別RPCで共有し、単一受信スレッドで応答IDごとに配送する。"""
import queue
import threading
from time import monotonic
from .model import CommandError

_hubs = {}
_registry_lock = threading.RLock()


class _Hub:
    def __init__(self, channel, factory):
        self.bus = factory(interface='slcan', channel=channel, bitrate=1000000,
                           tty_baudrate=1000000)
        self.receivers = {}
        self.lock = threading.RLock()
        self.send_lock = threading.Lock()
        self.stopped = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self._receive, daemon=True,
                                       name=f'CAN {channel}')
        self.thread.start()

    def _receive(self):
        try:
            while not self.stopped.is_set():
                frame = self.bus.recv(.02)
                if frame is None:
                    continue
                if frame.is_extended_id or frame.is_remote_frame or frame.is_error_frame or frame.is_fd:
                    continue
                with self.lock:
                    for receiver in self.receivers.get(frame.arbitration_id, ()):
                        if receiver.latest is not None:
                            previous = receiver.latest.get(frame.arbitration_id)
                            count = 1 if previous is None else previous[2] + 1
                            receiver.latest[frame.arbitration_id] = (monotonic(), frame, count)
                            continue
                        target = receiver.incoming
                        # RPC応答は短命。古い応答で無制限にメモリーを消費しない。
                        if target.full():
                            try:target.get_nowait()
                            except queue.Empty:pass # full判定後に受信側が取り出した場合。
                        target.put_nowait(frame)
        except Exception as error:
            self.error = error
            self.stopped.set()


class SharedCanBus:
    """基板1台の受信キューと共有バスの参照を保持する。最後の切断時だけ閉じる。"""
    def __init__(self, channel, offset, factory, identifiers=None, *, latest=False):
        self.key = (str(channel).casefold(), factory)
        self.reply_id = 0x5d1 + offset
        self.identifiers = set(identifiers if identifiers is not None else (self.reply_id,))
        self.closed = False
        with _registry_lock:
            hub = _hubs.get(self.key)
            if hub is None:
                hub = _Hub(channel, factory)
                _hubs[self.key] = hub
            with hub.lock:
                if any(identifier in hub.receivers and identifier != 0 for identifier in self.identifiers):
                    raise CommandError('同じCANチャネル・基板offsetは既に接続中です')
                self.incoming = queue.Queue(maxsize=128)
                self.latest = {} if latest else None
                for identifier in self.identifiers:
                    hub.receivers.setdefault(identifier, []).append(self)
            self.hub = hub

    def subscribe_latest(self, identifiers):
        if not _registry_lock.acquire(blocking=False):
            return None
        try:
            if self.closed or self.hub.error:
                raise ConnectionError('CAN接続は切断済みです')
            channel, factory = self.key
            return SharedCanBus(channel, 0, factory, identifiers, latest=True)
        finally:
            _registry_lock.release()

    def send(self, frame, timeout):
        if self.closed:
            raise ConnectionError('CAN接続は切断済みです')
        if self.hub.error:
            raise ConnectionError(str(self.hub.error))
        with self.hub.send_lock:
            self.hub.bus.send(frame, timeout=timeout)

    def recv(self, timeout):
        if self.hub.error:
            raise ConnectionError(str(self.hub.error))
        try:
            return self.incoming.get(timeout=max(0, timeout))
        except queue.Empty:
            if self.hub.error:
                raise ConnectionError(str(self.hub.error))
            return None

    def read_latest(self):
        if self.hub.error:
            raise ConnectionError(str(self.hub.error))
        with self.hub.lock:
            frames = self.latest
            self.latest = {}
        return frames.values()

    def shutdown(self):
        with _registry_lock:
            if self.closed:
                return
            self.closed = True
            hub = self.hub
            with hub.lock:
                for identifier in self.identifiers:
                    targets = hub.receivers[identifier]
                    targets.remove(self)
                    if not targets:del hub.receivers[identifier]
                last = not hub.receivers
            if last:
                hub.stopped.set()
                hub.thread.join(.2)
                hub.bus.shutdown()
                del _hubs[self.key]
