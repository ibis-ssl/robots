"""G474のduty・電流リミット・FW角度制御と計測表示を行うCAN GUI。"""
import argparse
import math
import queue
import struct
import threading
import time
import tkinter as tk
from tkinter import ttk
from angle_plots import AnglePlots

STATES = ('IDLE', 'DUTY', 'ANGLE', 'INITIALIZING', 'MAINTENANCE', 'UPDATING', 'FAULT')
INITIALIZATION = ('UNINITIALIZED', 'IN_PROGRESS', 'COMPLETE', 'FAILED', 'INTERRUPTED')
DEFAULT_DUTY_LIMIT = 0.4
MAX_DUTY_LIMIT = 0.8
DEFAULT_CURRENT_LIMIT_A = 0.9
CURRENT_LIMIT_MAX_A = 2.2
ANGLE_TARGET_LIMIT_RAD = math.radians(370.0)


def select_usb_can_port(requested, ports):
    if requested:
        return requested
    candidates = [p.device for p in ports if p.vid == 0x0483 and p.pid == 0x5740
                  and (p.serial_number or '').startswith('AA')]
    return candidates[0] if candidates else ''


def slcan_frame(node, base_id, data):
    if node not in (0, 1) or len(data) > 8:
        raise ValueError('node/length out of range')
    return f't{base_id + node * 16:03X}{len(data)}{data.hex().upper()}\r'.encode('ascii')


def command_line(node, duty):
    if not math.isfinite(duty) or abs(duty) > 1.0:
        raise ValueError('duty out of range')
    return slcan_frame(node, 0x400, struct.pack('<f', duty))


def current_limit_line(node, current_limit):
    if not math.isfinite(current_limit) or not 0 <= current_limit <= CURRENT_LIMIT_MAX_A:
        raise ValueError('current limit out of range')
    return slcan_frame(node, 0x406, struct.pack('<f', current_limit))


def homing_line(node):
    return slcan_frame(node, 0x408, bytes.fromhex('01 00 00 00 00'))


def reset_line(node):
    return slcan_frame(node, 0x408, bytes.fromhex('02 00 00 00 00'))


ERROR_NAMES = {0: 'エラーなし', 1: 'CAN受信あふれ / Bus-off',
               2: '磁気エンコーダー更新停止', 3: 'エンコーダー間の不一致',
               4: '原点探索失敗', 5: '校正不成立', 6: '制御周期遅延'}


def error_text(code):
    return f"{code}: {ERROR_NAMES.get(code, '未定義のエラー')}"


def angle_line(node, target_rad):
    if not math.isfinite(target_rad) or abs(target_rad) > ANGLE_TARGET_LIMIT_RAD:
        raise ValueError('target angle out of range')
    return slcan_frame(node, 0x409, struct.pack('<f', target_rad))


def decode(line, node):
    # Classic standard data; an optional four-hex-digit adapter timestamp.
    try:
        if node not in (0, 1) or not line.startswith(b't') or len(line) < 5:
            return None
        ident, length = int(line[1:4], 16), int(line[4:5], 16)
        end = 5 + length * 2
        if ident > 0x7ff or length > 8 or len(line) not in (end, end + 4):
            return None
        if len(line) == end + 4:
            int(line[end:], 16)
        offset = ident - (0x400 + node * 16)
        fmt = {1: '<fi', 2: '<ff', 3: '<f', 4: '<f',
               11: '<BBBBHH', 12: '<HHf'}.get(offset)
        if not fmt or struct.calcsize(fmt) != length:
            return None
        return offset, struct.unpack(fmt, bytes.fromhex(line[5:end].decode('ascii')))
    except (ValueError, UnicodeError, struct.error):
        return None


class Controller:
    """単発初期化と100 ms期限の通常指令を管理する。状態監視は300 ms。"""
    def __init__(self, node, limit):
        self.node, self.limit = node, limit
        self.mode, self.duty = 'idle', 0.0
        self.current_limit = DEFAULT_CURRENT_LIMIT_A
        self.status, self.status_at = None, -math.inf
        self.angle, self.angle_at = math.nan, -math.inf
        self.homed, self.fw_control_mode = False, 0
        self.target_angle = 0.0
        self.sine_started = 0.0
        self.step_started = 0.0
        self.note = '受信待ち（モーター指令は未送信）'

    def stop(self, reason='停止要求'):
        self.mode, self.duty, self.note = 'idle', 0.0, reason
        return command_line(self.node, 0.0)

    def status_fresh(self, now):
        return now - self.status_at < 0.3

    def request(self, action, value, now):
        if action == 'reset':
            self.mode, self.duty, self.homed = 'idle', 0.0, False
            self.target_angle, self.sine_started = 0.0, 0.0
            self.step_started = 0.0
            self.status, self.status_at = None, -math.inf
            self.angle, self.angle_at = math.nan, -math.inf
            self.current_limit = CURRENT_LIMIT_MAX_A
            self.note = 'MCUリセットを1回送信（受領保証なし）。電流リミットは起動値2.2 Aに戻ります。'
            return reset_line(self.node)
        if action == 'stop':
            return self.stop()
        if action == 'limit':
            frame = current_limit_line(self.node, value)
            self.current_limit = value
            return frame
        if not self.status_fresh(now):
            raise ValueError('新しいFW状態を受信してから操作してください。')
        if self.fw_control_mode in (4, 5, 6):
            raise ValueError('保守・更新・異常状態では運転できません。')
        if action == 'duty':
            if not math.isfinite(value) or abs(value) > self.limit:
                raise ValueError(f'dutyを±{self.limit:g}以内で指定してください。')
            self.mode, self.duty = 'manual', value
            self.note = 'ドラッグ中はdutyを継続送信'
            return command_line(self.node, value)
        if action == 'home':
            if self.mode == 'homing' or (self.status and self.status[1] == 1):
                raise ValueError('初期化は既に実行中です。')
            self.mode, self.homed = 'homing', False
            self.note = '初期化を1回送信。FWは自律動作（受領保証なし）'
            return homing_line(self.node)
        if action in ('angle', 'sine', 'step'):
            if not self.homed:
                raise ValueError('角度基準が有効になってから指令してください。')
            if action == 'step':
                self.step_started = now
                self.mode, self.target_angle = 'step', 0.0
                self.note = '角度切替 0° → 90° → −90° / 各1秒（停止・Escで終了）'
                return angle_line(self.node, 0.0)
            if action == 'sine':
                self.sine_started = now
                self.mode, self.target_angle = 'sine', 0.0
                self.note = '正弦波角度制御 ±360° / 周期3秒（停止・Escで終了）'
                return angle_line(self.node, 0.0)
            frame = angle_line(self.node, value)
            self.mode, self.target_angle = 'angle', value
            self.note = 'FW角度制御中'
            return frame
        return None

    def receive(self, status, now):
        self.status, self.status_at = status, now
        self.fw_control_mode, initialization, active, flags, error, detail = status
        self.homed = bool(flags & 0x80)
        if self.mode in ('manual', 'angle', 'sine', 'step') and self.fw_control_mode in (4, 5, 6):
            return self.stop('FWが保守・更新・異常状態へ移行')
        if self.mode in ('angle', 'sine', 'step') and not self.homed:
            return self.stop('角度基準が無効になったため停止')
        if self.mode == 'homing' and initialization in (2, 3, 4):
            self.mode = 'idle'
            self.note = '現在の初期化状態: ' + INITIALIZATION[initialization] + '（操作受領の保証ではありません）'
        return None

    def receive_angle(self, angles, now):
        self.angle, self.angle_at = angles[1], now

    def relative_angle(self):
        return self.angle if math.isfinite(self.angle) else None

    def tick(self, now, ui_alive):
        if self.mode in ('idle', 'homing'):
            # Homing is autonomous; no heartbeat and no automatic retries.
            return None
        if not ui_alive or not self.status_fresh(now):
            return self.stop('画面または状態受信が途絶えたため停止')
        if self.mode == 'step':
            self.target_angle = (0.0, math.pi/2, -math.pi/2)[int(now-self.step_started) % 3]
            return angle_line(self.node, self.target_angle)
        if self.mode == 'sine':
            self.target_angle = math.tau * math.sin(math.tau * ((now-self.sine_started) % 3.0) / 3.0)
            return angle_line(self.node, self.target_angle)
        if self.mode == 'angle':
            return angle_line(self.node, self.target_angle)
        return command_line(self.node, self.duty)


class Worker(threading.Thread):
    def __init__(self, port, node, limit, *, recorder=None):
        super().__init__(daemon=True)
        self.port_name, self.node = port, node
        self.recorder = recorder
        self.control = Controller(node, limit)
        self.requests = queue.Queue(maxsize=16)
        self.quit = threading.Event()
        self.emergency = threading.Event()
        self.reset_requested = threading.Event()
        self.heartbeat = time.monotonic()
        self.lock = threading.Lock()
        self.view = {'link': '接続中', 'values': {}, 'mode': 'idle', 'note': ''}

    def record(self, event, **values):
        if self.recorder is not None:
            self.recorder(event, **values)

    def publish(self, **values):
        with self.lock:
            self.view.update(values)

    def initialize(self, port):
        # Match CANRush adapter.rs: H0 is rejected by the verified V1 firmware.
        for command in (b'C\r', b'M0\r', b'A0\r', b'S8\r', b'O\r'):
            port.write(command)
            deadline, line = time.monotonic() + 0.5, bytearray()
            while time.monotonic() < deadline:
                byte = port.read(1)
                if byte == b'\x07':
                    if command == b'C\r':
                        break
                    raise RuntimeError(f'アダプタが拒否: {command!r}')
                if byte == b'\r':
                    if not line:
                        break
                    line.clear()
                else:
                    line.extend(byte)
                if len(line) > 512:
                    raise RuntimeError('SLCAN初期化応答異常')
                if not byte:
                    time.sleep(0.001)
            else:
                raise RuntimeError(f'初期化応答タイムアウト: {command!r}')

    def run(self):
        import serial
        port, buffer = None, bytearray()
        values, next_tx = {}, time.monotonic()
        initial_limit_pending = True

        try:
            port = serial.Serial(self.port_name, 1000000, timeout=0, write_timeout=0.05)
            self.initialize(port)
            self.publish(link=f'{self.port_name} / CAN 1 Mbps')

            def transmit(frame):
                if frame is not None:
                    if port.write(frame) != len(frame):
                        raise RuntimeError('シリアル書き込み不完全')
                    self.record('tx', frame=frame.decode('ascii').strip())

            while not self.quit.is_set():
                now = time.monotonic()
                # Bounded reads prevent receive traffic from starving stop/keepalive.
                chunk = port.read(min(max(port.in_waiting, 1), 4096))
                for byte in chunk:
                    if byte == 7:
                        raise RuntimeError('アダプタ送信エラー(BEL)。停止して接続し直してください。')
                    if byte == 13:
                        if not buffer or buffer in (b'z', b'Z'):
                            pass
                        else:
                            decoded = decode(bytes(buffer), self.node)
                            if decoded:
                                offset, data = decoded
                                self.record('rx', offset=offset, data=data)
                                values[offset] = (data, now)
                                if offset == 11:
                                    transmit(self.control.receive(data, now))
                                elif offset == 2:
                                    self.control.receive_angle(data, now)
                        buffer.clear()
                    elif byte != 10:
                        buffer.append(byte)
                        if len(buffer) > 512:
                            raise RuntimeError('SLCAN受信行が長すぎます')
                if self.reset_requested.is_set():
                    self.reset_requested.clear()
                    self.emergency.clear()
                    while not self.requests.empty():
                        self.requests.get_nowait()
                    transmit(self.control.request('reset', None, now))
                    values.clear()
                    initial_limit_pending = False
                    next_tx = now + 0.002
                elif self.emergency.is_set():
                    self.emergency.clear()
                    while not self.requests.empty():
                        self.requests.get_nowait()
                    transmit(self.control.stop())
                    next_tx = now + 0.002
                else:
                    request_sent = False
                    if initial_limit_pending:
                        transmit(self.control.request('limit', DEFAULT_CURRENT_LIMIT_A, now))
                        request_sent = True
                        initial_limit_pending = False
                        next_tx = now + 0.002
                    else:
                        try:
                            action, value = self.requests.get_nowait()
                        except queue.Empty:
                            pass
                        else:
                            try:
                                transmit(self.control.request(action, value, now))
                                if action == 'limit':
                                    initial_limit_pending = False
                                request_sent = True
                                next_tx = now + 0.002
                            except ValueError as error:
                                self.control.note = str(error)
                                self.record('command_error', message=str(error))
                    if not request_sent and now >= next_tx:
                        transmit(self.control.tick(now, now - self.heartbeat < 0.25))
                        next_tx = now + 0.002  # Never catch up by bursting old commands.
                self.publish(values=dict(values), mode=self.control.mode, note=self.control.note,
                             fw_control_mode=self.control.fw_control_mode,
                             homed=self.control.homed,
                             relative_angle=self.control.relative_angle(),
                             target_angle=self.control.target_angle,
                             duty=self.control.duty)
                self.quit.wait(0.001)
        except Exception as error:
            self.record('transport_error', message=str(error))
            self.publish(link=f'接続終了: {error}')
        finally:
            if port is not None and port.is_open:
                try:
                    # Receive-only sessions must not send motor commands on close.
                    if self.control.mode != 'idle':
                        transmit(self.control.stop('終了時停止'))
                    port.write(b'C\r')
                except Exception:
                    pass  # Firmware's 100 ms command watchdog remains the fallback.
                port.close()
            self.publish(mode='idle')
            with self.lock:
                if not self.view['link'].startswith('接続終了:'):
                    self.view['link'] = '切断済み'


def main():
    parser = argparse.ArgumentParser(description='G474 duty check GUI (WeAct SLCAN, 1 Mbps)')
    parser.add_argument('--port', help='e.g. COM175; otherwise choose in GUI')
    parser.add_argument('--node', type=int, choices=(0, 1), default=0)
    parser.add_argument('--limit', type=float, default=DEFAULT_DUTY_LIMIT,
                        help='PC duty limit (default 0.4, max 0.8)')
    args = parser.parse_args()
    if not math.isfinite(args.limit) or not 0 < args.limit <= MAX_DUTY_LIMIT:
        parser.error('--limit must be >0 and <=0.8')
    from serial.tools.list_ports import comports
    ports = list(comports())
    root = tk.Tk()
    root.title('G474 CAN check')
    root.geometry('1380x980')
    root.minsize(1280, 920)
    worker = None
    port_var = tk.StringVar(value=select_usb_can_port(args.port, ports))
    duty_var = tk.StringVar(value='0.0')
    limit_var = tk.StringVar(value=f'{DEFAULT_CURRENT_LIMIT_A:.2f}')
    angle_var = tk.StringVar(value='0.0')
    message = tk.StringVar(value='接続後、電流リミット0.9 Aを自動設定します。角度初期化は明示操作で開始します。')
    drag_target = None
    limit_drag_target = None
    angle_drag_target = None
    duty_dragging = False
    suppressed_slider_value = None
    suppressed_limit_slider_value = None
    suppressed_angle_slider_value = None
    plots = AnglePlots(root)
    plots.pack(side='right', fill='both', expand=True)
    panel = ttk.Frame(root, padding=12)
    panel.pack(side='left', fill='both')
    ttk.Label(panel, text=f'Node {args.node} / ID 0x{0x400 + args.node * 16:03X} / PC duty上限 ±{args.limit:g}').pack(anchor='w')
    row = ttk.LabelFrame(panel, text='接続', padding=8)
    row.pack(fill='x', pady=8)
    port_box = ttk.Combobox(row, textvariable=port_var, values=[p.device for p in ports], width=18)
    port_box.pack(side='left')
    ttk.Button(row, text='再検出', command=lambda: port_box.configure(values=[p.device for p in comports()])).pack(side='left', padx=4)

    def connect():
        nonlocal worker
        if worker and worker.is_alive():
            message.set('接続済みです。')
            return
        if not port_var.get().strip():
            message.set('USB-CANのCOMポートを選択してください。')
            return
        plots.clear()
        worker = Worker(port_var.get().strip(), args.node, args.limit)
        worker.start()

    def set_slider(value):
        nonlocal suppressed_slider_value
        suppressed_slider_value = float(value)
        slider.set(value)

    def set_limit_slider(value):
        nonlocal suppressed_limit_slider_value
        suppressed_limit_slider_value = float(value)
        limit_slider.set(value)

    def set_angle_slider(value):
        nonlocal suppressed_angle_slider_value
        suppressed_angle_slider_value = float(value)
        angle_slider.set(value)

    def request(action):
        nonlocal drag_target, limit_drag_target, angle_drag_target, duty_dragging
        if not worker or not worker.is_alive():
            message.set('先に接続してください。')
            return
        if action == 'reset':
            plots.clear()
            drag_target = limit_drag_target = angle_drag_target = None
            duty_dragging = False
            duty_var.set('0.0')
            set_slider(0.0)
            angle_var.set('0.0')
            set_angle_slider(0.0)
            limit_var.set(str(CURRENT_LIMIT_MAX_A))
            set_limit_slider(CURRENT_LIMIT_MAX_A)
            for value in telemetry_values.values():
                value.set('--')
            worker.reset_requested.set()
            return
        if action == 'stop':
            drag_target = None
            angle_drag_target = None
            duty_dragging = False
            worker.emergency.set()
            duty_var.set('0.0')
            set_slider(0.0)
            return
        try:
            if action in ('home', 'sine', 'step'):
                drag_target = angle_drag_target = None
                duty_dragging = False
                worker.requests.put_nowait((action, None))
                return
            if action == 'limit':
                value = float(limit_var.get())
                if not math.isfinite(value) or not 0 <= value <= CURRENT_LIMIT_MAX_A:
                    raise ValueError()
                worker.requests.put_nowait((action, value))
                set_limit_slider(value)
                return
            if action == 'angle':
                value = float(angle_var.get())
                if not math.isfinite(value) or abs(value) > 370.0:
                    raise ValueError()
                worker.requests.put_nowait((action, math.radians(value)))
                return
            value = float(duty_var.get())
            if not math.isfinite(value) or abs(value) > args.limit:
                raise ValueError()
            worker.requests.put_nowait((action, value))
            set_slider(value)
        except (ValueError, queue.Full):
            if action == 'limit':
                message.set(f'電流リミットは0～{CURRENT_LIMIT_MAX_A:g} Aの数値で指定してください。')
            elif action == 'angle':
                message.set('角度指令は±370°以内の数値で指定してください。')
            elif action in ('home', 'sine', 'step'):
                message.set('角度初期化／自動角度運転の開始要求を送れませんでした。')
            else:
                message.set(f'dutyは±{args.limit:g}以内の数値。連続操作は控えてください。')

    def disconnect():
        nonlocal drag_target, limit_drag_target, angle_drag_target, duty_dragging
        drag_target = None
        limit_drag_target = None
        angle_drag_target = None
        duty_dragging = False
        if worker:
            worker.quit.set()
        duty_var.set('0.0')
        set_slider(0.0)

    ttk.Button(row, text='接続（受信開始）', command=connect).pack(side='left', padx=8)
    ttk.Button(row, text='切断', command=disconnect).pack(side='left')
    ttk.Button(row, text='MCUリセット（エラー解除）', command=lambda: request('reset')).pack(side='left', padx=8)
    ttk.Button(row, text='停止 / duty=0', command=lambda: request('stop')).pack(side='right')
    duty_page = ttk.Frame(panel, padding=8)
    duty_page.pack(fill='both', expand=True, pady=8)
    telemetry = ttk.LabelFrame(duty_page, text='フィードバック（磁気角で補正した角度基準）', padding=8)
    telemetry.pack(fill='x', pady=8)
    telemetry_values = {}
    for index, label in enumerate(('FW状態', '初期化状態', '有効フラグ', 'モーターcount', 'MA732 [rad]', '基準角度 [rad]', '電圧 [V]', '電流 [A]', '温度 [℃]', 'エラー / detail', '初期化角度 [deg]', '目標角度 [deg]')):
        value = tk.StringVar(value='--')
        telemetry_values[label] = value
        r, c = divmod(index, 3)
        ttk.Label(telemetry, text=label).grid(row=r * 2, column=c, sticky='w', padx=8, pady=(4, 0))
        ttk.Label(telemetry, textvariable=value, width=27, wraplength=245, font=('Consolas', 11)).grid(row=r * 2 + 1, column=c, sticky='w', padx=8)
    control = ttk.LabelFrame(duty_page, text='操作（duty直接指令）', padding=8)
    control.pack(fill='x', pady=8)
    def dragged(value):
        nonlocal drag_target, suppressed_slider_value
        value = float(value)
        if suppressed_slider_value is not None:
            suppressed = suppressed_slider_value
            suppressed_slider_value = None
            if abs(value - suppressed) < 0.0005:
                return
        duty_var.set(f'{value:.3f}')
        if duty_dragging and worker and worker.is_alive():
            drag_target = value

    def duty_pressed(event):
        nonlocal duty_dragging
        duty_dragging = True
        root.after_idle(lambda: dragged(slider.get()))

    def duty_released(event):
        nonlocal duty_dragging, drag_target
        if not duty_dragging:
            return
        duty_dragging = False
        drag_target = None
        if worker and worker.is_alive():
            worker.emergency.set()
        # Scaleのclass bindingより後に実行し、リリース位置で値が戻ることを防ぐ。
        root.after_idle(lambda: (duty_var.set('0.0'), set_slider(0.0)))

    operations = ttk.Frame(control)
    operations.pack(side='left', fill='x', expand=True)
    ttk.Label(operations, text='スライダーをマウスで押している間だけdutyを直接送信します。\n0.2 = 20%、負値で逆方向。離すと直ちにduty=0へ戻ります。').pack(anchor='w')
    entry_row = ttk.Frame(operations)
    entry_row.pack(fill='x', pady=4)
    ttk.Label(entry_row, text='指令duty:').pack(side='left', padx=(0, 4))
    ttk.Label(entry_row, textvariable=duty_var, width=8).pack(side='left')
    slider = tk.Scale(operations, from_=-args.limit, to=args.limit, resolution=0.001, orient='horizontal', length=420, command=dragged)
    slider.pack(fill='x')
    slider.bind('<ButtonPress-1>', duty_pressed)
    slider.bind('<ButtonRelease-1>', duty_released)
    root.bind('<ButtonRelease-1>', duty_released, add='+')
    ttk.Label(operations, text='ドラッグ中は最大20回/秒で反映。マウスを離すと停止します。').pack(anchor='w')
    ttk.Button(operations, text='停止 / duty=0（Esc）', command=lambda: request('stop')).pack(anchor='w', pady=4)

    current_limit = ttk.LabelFrame(duty_page, text='電流リミット', padding=8)
    current_limit.pack(fill='x', pady=8)

    def limit_dragged(value):
        nonlocal limit_drag_target, suppressed_limit_slider_value
        value = float(value)
        if suppressed_limit_slider_value is not None:
            suppressed = suppressed_limit_slider_value
            suppressed_limit_slider_value = None
            if abs(value - suppressed) < 0.005:
                return
        limit_var.set(f'{value:.2f}')
        if worker and worker.is_alive():
            limit_drag_target = value

    ttk.Label(current_limit, text='電流上限 0～2.20 A。ドラッグは常に即時反映します。').pack(anchor='w')
    limit_entry = ttk.Frame(current_limit)
    limit_entry.pack(fill='x', pady=4)
    ttk.Label(limit_entry, text='電流上限 [A]:').pack(side='left', padx=(0, 4))
    ttk.Entry(limit_entry, textvariable=limit_var, width=8).pack(side='left')
    ttk.Button(limit_entry, text='電流リミット適用', command=lambda: request('limit')).pack(side='left')
    limit_slider = tk.Scale(current_limit, from_=0.0, to=CURRENT_LIMIT_MAX_A, resolution=0.01,
                            orient='horizontal', length=420, command=limit_dragged)
    limit_slider.pack(fill='x')
    set_limit_slider(DEFAULT_CURRENT_LIMIT_A)

    angle_control = ttk.LabelFrame(duty_page, text='角度初期化・角度指令（FW側制御）', padding=8)
    angle_control.pack(fill='x', pady=8)
    ttk.Label(angle_control, text='FWは単発指令で自律初期化します。機械端判明後から角度指令が有効です。').pack(anchor='w')
    angle_entry = ttk.Frame(angle_control)
    angle_entry.pack(fill='x', pady=4)
    ttk.Button(angle_entry, text='角度初期化開始', command=lambda: request('home')).pack(side='left')
    ttk.Label(angle_entry, text='目標角度 [deg]:').pack(side='left', padx=(16, 4))
    ttk.Entry(angle_entry, textvariable=angle_var, width=8).pack(side='left')
    ttk.Button(angle_entry, text='角度指令開始', command=lambda: request('angle')).pack(side='left')
    ttk.Button(angle_entry, text='角度制御停止', command=lambda: request('stop')).pack(side='left', padx=4)

    def angle_dragged(value):
        nonlocal angle_drag_target, suppressed_angle_slider_value
        value = float(value)
        if suppressed_angle_slider_value is not None:
            suppressed = suppressed_angle_slider_value
            suppressed_angle_slider_value = None
            if abs(value-suppressed) < 0.5:
                return
        angle_var.set(f'{value:.1f}')
        if worker and worker.is_alive():
            angle_drag_target = value

    angle_slider = tk.Scale(angle_control, from_=-370.0, to=370.0, resolution=1.0,
                            orient='horizontal', length=420, command=angle_dragged)
    angle_slider.pack(fill='x')
    ttk.Button(angle_control, text='正弦波開始（±360°・周期3秒）', command=lambda: request('sine')).pack(anchor='w', pady=4)
    ttk.Button(angle_control, text='角度切替開始（0° → 90° → −90°・各1秒）', command=lambda: request('step')).pack(anchor='w', pady=4)
    ttk.Label(angle_control, text='角度基準が有効になった後はスライダーを即時反映し、マウスを離しても目標角度を保持します。').pack(anchor='w')
    ttk.Label(panel, textvariable=message, wraplength=720).pack(anchor='w')
    display = tk.StringVar()
    ttk.Label(panel, textvariable=display, justify='left', wraplength=800).pack(anchor='w', pady=8)
    ttk.Label(panel, text='終了・切断時は運転中なら停止送信。初期化中は機構が動くため、物理的な非常停止手段と可動域を確保してください。', wraplength=800).pack(anchor='w')
    root.bind('<Escape>', lambda event: request('stop'))

    def refresh():
        nonlocal drag_target, limit_drag_target, angle_drag_target
        if worker:
            worker.heartbeat = time.monotonic()
            with worker.lock:
                view = dict(worker.view)
            now, lines = time.monotonic(), [view['link'], f"PC: {view['mode']}   {view['note']}"]
            if drag_target is not None:
                target, drag_target = drag_target, None
                try:
                    worker.requests.put_nowait(('duty', target))
                except queue.Full:
                    worker.emergency.set()
            if limit_drag_target is not None:
                target, limit_drag_target = limit_drag_target, None
                try:
                    worker.requests.put_nowait(('limit', target))
                except queue.Full:
                    message.set('電流リミット指令キューが一杯です。')
            if angle_drag_target is not None:
                target, angle_drag_target = angle_drag_target, None
                try:
                    worker.requests.put_nowait(('angle', math.radians(target)))
                except queue.Full:
                    message.set('角度指令キューが一杯です。')
            for offset in (11, 1, 2, 3, 4, 12):
                item = view['values'].get(offset)
                if not item:
                    continue
                data, stamp = item
                age = now - stamp
                stale = ' STALE' if age >= (0.3 if offset in (4, 11, 12) else 0.1) else ''
                if offset == 11:
                    mode, init, active, flags, error, detail = data
                    telemetry_values['FW状態'].set((STATES[mode] if mode < len(STATES) else str(mode)) + stale)
                    telemetry_values['初期化状態'].set((INITIALIZATION[init] if init < len(INITIALIZATION) else str(init)) + stale)
                    telemetry_values['有効フラグ'].set(f'0x{flags:02X} / {age * 1000:.0f} ms' + stale)
                    telemetry_values['エラー / detail'].set(f'{error_text(error)} / detail={detail}' + stale)
                elif offset == 12:
                    lines.append(f'エラー発生元={data[0]} エラー={error_text(data[1])} 関連値={data[2]:g}' + stale)
                else:
                    keys = {1: ('電流 [A]', 'モーターcount'), 2: ('MA732 [rad]', '基準角度 [rad]'),
                            3: ('電圧 [V]',), 4: ('温度 [℃]',)}
                    for key, value in zip(keys[offset], data):
                        text = str(value) if key == 'モーターcount' else (f'{value:.6g}' if math.isfinite(value) else 'INVALID')
                        telemetry_values[key].set(text + stale)
            relative = view.get('relative_angle')
            telemetry_values['初期化角度 [deg]'].set(
                '--' if relative is None else f'{math.degrees(relative):+.2f}' + ('' if view.get('homed') else '（基準無効）'))
            telemetry_values['目標角度 [deg]'].set(
                f'{math.degrees(view.get("target_angle", 0.0)):+.1f}')
            display.set('\n'.join(lines))
            if worker.reset_requested.is_set():
                plots.clear()
            else:
                plots.update_view(now, view, worker.is_alive())
        else:
            plots.update_view(time.monotonic(), {}, False)
        root.after(50, refresh)

    def close():
        if worker and worker.is_alive():
            worker.quit.set()
            worker.join(timeout=1.0)
        root.destroy()

    root.protocol('WM_DELETE_WINDOW', close)
    if port_var.get().strip():
        root.after(100, connect)
    refresh()
    root.mainloop()


if __name__ == '__main__':
    main()
