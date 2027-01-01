"""Atlas接地校正の設計試算。合成入力専用。機器接続・PWM出力・FW設定の生成なし。"""
import math
import unittest
from collections import deque

DT = 0.0005
CPR = 387286
H = 0.0006  # A s²/deg。以下の値は模擬モデルの仮定で、実機の設定値ではない。
TAU = 0.012


def idle_current(speed):
    return 0.12 + 0.0005 * speed


class Evidence:
    """一方向の移動中、重負荷用上限を選べるかだけを返す。端の確定はしない。"""

    def __init__(self):
        self.steps = deque(maxlen=8)
        self.currents = deque(maxlen=8)
        self.speed = None
        self.load = 0.0
        self.ticks = 0
        self.travel = 0
        self.heavy = False

    def sample(self, advance, current, valid=True):
        # advanceは指令方向に正規化したAB差分。validは出力履歴と時刻整合を含む。
        if not valid or not math.isfinite(current) or current < 0 or advance < 0:
            self.__init__()
            return False
        self.steps.append(advance)
        self.currents.append(current)
        if len(self.steps) < 8:
            return False
        steps = list(self.steps)
        scale = 360 / (CPR * 4 * DT)
        fast = sum(steps[4:]) * scale
        old = sum(steps[:4]) * scale
        speed = (fast + old) / 2
        if not 20 <= fast <= 110 or abs(fast - old) > 12:
            self.__init__()
            return False
        previous = speed if self.speed is None else self.speed
        self.speed = speed
        extra = sum(self.currents) / 8 - idle_current(speed)
        self.load = (TAU * self.load + DT * extra - H * (speed - previous)) / (TAU + DT)
        if not (0.15 if self.heavy else 0.25) <= self.load <= 0.55:
            self.heavy = False
            self.ticks = self.travel = 0
            return False
        self.ticks += 1
        self.travel += advance
        self.heavy = self.ticks >= 80 and self.travel * 360 / CPR >= 3
        return self.heavy


def replay(parts, phase=0.0, direction=1):
    """合成信号を量子化して再生。各区間は(ms, °/s, 追加電流A, 有効性)。"""
    model = Evidence()
    origin = phase
    previous = round(origin)
    trace = []
    for ms, speed, extra, valid in parts:
        for _ in range(round(ms * 0.001 / DT)):
            origin += direction * speed * DT * CPR / 360
            sample = round(origin)
            current = idle_current(speed) + extra
            trace.append(model.sample(direction * (sample - previous), current, valid))
            previous = sample
    return trace


LOADED = (150, 80, 0.36, True)


def ceiling(*, healthy, contact, moving, heavy, certified, in_guard):
    """監視用の上限選択。実機値や実機への書込み経路は持たない。"""
    if not healthy or contact:
        return "CUT"
    if not moving or in_guard:
        return "PROBE"
    if heavy and certified:
        return "LOADED"
    return "BASE"


def geometry_ok(left, right, width, repeat_tol, width_tol):
    """負側2回と正側2回の接触カウントを角度に換算した後の必要条件。"""
    if not all(map(math.isfinite, (*left, *right, width, repeat_tol, width_tol))):
        return False
    if len(left) != 2 or len(right) != 2 or repeat_tol < 0 or width_tol < 0:
        return False
    if any(abs(a - b) > repeat_tol for a, b in (left, right)):
        return False
    return all(600 <= b-a <= 1080 and abs((b-a) - width) <= width_tol
               for a in left for b in right)


class TestHomingLoadStudy(unittest.TestCase):
    def test_precedence(self):
        from itertools import product

        for ok, hit, moving, heavy, certified, guard in product([False, True], repeat=6):
            cap = ceiling(healthy=ok, contact=hit, moving=moving, heavy=heavy,
                          certified=certified, in_guard=guard)
            self.assertEqual(cap == "CUT", not ok or hit)
            self.assertEqual(cap == "LOADED",
                             ok and not hit and moving and heavy and certified and not guard)

    def test_geometry(self):
        self.assertTrue(geometry_ok([-500, -499.8], [500, 499.9], 1000, 1, 2))
        self.assertFalse(geometry_ok([-200, -200], [500, 500], 1000, 1, 2))
        self.assertFalse(geometry_ok([-500, -497], [500, 500], 1000, 1, 5))
        self.assertFalse(geometry_ok([-500, -499], [500, 499], 1000, 1, 1))
        self.assertFalse(geometry_ok([-500, -500], [500, 500], math.nan, 1, 2))

    def test_no_promotion(self):
        for speed, extra in [(0, 0.8), (4, 0.36), (80, 0), (80, 0.21),
                             (80, 0.75), (125, 0.36), (80, math.nan)]:
            self.assertFalse(any(replay([(180, speed, extra, True)])))
        # 一瞬の摩擦増加、およびABの往復を連続移動と誤認しない。
        self.assertFalse(any(replay([(30, 80, 0.36, True), (120, 80, 0, True)])))
        self.assertFalse(any(replay([(10, 80, 0.36, True), (10, -80, 0.36, True)] * 10)))

    def test_acceleration(self):
        # 慣性分だけの増加を与え、速度差分と相殺されることを確認する。
        obs = Evidence()
        for n in range(161):
            v = 24 + n * DT * 900
            step = v * DT * CPR / 360
            self.assertFalse(obs.sample(step, idle_current(v) + H * 900))
        self.assertLess(abs(obs.load), 0.01)

    def test_load_changes(self):
        for phase in range(20):
            for direction in (-1, 1):
                def tail(segment):
                    trace = replay([LOADED, segment], phase / 20, direction)
                    self.assertTrue(trace[299])
                    return trace[300:]

                self.assertFalse(any(tail((10, 80, 0.36, False))))
                self.assertFalse(any(tail((10, -80, 0.36, True))))
                self.assertFalse(any(tail((10, 0, 0.8, True))[3:]))
                self.assertFalse(any(tail((10, 130, 0, True))[3:]))
                self.assertFalse(any(tail((40, 80, 0, True))[31:]))

    def test_unknown_after_pause(self):
        trace = replay([LOADED, (1, 0, 0, False), (39, 80, 0.36, True)])
        self.assertTrue(trace[299])
        self.assertFalse(any(trace[300:]))

    def test_parasitic_load_is_not_ground_truth(self):
        # 継続する機械抵抗も接地と同じ残差になり得る。単独で上限緩和を許可しない。
        flag = replay([LOADED])[-1]
        self.assertTrue(flag)
        self.assertEqual(ceiling(healthy=True, contact=False, moving=True, heavy=flag,
                                 certified=False, in_guard=False), "BASE")

    def test_standstill_indistinguishable(self):
        # 同じ電流とABなら真の原因を変えても観測は同じ。
        still = [(120, 0, 0.65, True)]
        self.assertFalse(any(replay(still)))


def timing():
    for name, segment in [
        ("stop", (40, 0, 0.8, True)),
        ("speed jump", (40, 130, 0, True)),
        ("current drop", (40, 80, 0, True)),
        ("invalid", (40, 80, 0.36, False)),
    ]:
        traces = [replay([LOADED, segment], p / 20, d) for p in range(20) for d in (-1, 1)]
        on = [(t.index(True) + 1) * DT * 1000 for t in traces]
        off = [(t[300:].index(False) + 1) * DT * 1000 for t in traces]
        print(f"{name}: on {min(on):.1f}..{max(on):.1f} ms, off {min(off):.1f}..{max(off):.1f} ms")


if __name__ == "__main__":
    timing()
    unittest.main()
