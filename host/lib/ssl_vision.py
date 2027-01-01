"""SSL-Vision、Vision Processor、MobileVisionの検出をTrackerと同じ単位で比較する。"""

from collections import deque
import math
import socket
import struct
import threading

import numpy as np

from host.lib.tracker import MIN_VISIBILITY, Robot, TEAMS, TrackerReceiver, _fields

VISION_PORT = 10006


def decode_detection(data, *, with_sent=False):
    """SSL_WrapperPacketの検出だけを読み、チーム色と番号で識別する。"""
    frame = stamp = camera = source = sent = None
    robots = {}
    try:
        for number, wire, detection in _fields(data):
            if (number, wire) == (3, 0):
                source = detection
            if (number, wire) != (1, 2):
                continue
            for n, w, v in _fields(detection):
                if (n, w) == (1, 0):
                    frame = v
                elif (n, w) == (2, 1):
                    stamp = struct.unpack("<d", v)[0]
                elif (n, w) == (3, 1):
                    value = struct.unpack("<d", v)[0]
                    sent = value if math.isfinite(value) else None
                elif (n, w) == (4, 0):
                    camera = v
                elif n in (6, 7) and w == 2:
                    fields = {(k, t): value for k, t, value in _fields(v)}
                    robot_id = fields.get((2, 0))
                    if robot_id is None or not all((k, 5) in fields for k in (1, 3, 4)):
                        continue
                    confidence, x, y = [struct.unpack("<f", fields[k, 5])[0] for k in (1, 3, 4)]
                    if not all(map(math.isfinite, (confidence, x, y))) or confidence < MIN_VISIBILITY:
                        continue
                    yaw = struct.unpack("<f", fields[5, 5])[0] if (5, 5) in fields else math.nan
                    key = ("yellow" if n == 6 else "blue", robot_id)
                    if key not in robots or confidence > robots[key][3]:
                        robots[key] = x / 1000, y / 1000, yaw if math.isfinite(yaw) else math.nan, confidence
    except (ValueError, struct.error):
        return None
    if frame is None or stamp is None or not math.isfinite(stamp) or camera is None:
        return None
    record = frame, stamp, camera, source, robots
    return (*record, sent) if with_sent else record


class VisionReceiver(TrackerReceiver):
    """group=NoneはMobileVisionのローカルUDP。観測は表示・記録専用。"""

    def __init__(self, *, robot_id, team="yellow", recorder=None, port=VISION_PORT, group=None,
                 interface_ip="0.0.0.0", camera_id=None):
        super().__init__(group=group, interface_ip=interface_ip, team=team, robot_id=robot_id,
                         port=port, recorder=recorder)
        self.input_name = "ssl-vision" if group is not None else "mobile-vision"
        self.camera_id = camera_id
        self.stream = None
        self.window = deque(maxlen=64)
        self.selection = threading.Lock()

    def _open(self):
        if self.group is not None:
            return super()._open()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(("127.0.0.1", self.port))
            sock.settimeout(.05)
        except OSError as exc:
            sock.close()
            self.error = str(exc)
            return None
        self.error = None
        return sock

    def _reset(self):
        self.window.clear()
        self.stream = None
        with self.history.lock:
            self.history.samples.clear()
            self.history.times.clear()

    def select(self, team, robot_id):
        with self.selection:
            if (team, robot_id) != (self.team, self.robot_id):
                self._reset()
                self.team, self.robot_id = team, robot_id

    def select_camera(self, camera_id):
        with self.selection:
            if camera_id != self.camera_id:
                self._reset()
                self.camera_id = camera_id

    def status(self, now):
        status = super().status(now).replace("Tracker", "Vision")
        stream = self.stream
        camera = stream[0] if stream else self.camera_id
        if camera is not None:
            status += f"  Camera {camera}"
        return status

    def handle(self, data, now, peer=None):
        # Windowsのワイルドカードbindには同じポートのMobileVisionユニキャストも届く。
        if (self.group is not None and peer and peer[0].startswith("127.")
                and not self.interface_ip.startswith("127.")):
            return
        packet = decode_detection(data, with_sent=True)
        if packet is None:
            return
        frame, stamp, camera, source, robots, sent = packet
        self.packets.append(now)
        with self.selection:
            if self.camera_id is not None and camera != self.camera_id:
                return
            self.robots_seen = tuple(robots)
            point = robots.get((self.team, self.robot_id))
            if point is None:
                return
            if self.window:
                last_rx, last_frame, last_stamp, _ = self.window[-1]
                if self.stream != (camera, source):
                    # 重複視野の別カメラと交互に微分しない。対象が途絶えてから切替。
                    if now - last_rx < .25:
                        return
                    self._reset()
                elif frame == last_frame or stamp == last_stamp:
                    return
                elif not 0 < stamp - last_stamp <= .05 or frame < last_frame:
                    self.window.clear()
            self.stream = camera, source
            self.window.append((now, frame, stamp, point))
            if self.recorder:
                self.recorder.record("vision", now, frame, stamp, self.team, self.robot_id,
                                     *point, camera, source, self.input_name, sent)
            self._estimate(stamp)

    def _estimate(self, stamp):
        # 約150 msの二次回帰。送信やWi-Fiの到着揺れを微分しない。
        # 30 Hzでは約133 msに5点。Unix時刻の浮動小数誤差を境界で許容する。
        while stamp - self.window[0][2] > .160001:
            self.window.popleft()
        if len(self.window) < 5 or stamp - self.window[0][2] < .119999:
            return
        mid = min(self.window, key=lambda r: abs(r[2] - (stamp - .075)))
        mono, frame, center, (x, y, yaw, confidence) = mid
        times = np.array([r[2] - center for r in self.window])
        positions = np.array([r[3][:3] for r in self.window])
        if np.isfinite(positions[:, 2]).all():
            positions[:, 2] = np.unwrap(positions[:, 2])
        else:
            # orientationは省略可能。XYと速度・加速度は有効なまま扱う。
            positions = positions[:, :2]
        design = np.column_stack((np.ones_like(times), times, times**2 / 2))
        coeff, _, rank, _ = np.linalg.lstsq(design, positions, rcond=None)
        if rank < 3 or np.max(np.linalg.norm((design @ coeff - positions)[:, :2], axis=1)) > .015:
            return
        vx, vy = coeff[1, :2]
        omega = coeff[1, 2] if positions.shape[1] == 3 else math.nan
        robot = Robot(self.robot_id, TEAMS[self.team], x, y, yaw, vx, vy, omega, confidence)
        sample = self.history.add(mono, frame, center, robot, acceleration=coeff[2, :2])
        if sample and self.recorder:
            self.recorder.record("tracker", mono, sample, robot.team, robot.id,
                                 self.input_name, *self.stream)
