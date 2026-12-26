"""USB-CANを共有し、C610の受信・100 Hz速度PI・停止処理を管理する。"""
from dataclasses import dataclass
import math
from pathlib import Path
import threading
import time

import can

from .c610_protocol import SpeedPI, clamp, command_payload, decode_payload
from .cooldown import AiCooldown, cli_cooldown_path
from .model import CommandError


PERIOD = .01
FEEDBACK_TIMEOUT = .05
CONTROL_TIMEOUT = .1
MAX_ROTOR_RPM = 18000  # 500 rpm at the standard P36 output, multiplied by 36.
MAX_SPEED = MAX_ROTOR_RPM / 60
MAX_CURRENT = 10.0
STOPPED_RPM = 40
FEEDBACK_IDS = range(0x201, 0x209)
TUNING_LIMITS = {
    'kp': (0., .1),
    'ki': (0., 1.),
    'integral_limit': (0., MAX_CURRENT),
    'ff_static': (0., MAX_CURRENT),
    'ff_speed': (0., .01),
    'ramp': (.1, 1000.),
}


@dataclass(frozen=True)
class SpeedTuning:
    kp: float = .00105
    ki: float = .002
    integral_limit: float = .25
    ff_static: float = .13
    ff_speed: float = .0000273
    ramp: float = 5.

    def __post_init__(self):
        for name, (minimum, maximum) in TUNING_LIMITS.items():
            value = getattr(self, name)
            if type(value) not in (int, float) or not minimum <= value <= maximum:
                raise CommandError(f'{name}は{minimum:g}～{maximum:g}の有限値で指定してください')


@dataclass(frozen=True)
class WheelConfig:
    esc_id: int = 0
    direction: int = 1


@dataclass(frozen=True)
class WheelFeedback:
    received: float
    rpm: int
    speed: float
    current_raw: int
    count: int


class C610Drive:
    def __init__(self, backends, *, automatic_test=False, cooldown_path=None, background=True):
        self.backends = backends
        self.cooldowns = []
        if automatic_test:
            path = Path(cooldown_path or cli_cooldown_path())
            self.cooldowns = [AiCooldown(path.with_name(f'{path.stem}-c610-{board}.json')) for board in range(2)]
        self.lock = threading.RLock()
        self.closed = threading.Event()
        self.sources = {}
        self.links = {}
        self.feedback = {}
        self.active = ()
        self.zeros = {}
        self.currents = {}
        self.target = self.ramped = self.last_step = 0.0
        self.deadline = None
        self.message = '停止中'
        self.thread = None
        if background:
            self.thread = threading.Thread(target=self._work, daemon=True, name='C610 100 Hz')
            self.thread.start()

    def _contexts(self):
        return [board.c610_context() if hasattr(board, 'c610_context') else (None, 0, False, False)
                for board in self.backends]

    def _check(self, contexts, wheels, configs, now, *, starting=False):
        if any(error for _, error, _, _ in contexts):
            raise CommandError('ステア基板FAULT')
        at_start = 'を開始できません' if starting else 'を停止しました'
        for wheel in wheels:
            board = wheel // 2
            source, _, initialized, initializing = contexts[board]
            if source is None or self.sources.get(board) is not source or board not in self.links:
                raise CommandError(f'基板{board}のCAN接続を確認してください。駆動{at_start}')
            if initializing or (len(wheels) == 4 and not initialized):
                raise CommandError(f'基板{board}の操舵初期化を確認してください。駆動{at_start}')
            config = configs[wheel]
            sample = self.feedback.get((board, config.esc_id))
            if sample is None or now - sample.received >= FEEDBACK_TIMEOUT or sample.count < 3:
                raise CommandError(f'g{wheel}のC610 ID {config.esc_id}の帰還がありません')
            if abs(sample.rpm) > MAX_ROTOR_RPM:
                raise CommandError(f'g{wheel}の過速度を検出しました')
            if starting and abs(sample.speed) > STOPPED_RPM:
                raise CommandError(f'g{wheel}が停止してから開始してください')
        # g0/g1 と g2/g3 の対応付けは、各基板が別の物理バスにいる場合だけ一意。
        if contexts[0][0] is not None and contexts[1][0] is not None:
            if contexts[0][0].key == contexts[1][0].key:
                raise CommandError('C610駆動にはステア基板ごとに別のCANバスを使ってください')

    @staticmethod
    def _check_target(target):
        if not math.isfinite(target) or abs(target) > MAX_SPEED:
            raise CommandError(f'目標速度は±{MAX_SPEED:g} rps以内です')

    @staticmethod
    def _check_current(current):
        if not math.isfinite(current) or not 0 < current <= MAX_CURRENT:
            raise CommandError(f'電流上限は0より大きく{MAX_CURRENT:g} A以下です')

    def _cooldown_axes(self, wheels):
        for board, cooldown in enumerate(self.cooldowns):
            axes = tuple(wheel % 2 for wheel in wheels if wheel // 2 == board)
            if axes:
                yield cooldown, axes

    def start(self, wheels, configs, target, current, tuning=SpeedTuning()):
        wheels, configs = tuple(wheels), tuple(configs)
        if wheels != (0, 1, 2, 3) and (len(wheels) != 1 or wheels[0] not in range(4)):
            raise CommandError('駆動対象を4輪または1輪に指定してください')
        if len(configs) != 4 or any(config.esc_id not in range(1, 5) or config.direction not in (-1, 1)
                                    for config in (configs[i] for i in wheels)):
            raise CommandError('対象輪にC610 ID 1～4と回転方向を設定してください')
        for left, right in ((0, 1), (2, 3)):
            if configs[left].esc_id and configs[left].esc_id == configs[right].esc_id:
                raise CommandError('同じバス上の2輪には異なるC610 IDを設定してください')
        self._check_current(current)
        self._check_target(target)
        with self.lock:
            if self.closed.is_set() or self.active:
                raise CommandError('駆動中または終了処理中です')
            now = time.monotonic()
            self._check(self._contexts(), wheels, configs, now, starting=True)
            for cooldown, axes in self._cooldown_axes(wheels):
                cooldown.require_ready(axes)
            for cooldown, axes in self._cooldown_axes(wheels):
                cooldown.hold(axes, 33)
            self.configs = configs
            self.tuning = tuning
            self.controllers = {wheel: SpeedPI(tuning.kp, tuning.ki, current,
                                               integral_limit=min(current, tuning.integral_limit),
                                               ff_static=tuning.ff_static, ff_speed=tuning.ff_speed)
                                for wheel in wheels}
            self.target, self.ramped, self.last_step = target, 0., time.monotonic()
            self.deadline = self.last_step + 3 if self.cooldowns else None
            self.active = wheels
            self.zeros.clear()
            self.message = '駆動許可'

    def configure(self, tuning, current):
        self._check_current(current)
        with self.lock:
            if not self.active:
                return
            for controller in self.controllers.values():
                if tuning.ki != self.tuning.ki:
                    controller.reset()
                controller.kp = tuning.kp
                controller.ki = tuning.ki
                controller.ff_static = tuning.ff_static
                controller.ff_speed = tuning.ff_speed
                controller.current_limit = current
                controller.integral_limit = min(current, tuning.integral_limit)
                controller.integral = clamp(controller.integral, -controller.integral_limit,
                                            controller.integral_limit)
            self.tuning = tuning

    def set_target(self, target):
        with self.lock:
            if self.active:
                self._check_target(target)
                self.target = target
                if target == 0:
                    self.ramped = 0.
                    for controller in self.controllers.values():
                        controller.reset()

    def _send(self, board, currents):
        message = can.Message(arbitration_id=0x200, is_extended_id=False, data=command_payload(currents))
        self.links[board].send(message, timeout=.02)

    def _zero(self, board):
        try:
            self._send(board, {})
        except Exception as error:
            self.message += f' / 基板{board}側へ0 Aを送信できません: {error}'
            return False
        return True

    def stop(self, reason='停止中'):
        with self.lock:
            if not self.active:
                return
            wheels = self.active
            boards = {wheel // 2 for wheel in wheels}
            self.active = ()
            self.target = self.ramped = 0.
            self.currents.clear()
            self.message = reason
            self.zeros = {board: 2 for board in sorted(boards) if self._zero(board)}
            for cooldown, axes in self._cooldown_axes(wheels):
                cooldown.hold(axes)

    def _receive(self, contexts):
        for board, (source, _, _, _) in enumerate(contexts):
            if self.sources.get(board) is not source:
                if any(wheel // 2 == board for wheel in self.active):
                    self.stop(f'基板{board}のCAN接続が変化したため停止')
                if self.active:
                    continue
                self._detach(board)
                if source is not None and not any(peer.key == source.key for peer in self.sources.values()):
                    link = source.subscribe_latest(FEEDBACK_IDS)
                    if link is not None:
                        self.links[board] = link
                        self.sources[board] = source
            link = self.links.get(board)
            if link is None:
                continue
            for received, frame, count in link.read_latest():
                decoded = decode_payload(frame.data)
                if decoded is None:
                    continue
                _, rpm, current = decoded
                key = (board, frame.arbitration_id - 0x200)
                previous = self.feedback.get(key)
                if previous is None or received - previous.received >= FEEDBACK_TIMEOUT:
                    self.feedback[key] = WheelFeedback(received, rpm, float(rpm), current, count)
                else:
                    speed = previous.speed + .5 * (rpm - previous.speed)
                    self.feedback[key] = WheelFeedback(received, rpm, speed, current, previous.count + count)

    def _detach(self, board):
        if board in self.links:
            self.links.pop(board).shutdown()
            del self.sources[board]
            self.zeros.pop(board, None)
            for esc in range(1, 9):
                self.feedback.pop((board, esc), None)

    def _cycle(self):
        with self.lock:
            if self.closed.is_set():
                return
            for board, count in tuple(self.zeros.items()):
                if self._zero(board) and count > 1:
                    self.zeros[board] = count - 1
                else:
                    del self.zeros[board]
            contexts = self._contexts()
            self._receive(contexts)
            if not self.active:
                return
            now = time.monotonic()
            dt = now - self.last_step
            if dt >= CONTROL_TIMEOUT:
                self.stop('PCのC610制御周期が100 ms以上途絶したため停止')
                return
            if self.deadline is not None and now >= self.deadline:
                self.stop('AI試験の3秒期限で停止')
                return
            self._check(contexts, self.active, self.configs, now)
            self.last_step = now
            ramp_step = self.tuning.ramp * dt
            self.ramped += clamp(self.target - self.ramped, -ramp_step, ramp_step)
            commands = {}
            for wheel in self.active:
                board = wheel // 2
                config = self.configs[wheel]
                measured = self.feedback[board, config.esc_id].speed
                rpm = self.ramped * 60 * config.direction
                current = self.controllers[wheel].step(rpm, measured, dt) if rpm else 0.
                self.currents[wheel] = current
                commands.setdefault(board, {})[config.esc_id] = current
            for board, currents in commands.items():
                self._send(board, currents)

    def snapshot(self):
        with self.lock:
            return dict(active=self.active, target=self.ramped, feedback=dict(self.feedback),
                        currents=dict(self.currents), message=self.message)

    def _work(self):
        due = time.monotonic()
        while not self.closed.is_set():
            try:
                self._cycle()
            except Exception as error:
                with self.lock:
                    if self.active:
                        self.stop(str(error))
                    for board, link in tuple(self.links.items()):
                        if link.hub.error:
                            self._detach(board)
            now = time.monotonic()
            due = max(due + PERIOD, now)
            if due > now:
                time.sleep(due - now)

    def close(self):
        self.closed.set()
        with self.lock:
            self.stop()
            for board in tuple(self.zeros):
                self._zero(board)
            for board in tuple(self.links):
                self._detach(board)
        if self.thread:
            self.thread.join(.2)
