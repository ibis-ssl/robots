"""手動走行の観測入力を、対象機を検出している配信元から選ぶ。"""

import threading

from host.lib.ssl_vision import VISION_PORT, VisionReceiver
from host.lib.tracker import DEFAULT_GROUP, TrackerHistory, TrackerReceiver


SOURCES = {"tracker": "SSL Tracker", "ssl-vision": "SSL-Vision / Vision Processor",
           "mobile-vision": "MobileVision"}
PRIORITY = {key: i for i, key in enumerate(SOURCES)}
STALE_S = .5


class _Detections(VisionReceiver):
    """既定のUDP 10006は一つのソケットで受け、送信元で振り分ける。"""

    def __init__(self, mobile, **kwargs):
        super().__init__(**kwargs)
        self.local = mobile if self.port == mobile.port else None

    def _open(self):
        sock = super()._open()
        if sock is None and self.local:
            # マルチキャストに参加できないPCでも端末からの記録を継続する。
            return self.local._open()
        return sock

    def handle(self, data, now, peer=None):
        if self.local and peer and peer[0].startswith("127."):
            self.local.handle(data, now, peer)
        else:
            super().handle(data, now, peer)


class AutoVisionReceiver:
    """候補ごとに独立して復号・回帰し、採用中の観測だけを表示・保存する。"""

    def __init__(self, tracker, vision, recorder=None):
        self.recorder = recorder
        self.history = TrackerHistory()
        self.lock = threading.Lock()
        self.active = None
        self.last = self.since = -float("inf")
        self.stream = None
        self.recent = {}
        self.team = tracker.get("team", "blue")
        self.robot_id = tracker["robot_id"]
        self.tracked = TrackerReceiver(**tracker, recorder=self)
        self.mobile = VisionReceiver(robot_id=self.robot_id, recorder=self)
        config = {"group": DEFAULT_GROUP, "port": VISION_PORT, **vision}
        self.field = _Detections(self.mobile, **config, team=self.team, robot_id=self.robot_id, recorder=self)
        self.inputs = {"tracker": self.tracked, "ssl-vision": self.field, "mobile-vision": self.mobile}

    def start(self):
        self.tracked.start()
        self.field.start()
        if self.field.local is None:
            self.mobile.start()

    def close(self):
        for rx in self.inputs.values():
            rx.closed.set()
        for rx in self.inputs.values():
            rx.close()

    def _reset(self):
        with self.lock:
            self.active = None
            self.recent.clear()
            self.history = TrackerHistory()

    def select(self, team, robot_id):
        if (team, robot_id) != (self.team, self.robot_id):
            self.team, self.robot_id = team, robot_id
            self.tracked.select(team, robot_id)
            self.field.select(team, robot_id)
            self.mobile.select("yellow", robot_id)
            self._reset()

    def select_camera(self, camera_id):
        self.field.select_camera(camera_id)
        if self.active == "ssl-vision":
            self._reset()

    def _observe(self, source, now, stream):
        # 優先度の高い入力には連続した3件が届いてから移る。単発のパケットでは奪わない。
        previous, count = self.recent.get(source, (-float("inf"), 0))
        count = count + 1 if now - previous <= .2 else 1
        self.recent[source] = now, count
        if self.active != source and self.active and now - self.last <= STALE_S:
            if count < 3 or PRIORITY[source] > PRIORITY[self.active]:
                return
        if self.active != source or now - self.last > STALE_S or stream != self.stream:
            self.history = TrackerHistory()
            self.active = source
            self.stream = stream
            self.since = now
        self.last = now

    def record(self, kind, now, *args):
        # 生の検出とTrackerは現在の受信時刻。二次回帰結果は約75 ms前の中央時刻。
        if kind == "vision":
            camera, producer, source, _sent = args[-4:]
        elif len(args) == 3:
            source, camera, producer = "tracker", None, None
        else:
            source, camera, producer = args[3:]
        stream = camera, producer
        with self.lock:
            if kind == "vision" or source == "tracker":
                self._observe(source, now, stream)
            if self.active != source or stream != self.stream or now < self.since:
                return
            if kind == "tracker":
                with self.history.lock:
                    self.history.samples.append(args[0])
                    self.history.times.append(now)
            if self.recorder:
                self.recorder.record(kind, now, *args)

    def current(self, now):
        with self.lock:
            return self.active if now - self.last <= STALE_S else None

    def status(self, now):
        source = self.current(now)
        if source:
            rx = self.inputs[source]
            return f"自動  {SOURCES[source]}  {rx.team} {rx.robot_id}  {rx.status(now)}"
        errors = [f"{SOURCES[key]} {rx.error}" for key, rx in self.inputs.items() if rx.error]
        return "自動  対象の観測待ち" + ("  ／  " + "  ".join(errors) if errors else "")
