"""V4専用RTTクライアント。診断、期限付きDuty駆動、設定と校正を担当する。"""
import argparse
import contextlib
import json
import math
from pathlib import Path
import socket
import struct
import threading
import time
import zlib
from axis_characterization import AxisSurvey, SurveyLimitReached, SETUP_FIELDS, validate_setup

HARDWARE = 0x34444344
VERSION = 3
AXIS = struct.Struct('<5f3i2I4f256h')
HEADER = struct.Struct('<4I')
SIZE = HEADER.size + 2 * AXIS.size
SAMPLE = struct.Struct('<4sBBHIIiHHII')
FIELDS = ('counts_per_turn', 'zero_trim_rad', 'mechanical_zero_rad', 'left_end_rad', 'right_end_rad',
          'magnetic_direction', 'encoder_direction', 'motor_direction', 'calibrated', 'range_measured',
          'kp', 'ki', 'kd', 'current_limit')


def unpack_settings(data):
    if len(data) != SIZE:
        raise ValueError('V3設定長が不正です')
    hw, offset, enabled, commissioned = HEADER.unpack_from(data)
    if hw != HARDWARE:
        raise ValueError('V4設定ではありません')
    axes = []
    for i in range(2):
        values = AXIS.unpack_from(data, HEADER.size + i * AXIS.size)
        axes.append(dict(zip(FIELDS, values[:14]), lut=list(values[14:])))
    return dict(hardware=hw, can_offset=offset, enabled_mask=enabled, commissioned=commissioned, axis=axes)


def pack_settings(s):
    if s['hardware'] != HARDWARE or s['can_offset'] not in (0, 16) or s['enabled_mask'] not in range(4) or s['commissioned'] not in (0, 1):
        raise ValueError('基板設定が不正です')
    result = HEADER.pack(s['hardware'], s['can_offset'], s['enabled_mask'], s['commissioned'])
    if len(s['axis']) != 2:
        raise ValueError('設定には2軸が必要です')
    for a in s['axis']:
        values = [a[k] for k in FIELDS]
        if not all(math.isfinite(v) for v in values) or len(a['lut']) != 256 or not 0 <= a['current_limit'] <= 2:
            raise ValueError('軸設定が不正です')
        result += AXIS.pack(*values, *a['lut'])
    return result


def decoded_snapshot(s):
    for key in ('battery',):
        s[key] = struct.unpack('<f', struct.pack('<I', s[key]))[0]
    for a in s['axis']:
        for key in ('magnetic', 'angle', 'duty', 'rpm'):
            a[key] = struct.unpack('<f', struct.pack('<I', a[key]))[0]
    s['isr_us'] = s['isr'] / 168
    s['isr_max_us'] = s['isr_max'] / 168
    return s


class Client:
    def __init__(self, host='127.0.0.1', port=19021):
        self.cancel = None
        self.host, self.port = host, port
        self.socket = socket.create_connection((host, port), timeout=2)
        self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.socket.settimeout(1)
        self.buffer = bytearray()
        self.sequence = 0
        try:
            self.info = self.request(0)
        except BaseException:
            self.close()
            raise
        if self.info.get('v') != VERSION or self.info.get('hw') != HARDWARE or self.info.get('axes') != 2 or self.info.get('settings_size') != SIZE:
            self.close()
            raise ValueError('V4/V3/2軸に対応したFWが必要です。旧GUIは使用できません')
        self.service = False
        self.last_heartbeat = 0

    def close(self):
        self.socket.close()

    def request(self, op, axis=0, argument=0, payload=''):
        if self.cancel is not None and self.cancel.is_set():
            raise InterruptedError('停止後は再接続してください')
        if axis not in (0, 1):
            raise ValueError('軸は0または1です')
        self.sequence += 1
        self.socket.sendall(f'D4 {self.sequence} {op} {axis} {argument} {payload}\n'.encode('ascii'))
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if self.cancel is not None and self.cancel.is_set():
                raise InterruptedError('操作を停止しました')
            while b'\n' in self.buffer:
                line, _, self.buffer = self.buffer.partition(b'\n')
                r = json.loads(line)
                if r.get('seq') != self.sequence:
                    continue
                if r.get('v') != VERSION or not r.get('ok'):
                    raise RuntimeError(r.get('error_text', 'FWが拒否しました'))
                return r
            data = self.socket.recv(4096)
            if not data:
                raise ConnectionError('RTTが切断されました')
            self.buffer.extend(data)
            if len(self.buffer) > 8192:
                raise ValueError('RTT応答が不正です')
        raise TimeoutError('RTT応答なし。再送で駆動を再開しません')

    def enter(self):
        self.request(2)
        self.service = True
        self.last_heartbeat = time.monotonic()

    def heartbeat(self):
        if self.service and time.monotonic() - self.last_heartbeat >= 0.1:
            self.request(3)
            self.last_heartbeat = time.monotonic()

    def stop(self):
        # Independent RTT DOWN1 reaches the control ISR even if command parsing stalls.
        with socket.create_connection((self.host, self.port + 1), timeout=1) as emergency:
            emergency.sendall(b'!')
        self.service = False

    @staticmethod
    def duty_arguments(duty, current):
        if not math.isfinite(duty) or not -0.8 <= duty <= 0.8:
            raise ValueError('Dutyは-0.8～+0.8です（例: 0.1 = 10%）')
        if not math.isfinite(current) or not 0.001 <= current <= 0.5:
            raise ValueError('電流上限は0.001～0.5 Aを明示指定してください')
        return round(duty * 1000), round(current * 1000)

    def begin_duty(self, axis, duty, current):
        self.duty_arguments(duty, current)
        if self.info.get('no_motor_test', 1) or self.info.get('debug_duty') != 1 or self.info.get('trial_guard') != 1:
            raise RuntimeError('通電制限対応FW（trial_guard=1、DUAL_NO_MOTOR_TEST=OFF）が必要です')
        self.request(14, argument=0)  # Discard CAN commands and retain passive monitoring.
        self.enter()
        self.request(5, axis)
        self.request(20, axis)  # Explicit permit; a refresh never grants another 3 s budget.
        self.duty_started = time.monotonic()
        self.send_duty(axis, duty, current)

    def begin_range(self, axis, first_travel_counts=0):
        if self.info.get('segmented_range') != 1 or self.info.get('no_motor_test', 1):
            raise RuntimeError('分割可動範囲測定対応FWが必要です')
        if not isinstance(first_travel_counts, int) or first_travel_counts < 0:
            raise ValueError('探索残量は非負のABカウントで指定してください')
        if first_travel_counts and self.info.get('range_budget') != 1:
            raise RuntimeError('探索残量のFW制限に対応していません')
        self.request(14, argument=0)
        self.enter()
        self.request(5, axis)
        self.request(21, axis, first_travel_counts) if first_travel_counts else self.request(21, axis)

    def begin_lut(self, axis):
        if not self.service or self.info.get('segmented_lut') != 1 or self.info.get('no_motor_test', 1):
            raise RuntimeError('同じ保守接続で範囲測定を完了し、分割LUT対応FWを使用してください')
        self.heartbeat()
        self.request(24, axis)

    def resume_range(self, axis):
        # Do not enter/select again: those operations discard measurement progress.
        if not self.service or self.info.get('segmented_range') != 1:
            raise RuntimeError('同じ接続で保守を維持している測定だけ再開できます')
        self.heartbeat()
        self.request(22, axis)

    def pause_range(self, axis):
        self.request(23, axis)

    def send_duty(self, axis, duty, current):
        milli, ma = self.duty_arguments(duty, current)
        self.request(19, axis, ma, str(milli))

    def drive_duty(self, axis, duty, current, seconds):
        if not math.isfinite(seconds) or not 0.1 <= seconds <= 3:
            raise ValueError('駆動時間は0.1～3秒です')
        try:
            self.begin_duty(axis, duty, current)
            end = self.duty_started + seconds
            while time.monotonic() < end:
                time.sleep(min(0.03, max(0, end-time.monotonic())))
                if time.monotonic() < end:
                    self.send_duty(axis, duty, current)
        finally:
            self.stop()

    def read_settings(self):
        parts = []
        for offset in range(0, SIZE, 32):
            self.heartbeat()
            r = self.request(9, argument=offset)
            if r['offset'] != offset:
                raise ValueError('設定読出し位置不一致')
            parts.append(bytes.fromhex(r['hex']))
        data = b''.join(parts)
        unpack_settings(data)
        return data

    def write_settings(self, data, axis):
        unpack_settings(data)
        self.enter()
        self.request(5, axis)
        uid = ':'.join(f'{v:x}' for v in self.info['uid'])
        self.request(10, axis, len(data), f'{uid}:{zlib.crc32(data):x}')
        for offset in range(0, len(data), 32):
            self.heartbeat()
            self.request(11, axis, offset, data[offset:offset+32].hex())
        self.request(12, axis)
        if self.read_settings() != data:
            raise RuntimeError('RAM読戻し不一致。保存しません')

    def backup(self, axis):
        return dict(hardware=HARDWARE, version=VERSION, uid=self.info['uid'], axis_id=axis,
                    settings=unpack_settings(self.read_settings()))

    def restore(self, backup, axis):
        if (backup.get('hardware'), backup.get('version'), backup.get('uid'), backup.get('axis_id')) != (HARDWARE, VERSION, self.info['uid'], axis):
            raise ValueError('UID・物理軸・形式版が一致しません')
        current = unpack_settings(self.read_settings())
        # Restore only the explicitly identified physical axis; retain board and other axis.
        current['axis'][axis] = backup['settings']['axis'][axis]
        self.write_settings(pack_settings(current), axis)

    def apply_calibration(self, candidate, axis, backup_path):
        if candidate.get('uid') != self.info['uid'] or candidate.get('axis_id') != axis or candidate.get('hardware') != HARDWARE or candidate.get('version') != VERSION:
            raise ValueError('候補のUID・物理軸・形式版が一致しません')
        target = candidate['settings']['axis'][axis]
        if not target['calibrated'] or not target['range_measured']:
            raise ValueError('LUTと可動範囲を測定済みの候補が必要です')
        before = self.backup(axis)
        path = Path(backup_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding='utf8')
        expected = json.loads(json.dumps(before['settings']))
        expected['axis'][axis] = target
        try:
            self.restore(candidate, axis)
            self.request(13, axis)
            self.request(4)
            self.service = False
            actual = self.read_settings()
            if actual != pack_settings(expected):
                raise RuntimeError('校正保存後の軸/基板設定が一致しません')
            return before, unpack_settings(actual)
        finally:
            self.stop()

    def configure_axis(self, axis, values, save=False, backup_path=None):
        validate_setup(values)
        values = {key: float(value) if key == 'counts_per_turn' else int(value) for key, value in values.items()}
        if self.info.get('trial_guard') != 1:
            raise ValueError('通電制限対応FWが必要です')
        settings = unpack_settings(self.read_settings())
        before = dict(hardware=HARDWARE, version=VERSION, uid=self.info['uid'], axis_id=axis,
                      settings=json.loads(json.dumps(settings)))
        if backup_path is not None:
            backup_path = Path(backup_path)
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding='utf8')
        target = settings['axis'][axis]
        changed = any(target[key] != value for key, value in values.items())
        if changed:
            target.update(values)
            target.update(calibrated=0, range_measured=0, zero_trim_rad=0, mechanical_zero_rad=0,
                          left_end_rad=-math.radians(380), right_end_rad=math.radians(380), lut=[0]*256)
        try:
            self.write_settings(pack_settings(settings), axis)
            if save:
                self.request(13, axis)
            self.request(4)
            self.service = False
        finally:
            self.stop()
        return before, {key: target[key] for key in SETUP_FIELDS}

    def start_survey(self, axis, duty, current):
        settings = unpack_settings(self.read_settings())['axis'][axis]
        survey = AxisSurvey(axis, duty, settings, self.info['uid'])
        self.begin_duty(axis, duty, current)
        survey.add(decoded_snapshot(self.request(1)), time.monotonic())
        return survey


class Recorder:
    def __init__(self, host, port, axis):
        self.socket = socket.create_connection((host, port + 2), timeout=2)
        # Discard the previous completed measurement before the explicit new LUT command.
        self.socket.settimeout(0.05)
        deadline = time.monotonic()+1
        while time.monotonic() < deadline:
            try:
                if not self.socket.recv(8192): raise ConnectionError('校正ストリーム切断')
            except socket.timeout:
                break
        self.socket.settimeout(0.1)
        self.axis = axis
        self.samples = []
        self.error = None
        self.stopped = threading.Event()
        self.completed = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        data = bytearray()
        previous = None
        try:
            while not self.stopped.is_set():
                try:
                    part = self.socket.recv(8192)
                except socket.timeout:
                    continue
                if not part:
                    raise ConnectionError('校正ストリーム切断')
                data.extend(part)
                while len(data) >= SAMPLE.size:
                    if data[:4] != b'D4S3':
                        del data[0]
                        continue
                    magic, axis, phase, _, seq, at, count, raw, _, errors, age = SAMPLE.unpack(data[:32])
                    del data[:32]
                    if (phase & 0x7f) not in (5,6,7,8) or axis != self.axis or age >= 20 or (previous is None and seq != 0) or (previous is not None and seq != (previous+1) & 0xffffffff):
                        raise ValueError('校正データの軸・鮮度・連番が不正です。候補を反映しません')
                    previous = seq
                    self.samples.append((at, count, raw, phase, at, errors))
                    if phase == 8: self.completed.set()
        except Exception as exc:
            if not self.stopped.is_set():
                self.error = exc

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=0.5)
        self.socket.close()


def fit_candidate(samples, settings, result, axis):
    from maintenance_protocol import fit_automatic_calibration
    if result['state'] != 8 or result['axis'] != axis:
        raise ValueError('同じ物理軸のLUT往復完了が必要です')
    old = dict(settings['axis'][axis], can_offset=settings['can_offset'], reserved=0)
    neutral = (result['first'] + ((result['second']-result['first']+2**31) % 2**32-2**31)//2 + 2**31) % 2**32-2**31
    indices = None
    if result.get('segmented'):
        from segmented_calibration import fit_indices
        indices = fit_indices(samples, old)
    fitted = fit_automatic_calibration(samples, old, result['neutral_raw'], result['first'], result['second'], neutral,
                                       neutral_sample_count=result['neutral_count'], sample_indices=indices)
    settings = json.loads(json.dumps(settings))
    settings['axis'][axis].update({k: fitted[k] for k in ('counts_per_turn', 'magnetic_direction', 'calibrated', 'lut',
                                                       'mechanical_zero_rad', 'left_end_rad', 'right_end_rad', 'range_measured')})
    return settings


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=19021)
    p.add_argument('--axis', type=int, choices=(0, 1), default=0)
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('info')
    monitor = sub.add_parser('monitor'); monitor.add_argument('--seconds', type=float, default=10); monitor.add_argument('--output', type=Path)
    for name in ('backup', 'restore'):
        sub.add_parser(name).add_argument('file', type=Path)
    cfg = sub.add_parser('configure')
    cfg.add_argument('--offset', type=int, choices=(0, 16))
    cfg.add_argument('--enabled-mask', type=int, choices=range(4))
    cfg.add_argument('--commissioned', type=int, choices=(0, 1))
    cfg.add_argument('--current', type=float)
    setup = sub.add_parser('axis-setup', help='選択軸の極性・CPRを読出し/変更する')
    setup.add_argument('--cpr', type=float)
    for name in ('motor', 'encoder', 'magnetic'):
        setup.add_argument('--'+name+'-direction', type=int, choices=(-1, 1))
    setup.add_argument('--save', action='store_true', help='RAM反映後にFlashへ保存する')
    survey = sub.add_parser('survey', help='段階2の記録付き短時間Duty試験')
    survey.add_argument('value', type=float)
    survey.add_argument('--current', type=float, required=True)
    survey.add_argument('--seconds', type=float, default=.35)
    survey.add_argument('--output', type=Path, required=True)
    sub.add_parser('stop')
    drive = sub.add_parser('duty', help='選択軸の期限付きDuty駆動（RAM設定のみ）')
    drive.add_argument('value', type=float, help='-0.8～0.8、0.1 = 10%%')
    drive.add_argument('--current', type=float, required=True, help='電流上限[A]、0.001～0.5')
    drive.add_argument('--seconds', type=float, default=1, help='駆動時間、0.1～3秒（既定1秒）')
    led = sub.add_parser('led'); led.add_argument('mask', type=int, choices=range(16))
    bus = sub.add_parser('can'); bus.add_argument('mode', choices=('monitor', 'active'))
    a = p.parse_args()
    with contextlib.closing(Client(a.host, a.port)) as c:
        if a.command == 'axis-setup':
            values = {key: getattr(a, 'cpr' if key == 'counts_per_turn' else key) for key in SETUP_FIELDS}
            values = {key: value for key, value in values.items() if value is not None}
            if not values and not a.save:
                settings = unpack_settings(c.read_settings())['axis'][a.axis]
                print(json.dumps({key: settings[key] for key in SETUP_FIELDS}))
            else:
                backup = Path(__file__).resolve().parents[1]/'log'/'axis_setup'/f'M{a.axis}_{time.time_ns()}.json'
                _, values = c.configure_axis(a.axis, values, save=a.save, backup_path=backup)
                print(json.dumps(dict(settings=values, saved=a.save, backup=str(backup))))
        elif a.command == 'survey':
            if not math.isfinite(a.seconds) or not .1 <= a.seconds <= 3:
                raise ValueError('試験時間は0.1～3秒です')
            record = None
            completed, reason = False, 'interrupted'
            try:
                record = c.start_survey(a.axis, a.value, a.current)
                end = c.duty_started+a.seconds
                while time.monotonic() < end:
                    c.send_duty(a.axis, a.value, a.current)
                    record.add(decoded_snapshot(c.request(1)), time.monotonic())
                    time.sleep(.005)
                completed, reason = True, 'duration'
            except SurveyLimitReached:
                completed, reason = True, 'travel_limit'
            except Exception as e:
                reason = str(e)
                raise
            finally:
                try:
                    c.stop()
                finally:
                    if record:
                        report = record.report(completed, reason)
                        a.output.parent.mkdir(parents=True, exist_ok=True)
                        a.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
                        print(json.dumps(report['summary']))
        elif a.command == 'duty':
            c.drive_duty(a.axis, a.value, a.current, a.seconds)
        elif a.command == 'info':
            print(json.dumps(c.info, ensure_ascii=False))
        elif a.command == 'led':
            c.request(18, argument=a.mask)
        elif a.command == 'can':
            c.request(14, argument=int(a.mode == 'active'))
            print('CANモード変更。両軸の指令・角度基準は破棄しました。リセット後は監視専用へ戻ります')
        elif a.command == 'monitor':
            output = a.output.open('w', encoding='utf8') if a.output else None
            try:
                end = time.monotonic() + a.seconds
                while time.monotonic() < end:
                    row = json.dumps(decoded_snapshot(c.request(1)), ensure_ascii=False)
                    print(row)
                    if output: output.write(row+'\n'); output.flush()
                    time.sleep(0.05)
            finally:
                if output: output.close()
        elif a.command == 'backup':
            a.file.write_text(json.dumps(c.backup(a.axis), ensure_ascii=False, indent=2), encoding='utf8')
        elif a.command == 'restore':
            try:
                c.restore(json.loads(a.file.read_text(encoding='utf8')), a.axis)
                c.request(13, a.axis)
                c.request(4)
                c.service = False
            finally:
                c.stop()
        elif a.command == 'configure':
            try:
                settings = unpack_settings(c.read_settings())
                for name in ('can_offset', 'enabled_mask', 'commissioned'):
                    value = getattr(a, 'offset' if name == 'can_offset' else name)
                    if value is not None: settings[name] = value
                if a.current is not None:
                    if not math.isfinite(a.current) or not 0 <= a.current <= .5:
                        raise ValueError('段階試験の電流設定は0～0.5 Aです')
                    settings['axis'][a.axis]['current_limit'] = a.current
                c.write_settings(pack_settings(settings), a.axis)
                c.request(13, a.axis)
                c.request(4)
                c.service = False
                print('V3設定保存完了。CAN offsetは次回リセットから反映。CAN能動動作は自動開始しません')
            finally:
                c.stop()
        else:
            c.stop()


if __name__ == '__main__':
    main()
