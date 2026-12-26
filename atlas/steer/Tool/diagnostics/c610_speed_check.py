"""C610/M2006を速度PI制御し、通信断時と終了時にゼロ電流へ戻す実機確認CLI。"""
import argparse
import json
import math
from pathlib import Path
import struct
import time

from can_check import select_usb_can_port
from dual_debug.c610_protocol import SpeedPI, clamp, command_payload, decode_payload


DEFAULT_GEAR_RATIO = 3.3
DEFAULT_CURRENT_LIMIT_A = 10.0
MAX_CURRENT_LIMIT_A = 10.0
MAX_TARGET_OUTPUT_RPS = 50.0
MAX_TARGET_ROTOR_RPM = 12000.0
DEFAULT_TARGET_RAMP_RPS_S = 0.0
CONTROL_PERIOD_S = 0.010
FEEDBACK_TIMEOUT_S = 0.050
STATIONARY_LIMIT_ROTOR_RPM = 40.0
READY_TIMEOUT_S = 10.0


def current_command_line(esc_id, current_a):
    """対象1台だけに電流を設定し、同じ4台グループの他スロットをゼロにする。"""
    if esc_id not in range(1, 9):
        raise ValueError('C610 IDは1～8')
    can_id = 0x200 if esc_id <= 4 else 0x1FF
    payload = command_payload({esc_id: current_a})
    return f't{can_id:03X}8{payload.hex().upper()}\r'.encode('ascii')


def decode_feedback(line):
    """SLCANのC610返信を検査し、(ID, angle, speed, current)を返す。"""
    if not line.startswith(b't') or len(line) < 21:
        return None
    try:
        can_id = int(line[1:4], 16)
        dlc = int(line[4:5], 16)
        end = 5 + dlc * 2
        if not 0x201 <= can_id <= 0x208 or dlc != 8 or len(line) not in (end, end + 4):
            return None
        if len(line) == end + 4:
            int(line[end:], 16)  # Optional adapter timestamp.
        payload = bytes.fromhex(line[5:end].decode('ascii'))
        decoded = decode_payload(payload)
        return (can_id - 0x200, *decoded) if decoded is not None else None
    except (ValueError, UnicodeError, struct.error):
        return None


def wrapped_angle_delta(new_angle, old_angle):
    return ((new_angle - old_angle + 4096) & 0x1FFF) - 4096


class JsonLog:
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=False)
        self.directory = directory
        self.started = time.monotonic()
        self.file = (directory / 'traffic.jsonl').open('w', encoding='utf-8')

    def write(self, event, **values):
        row = dict(t=time.monotonic() - self.started, event=event, **values)
        self.file.write(json.dumps(row, ensure_ascii=False) + '\n')

    def close(self):
        self.file.close()


class Slcan:
    def __init__(self, serial_port, logger):
        self.port = serial_port
        self.logger = logger
        self.buffer = bytearray()

    def initialize(self):
        self.port.reset_input_buffer()
        for command in (b'C\r', b'M0\r', b'A0\r', b'S8\r', b'O\r'):
            self.port.write(command)
            deadline = time.monotonic() + 0.5
            response = bytearray()
            while time.monotonic() < deadline:
                byte = self.port.read(1)
                if byte == b'\x07':
                    if command == b'C\r':
                        break
                    raise RuntimeError(f'USB-CANが初期化コマンドを拒否: {command!r}')
                if byte == b'\r':
                    if not response:
                        break
                    response.clear()  # Opening can immediately release CAN frames.
                elif byte:
                    response.extend(byte)
                else:
                    time.sleep(0.001)
            else:
                raise RuntimeError(f'USB-CAN初期化タイムアウト: {command!r}')

    def receive(self):
        decoded = []
        chunk = self.port.read(min(max(self.port.in_waiting, 1), 4096))
        for byte in chunk:
            if byte == 7:
                raise RuntimeError('USB-CANがBELエラーを返しました')
            if byte == 13:
                line = bytes(self.buffer)
                self.buffer.clear()
                if line and line not in (b'z', b'Z'):
                    item = decode_feedback(line)
                    if item is not None:
                        decoded.append(item)
            elif byte != 10:
                self.buffer.append(byte)
                if len(self.buffer) > 512:
                    raise RuntimeError('SLCAN受信行が長すぎます')
        return decoded

    def send_current(self, esc_id, current_a):
        frame = current_command_line(esc_id, current_a)
        if self.port.write(frame) != len(frame):
            raise RuntimeError('USB-CANへの書き込みが未完了')
        self.logger.write('tx', esc_id=esc_id, current_a=current_a,
                          frame=frame.decode('ascii').strip())

    def send_zero_repeated(self, esc_id, count=10):
        for _ in range(count):
            self.send_current(esc_id, 0.0)
            time.sleep(CONTROL_PERIOD_S)


def validate_settings(*, target_rps, gear_ratio, current_limit, integral_limit,
                      duration, kp, ki, ff_static, ff_speed, ramp_rps_s,
                      overshoot_limit_percent, arm):
    values = (target_rps, gear_ratio, current_limit, integral_limit, duration,
              kp, ki, ff_static, ff_speed, ramp_rps_s, overshoot_limit_percent)
    if not all(math.isfinite(value) for value in values):
        raise ValueError('数値設定は有限値で指定してください')
    if not 1.0 <= gear_ratio <= 100.0:
        raise ValueError('減速比は1～100')
    if abs(target_rps) > MAX_TARGET_OUTPUT_RPS:
        raise ValueError(f'出力軸目標速度は±{MAX_TARGET_OUTPUT_RPS:g} rps以内')
    if abs(target_rps * 60.0 * gear_ratio) > MAX_TARGET_ROTOR_RPM:
        raise ValueError(f'換算モーター速度は±{MAX_TARGET_ROTOR_RPM:g} rpm以内')
    if not 0.0 < current_limit <= MAX_CURRENT_LIMIT_A:
        raise ValueError(f'電流上限は0より大きく{MAX_CURRENT_LIMIT_A:g} A以下')
    if not 0.0 <= integral_limit <= current_limit:
        raise ValueError('積分上限は0以上かつ電流上限以下')
    if not 0.1 <= duration <= 30.0:
        raise ValueError('確認時間は0.1～30秒')
    if not 0.0 <= kp <= 0.01 or not 0.0 <= ki <= 0.1:
        raise ValueError('PIゲインが安全確認範囲外です')
    if not 0.0 <= ff_static <= current_limit or not 0.0 <= ff_speed <= 0.001:
        raise ValueError('FF設定が安全確認範囲外です')
    if not 0.0 <= ramp_rps_s <= 20.0:
        raise ValueError('目標ランプは0～20 rps/s。0はステップ指令')
    if not 0.0 <= overshoot_limit_percent <= 10.0:
        raise ValueError('オーバーシュート停止閾値は0～10%')
    if target_rps != 0.0 and not arm:
        raise ValueError('非ゼロ目標には--armが必要です')


def run(port_name, esc_id, *, target_rps, gear_ratio, current_limit, integral_limit,
        duration, kp, ki, ff_static, ff_speed, ramp_rps_s,
        overshoot_limit_percent, arm, logger):
    import serial
    port = serial.Serial(port_name, 1000000, timeout=0, write_timeout=0.05)
    bus = Slcan(port, logger)
    feedback_count = 0
    last_rx = -math.inf
    filtered_rotor_rpm = 0.0
    angle = None
    accumulated_count = 0
    armed = False
    result = {'success': False, 'armed': False, 'feedback_count': 0}
    try:
        bus.initialize()
        logger.write('connected', port=port_name, esc_id=esc_id, can_bitrate=1000000)

        # Require a sustained stream and stationary mechanism before arming.
        ready_deadline = time.monotonic() + READY_TIMEOUT_S
        ready_started = None
        while time.monotonic() < ready_deadline:
            now = time.monotonic()
            for received_id, new_angle, rotor_rpm, current_raw in bus.receive():
                if received_id != esc_id:
                    continue
                output_rps = rotor_rpm / (60.0 * gear_ratio)
                filtered_rotor_rpm += 0.2 * (rotor_rpm - filtered_rotor_rpm)
                if angle is not None:
                    accumulated_count += wrapped_angle_delta(new_angle, angle)
                angle = new_angle
                last_rx = now
                feedback_count += 1
                logger.write('rx', esc_id=esc_id, angle=new_angle, rotor_rpm=rotor_rpm,
                             output_rps=output_rps, current_raw=current_raw)
            if (now - last_rx < FEEDBACK_TIMEOUT_S and
                    abs(filtered_rotor_rpm) <= STATIONARY_LIMIT_ROTOR_RPM):
                ready_started = ready_started or now
                if now - ready_started >= 0.2:
                    break
            else:
                ready_started = None
            time.sleep(0.001)
        else:
            raise RuntimeError('静止したC610フィードバックを10秒以内に確認できません')

        if not arm:
            logger.write('observe', duration_s=duration)
            end = time.monotonic() + duration
            while time.monotonic() < end:
                now = time.monotonic()
                for received_id, new_angle, rotor_rpm, current_raw in bus.receive():
                    if received_id != esc_id:
                        continue
                    output_rps = rotor_rpm / (60.0 * gear_ratio)
                    filtered_rotor_rpm += 0.2 * (rotor_rpm - filtered_rotor_rpm)
                    if angle is not None:
                        accumulated_count += wrapped_angle_delta(new_angle, angle)
                    angle = new_angle
                    last_rx = now
                    feedback_count += 1
                    logger.write('rx', esc_id=esc_id, angle=new_angle, rotor_rpm=rotor_rpm,
                                 output_rps=output_rps, current_raw=current_raw)
                if now - last_rx >= FEEDBACK_TIMEOUT_S:
                    raise RuntimeError('C610フィードバックが50 ms以上停止しました')
                time.sleep(0.001)
            result.update(success=True, mode='observe')
            return result

        # The periodic control loop follows immediately; do not block reception here.
        bus.send_current(esc_id, 0.0)
        armed = True
        result['armed'] = True
        logger.write('armed', target_output_rps=target_rps, gear_ratio=gear_ratio,
                     target_rotor_rpm=target_rps * 60.0 * gear_ratio,
                     current_limit_a=current_limit, integral_limit_a=integral_limit,
                     kp_rotor=kp, ki_rotor=ki, ff_static_a=ff_static,
                     ff_speed_a_per_rpm=ff_speed, ramp_rps_s=ramp_rps_s,
                     overshoot_limit_percent=overshoot_limit_percent)
        controller = SpeedPI(kp, ki, current_limit, integral_limit=integral_limit,
                             ff_static=ff_static, ff_speed=ff_speed)
        ramped_target_rps = 0.0
        started = time.monotonic()
        previous_control = started
        next_control = started
        next_print = started
        while time.monotonic() - started < duration:
            now = time.monotonic()
            for received_id, new_angle, rotor_rpm, current_raw in bus.receive():
                if received_id != esc_id:
                    continue
                output_rps = rotor_rpm / (60.0 * gear_ratio)
                filtered_rotor_rpm += 0.2 * (rotor_rpm - filtered_rotor_rpm)
                if angle is not None:
                    accumulated_count += wrapped_angle_delta(new_angle, angle)
                angle = new_angle
                last_rx = now
                feedback_count += 1
                logger.write('rx', esc_id=esc_id, angle=new_angle, rotor_rpm=rotor_rpm,
                             output_rps=output_rps, current_raw=current_raw)
                if (target_rps != 0.0 and math.copysign(output_rps, target_rps) >
                        abs(target_rps) * (1.0 + overshoot_limit_percent / 100.0)):
                    bus.send_zero_repeated(esc_id, 3)
                    raise RuntimeError('raw速度が許容オーバーシュートを超えたため停止しました')
            if now - last_rx >= FEEDBACK_TIMEOUT_S:
                bus.send_zero_repeated(esc_id, 3)
                raise RuntimeError('C610フィードバックが50 ms以上停止したため停止しました')
            if abs(filtered_rotor_rpm) > MAX_TARGET_ROTOR_RPM:
                bus.send_zero_repeated(esc_id, 3)
                raise RuntimeError('モーター速度が12,000 rpmを超えたため停止しました')
            output_rps = filtered_rotor_rpm / (60.0 * gear_ratio)
            if (target_rps != 0.0 and math.copysign(output_rps, target_rps) >
                    abs(target_rps) * (1.0 + overshoot_limit_percent / 100.0)):
                bus.send_zero_repeated(esc_id, 3)
                raise RuntimeError('許容オーバーシュートを超えたため停止しました')
            if now >= next_control:
                dt = clamp(now - previous_control, 0.001, 0.050)
                if ramp_rps_s == 0.0:
                    ramped_target_rps = target_rps
                else:
                    step = ramp_rps_s * dt
                    ramped_target_rps += clamp(target_rps - ramped_target_rps, -step, step)
                target_rotor_rpm = ramped_target_rps * 60.0 * gear_ratio
                current_a = controller.step(target_rotor_rpm, filtered_rotor_rpm, dt)
                bus.send_current(esc_id, current_a)
                logger.write('control', target_output_rps=ramped_target_rps,
                             target_rotor_rpm=target_rotor_rpm,
                             measured_rotor_rpm=filtered_rotor_rpm,
                             measured_output_rps=filtered_rotor_rpm / (60.0 * gear_ratio),
                             current_a=current_a, p_current_a=controller.last_p,
                             i_current_a=controller.integral,
                             ff_current_a=controller.last_ff)
                previous_control = now
                next_control = max(next_control + CONTROL_PERIOD_S, now + 0.001)
            if now >= next_print:
                print(f'target={ramped_target_rps:+.2f} rps  '
                      f'speed={filtered_rotor_rpm / (60.0 * gear_ratio):+.2f} rps  '
                      f'motor={filtered_rotor_rpm:+.0f} rpm', flush=True)
                next_print = now + 0.1
            time.sleep(0.001)
        result.update(success=True, mode='speed_control',
                      final_output_rps=filtered_rotor_rpm / (60.0 * gear_ratio),
                      final_rotor_rpm=filtered_rotor_rpm,
                      accumulated_output_turns=accumulated_count / (8192.0 * gear_ratio))
        return result
    except KeyboardInterrupt:
        result['error'] = '操作者による中断'
        return result
    except Exception as error:
        result['error'] = str(error)
        return result
    finally:
        result['feedback_count'] = feedback_count
        if armed:
            try:
                bus.send_zero_repeated(esc_id)
                logger.write('stopped', reason=result.get('error', 'complete'))
            except Exception as error:
                result['success'] = False
                result['stop_error'] = str(error)
        try:
            port.write(b'C\r')
        except Exception:
            pass
        port.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', help='例: COM175。省略時はWeAct USB-CANを自動選択')
    parser.add_argument('--esc-id', type=int, choices=range(1, 9), default=1)
    target = parser.add_mutually_exclusive_group()
    target.add_argument('--target-output-rps', type=float,
                        help='減速後出力軸の目標回転数 [rev/s]')
    target.add_argument('--target-output-rpm', type=float,
                        help='互換用: 減速後出力軸の目標回転数 [rpm]')
    parser.add_argument('--gear-ratio', type=float, default=DEFAULT_GEAR_RATIO,
                        help='モーター回転数/出力軸回転数（既定3.3）')
    parser.add_argument('--current-limit', type=float, default=DEFAULT_CURRENT_LIMIT_A)
    parser.add_argument('--integral-limit', type=float, default=0.05,
                        help='積分項の絶対上限 [A]')
    parser.add_argument('--duration', type=float, default=3.0)
    parser.add_argument('--kp', type=float, default=0.00105, help='A/(モーターrpm)')
    parser.add_argument('--ki', type=float, default=0.00005, help='A/(モーターrpm*s)')
    parser.add_argument('--ff-static', type=float, default=0.13,
                        help='非ゼロ目標に加える符号付き定常FF [A]')
    parser.add_argument('--ff-speed', type=float, default=0.0000273,
                        help='目標モーターrpmに比例するFF [A/rpm]')
    parser.add_argument('--ramp-rps-s', type=float, default=DEFAULT_TARGET_RAMP_RPS_S)
    parser.add_argument('--overshoot-limit-percent', type=float, default=5.0,
                        help='超過時にゼロ電流へ移行する速度閾値 [%%]')
    parser.add_argument('--arm', action='store_true', help='静止確認後に電流指令を許可')
    parser.add_argument('--log-dir', type=Path)
    args = parser.parse_args()
    target_rps = (args.target_output_rps if args.target_output_rps is not None else
                  (args.target_output_rpm / 60.0 if args.target_output_rpm is not None else 0.0))
    try:
        validate_settings(target_rps=target_rps, gear_ratio=args.gear_ratio,
                          current_limit=args.current_limit,
                          integral_limit=args.integral_limit, duration=args.duration,
                          kp=args.kp, ki=args.ki, ff_static=args.ff_static,
                          ff_speed=args.ff_speed, ramp_rps_s=args.ramp_rps_s,
                          overshoot_limit_percent=args.overshoot_limit_percent,
                          arm=args.arm)
    except ValueError as error:
        parser.error(str(error))
    from serial.tools.list_ports import comports
    port = select_usb_can_port(args.port, list(comports()))
    if not port:
        parser.error('USB-CANが見つかりません。--portを指定してください')
    directory = args.log_dir or (Path(__file__).resolve().parents[1] / 'log' / 'c610_speed' /
                                 time.strftime('%Y%m%d_%H%M%S'))
    logger = JsonLog(directory)
    print(f'ログ: {directory}', flush=True)
    if args.arm:
        group = '1～4' if args.esc_id <= 4 else '5～8'
        print(f'注意: 電流指令はC610 ID {group}の未使用スロットにも0 Aを送ります。', flush=True)
    try:
        logger.write('config', port=port, esc_id=args.esc_id, arm=args.arm,
                     target_output_rps=target_rps, gear_ratio=args.gear_ratio,
                     current_limit_a=args.current_limit,
                     integral_limit_a=args.integral_limit, duration_s=args.duration,
                     kp_rotor=args.kp, ki_rotor=args.ki, ff_static_a=args.ff_static,
                     ff_speed_a_per_rpm=args.ff_speed, ramp_rps_s=args.ramp_rps_s,
                     overshoot_limit_percent=args.overshoot_limit_percent)
        result = run(port, args.esc_id, target_rps=target_rps, gear_ratio=args.gear_ratio,
                     current_limit=args.current_limit, integral_limit=args.integral_limit,
                     duration=args.duration, kp=args.kp, ki=args.ki,
                     ff_static=args.ff_static, ff_speed=args.ff_speed,
                     ramp_rps_s=args.ramp_rps_s,
                     overshoot_limit_percent=args.overshoot_limit_percent,
                     arm=args.arm, logger=logger)
        (directory / 'result.json').write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return 0 if result['success'] else 1
    finally:
        logger.close()


if __name__ == '__main__':
    raise SystemExit(main())
