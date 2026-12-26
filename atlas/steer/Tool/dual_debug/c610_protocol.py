"""C610?CAN????????????????PI?GUI???CLI??????"""
import math
import struct


def clamp(value, lower, upper):
    return min(max(value, lower), upper)


def command_payload(currents):
    values = [0, 0, 0, 0]
    if any(esc_id not in range(1, 9) for esc_id in currents):
        raise ValueError('C610 IDは1～8')
    if any(esc_id <= 4 for esc_id in currents) and any(esc_id > 4 for esc_id in currents):
        raise ValueError('C610電流指令は同じ4台グループで作成してください')
    for esc_id, current_a in currents.items():
        if not math.isfinite(current_a) or abs(current_a) > 10.0:
            raise ValueError('C610??????10 A??')
        values[(esc_id - 1) % 4] = round(current_a * 1000)
    return struct.pack('>hhhh', *values)


def decode_payload(payload):
    if len(payload) != 8:
        return None
    angle, rpm, current = struct.unpack_from('>Hhh', payload)
    return (angle, rpm, current) if angle <= 8191 else None


class SpeedPI:
    """モーターrpm誤差をC610トルク電流[A]へ変換する飽和付きPI。"""
    def __init__(self, kp, ki, current_limit, *, integral_limit=None,
                 ff_static=0.0, ff_speed=0.0):
        self.kp = kp
        self.ki = ki
        self.current_limit = current_limit
        self.integral_limit = current_limit if integral_limit is None else integral_limit
        self.ff_static = ff_static
        self.ff_speed = ff_speed
        self.integral = 0.0
        self.last_ff = 0.0
        self.last_p = 0.0

    def reset(self):
        self.integral = 0.0

    def step(self, target_rpm, measured_rpm, dt):
        error = target_rpm - measured_rpm
        candidate = clamp(self.integral + self.ki * error * dt,
                          -self.integral_limit, self.integral_limit)
        if target_rpm == 0.0:
            feedforward = 0.0
        else:
            feedforward = math.copysign(self.ff_static + self.ff_speed * abs(target_rpm),
                                        target_rpm)
        proportional = self.kp * error
        unsaturated = feedforward + proportional + candidate
        output = clamp(unsaturated, -self.current_limit, self.current_limit)
        # Saturationを深める積分だけを止め、飽和から戻す積分は許可する。
        if output == unsaturated or output * error <= 0.0:
            self.integral = candidate
        self.last_ff = feedforward
        self.last_p = proportional
        return output
