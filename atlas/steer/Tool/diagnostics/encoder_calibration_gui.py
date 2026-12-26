"""独立した自動エンコーダー校正GUI。RTT通信、測定収集、LUT保存と優先停止を担当する。"""
import json
from pathlib import Path
import queue
import re
import socket
import struct
import threading
import time
import tkinter as tk
from tkinter import ttk
import _project_paths
from firmware_tools.openocd_process import ManagedOpenOCD
from calibration_stream import Receiver, next_sequence
from maintenance_protocol import Client, SAMPLE, SETTINGS, unpack_settings, pack_settings, fit_automatic_calibration

STATUS = struct.Struct('<BBHIIiiifHHIIi')
STATES = ('待機', '第1機械端を探索', '第2機械端を探索', '機械中立へ移動', '範囲・中立測定完了',
          'LUT開始位置へ移動', 'LUT往路', 'LUT復路', 'LUT測定完了', '停止')
LOG_DIR = Path(__file__).resolve().parents[1] / 'log' / 'calibration'
REASONS = ('なし', '操作者による停止', '通信断・保守終了', '時間上限', '移動上限',
           '機械可動範囲不足', 'センサー更新停止', '駆動許可なし')


class CalibrationApp:
    def __init__(self, window):
        self.window = window
        window.title('エンコーダー自動校正')
        self.jobs = queue.Queue(); self.events = queue.Queue()
        self.stop = threading.Event(); self.aborted = threading.Event()
        self.client = None; self.stop_socket = None; self.openocd = None
        self.logfile = None
        self.cleanup_error = None
        self.stream = None
        self.session_dir = None; self.log_lock = threading.Lock()
        self.host = tk.StringVar(value='127.0.0.1'); self.port = tk.StringVar(value='19021')
        self.executable = tk.StringVar(value='openocd'); self.serial = tk.StringVar()
        self.status = tk.StringVar(value='未接続'); self.detail = tk.StringVar()
        self.trim = tk.StringVar(value='0')
        self.current_limit = tk.StringVar(value='2.2')
        top = ttk.Frame(window, padding=12); top.pack(fill='both', expand=True)
        for label, var in (('OpenOCD実行ファイル', self.executable), ('ST-Link serial', self.serial),
                           ('RTT host', self.host), ('RTT port（停止+1・データ+2）', self.port),
                           ('校正電流上限 [A] (0〜2.2)', self.current_limit), ('正面微調整 [rad]', self.trim)):
            row = ttk.Frame(top); row.pack(fill='x')
            ttk.Label(row, text=label, width=28).pack(side='left')
            ttk.Entry(row, textvariable=var, width=42).pack(side='left', fill='x', expand=True)
        for label, callback in (
                ('接続／再接続（MCUリセット・保守へ移行）', self.connect),
                ('1. 可動範囲・機械中立を測定', self.start_range),
                ('2. LUT往復を開始', lambda: self.enqueue('lut')),
                ('3. 校正結果をRAM反映・Flash保存', self.save),
                ('切断（保守終了・OpenOCD終了）', self.disconnect)):
            ttk.Button(top, text=label, command=callback).pack(fill='x', pady=3)
        tk.Button(top, text='即時停止  [Esc]', command=self.emergency_stop, bg='#c82020', fg='white',
                  font=('', 19, 'bold'), height=2).pack(fill='x', pady=10)
        ttk.Label(top, text='校正探索上限: 通常範囲の両方向に +270°（最大移動幅 1300°）').pack()
        ttk.Label(top, textvariable=self.detail, wraplength=650).pack()
        ttk.Label(top, textvariable=self.status, wraplength=650).pack()
        self.graph = tk.Canvas(top, width=620, height=150, bg='white')
        self.graph.pack(fill='x')
        self.lut_graph = tk.Canvas(top, width=620, height=110, bg='white')
        self.lut_graph.pack(fill='x')
        window.bind_all('<Escape>', lambda event: self.emergency_stop())
        window.protocol('WM_DELETE_WINDOW', self.close)
        self.worker_thread = threading.Thread(target=self.worker, daemon=False)
        self.worker_thread.start()
        self.poll_id = window.after(50, self.poll)

    def enqueue(self, action, arg=None):
        self.jobs.put((action, arg))

    def connect(self):
        try:
            port = int(self.port.get())
            if not 1 <= port < 65534: raise ValueError('portは1〜65533')
            host = self.host.get().strip()
            if host not in ('127.0.0.1', 'localhost', '::1'):
                raise ValueError('自動起動するOpenOCDの接続先はローカルホストを指定してください')
            serial = self.serial.get().strip()
            if serial and not re.fullmatch(r'[A-Za-z0-9_-]+', serial):
                raise ValueError('ST-Link serialは英数字・ハイフン・下線で指定してください')
            self.connect_cancel = threading.Event()
            self.enqueue('connect', (host, port, self.executable.get().strip(), serial, self.connect_cancel))
        except ValueError as error: self.status.set(str(error))

    def save(self):
        try: self.enqueue('save', float(self.trim.get()))
        except ValueError: self.status.set('微調整を数値で入力してください')

    def start_range(self):
        try:
            current = float(self.current_limit.get())
            if not 0 <= current <= 2.2: raise ValueError('校正電流上限は0〜2.2 A')
            self.enqueue('range', current)
        except ValueError as error: self.status.set(str(error))

    def emergency_stop(self):
        # This socket never shares the request/response lock or normal command queue.
        self.aborted.set()
        if getattr(self, 'connect_cancel', None): self.connect_cancel.set()
        while True:
            try: self.jobs.get_nowait()
            except queue.Empty: break
        try:
            if self.stop_socket: self.stop_socket.sendall(b'!')
            elif self.client: self.client.close()
            self.status.set('停止要求送信。再開するには接続し直してください')
        except OSError:
            if self.client: self.client.close()
            self.status.set('停止回線エラー。通常接続を閉じました')
        self.log_record('events', {'event': 'operator_stop', 'reason': '操作者による停止'})

    def log_record(self, name, record):
        if not getattr(self, 'session_dir', None): return
        try:
            with self.log_lock:
                with (self.session_dir / (name + '.jsonl')).open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps(record, ensure_ascii=False) + '\n')
        except OSError as error:
            self.events.put(('status', 'ログ保存エラー: ' + str(error)))

    def log_samples(self, name, samples):
        if not self.session_dir: return
        with self.log_lock:
            with (self.session_dir / (name + '.jsonl')).open('a', encoding='utf-8') as stream:
                stream.writelines(json.dumps(sample) + '\n' for sample in samples)

    def start_log(self, settings, uid):
        self.session_dir = LOG_DIR / (time.strftime('%Y%m%d_%H%M%S') + f'_{time.time_ns()%1000000000:09d}')
        self.session_dir.mkdir(parents=True, exist_ok=True)
        (self.session_dir / 'original_settings.json').write_text(
            json.dumps(dict(uid=uid, settings=settings), ensure_ascii=False, indent=2), encoding='utf-8')
        self.log_record('events', dict(event='start', sample_hz=1000, range_extension_deg=270, travel_limit_deg=1300,
                                      phase_limit_ms=30000, total_limit_ms=120000, duty_percent=20,
                                      endpoint_margin_deg=10))

    @staticmethod
    def draw_curve(canvas, points, title):
        canvas.delete('all'); canvas.create_text(8, 8, text=title, anchor='nw')
        if len(points) < 2: return
        width = max(canvas.winfo_width(), 620); height = int(canvas.cget('height'))
        xmin = min(p[0] for p in points); xmax = max(p[0] for p in points)
        ymin = min(p[1] for p in points); ymax = max(p[1] for p in points)
        coords = []
        for x, y in points:
            coords.extend((15+(x-xmin)/max(xmax-xmin, 1)*(width-30),
                           height-10-(y-ymin)/max(ymax-ymin, 1)*(height-35)))
        canvas.create_line(*coords, fill='#1761a0')

    def disconnect(self):
        self.emergency_stop(); self.enqueue('disconnect')

    def close(self):
        self.emergency_stop(); self.stop.set()
        self.window.after_cancel(self.poll_id)
        self.window.withdraw()
        if not self.worker_thread.is_alive() and self.openocd:
            self.worker_thread = threading.Thread(target=self.cleanup, daemon=False)
            self.worker_thread.start()
        self.finish_close()

    def finish_close(self):
        # Keep Tk objects owned by the UI thread until the worker has released them.
        if self.worker_thread.is_alive():
            self.window.after(50, self.finish_close)
        elif self.cleanup_error:
            self.window.deiconify()
            self.status.set('OpenOCD終了失敗: ' + self.cleanup_error + '。閉じる操作で再試行します。')
        else:
            self.window.destroy()

    def release_connection(self):
        for name in ('client', 'stop_socket', 'stream'):
            connection = getattr(self, name, None)
            setattr(self, name, None)
            if connection:
                try: connection.close()
                except OSError: pass
        process = self.openocd
        if process:
            if process.poll() is None:
                # Stop delivery and the FW 500 ms lease precede Job termination.
                time.sleep(0.65)
            process.close()
            self.openocd = None
        if self.logfile:
            self.logfile.close()
            self.logfile = None
        self.cleanup_error = None

    def open_connection(self, config):
        host, port, executable, serial, cancelled = config
        self.release_connection()
        if self.stop.is_set() or cancelled.is_set(): raise InterruptedError('接続を中断しました')
        self.aborted.clear()
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_path = LOG_DIR / 'maintenance_openocd.log'
        self.logfile = log_path.open('w', encoding='utf-8')
        args = [executable, '-f', 'interface/stlink.cfg']
        if serial: args += ['-c', f'adapter serial {serial}']
        args += ['-c', 'transport select hla_swd', '-f', 'target/stm32g4x.cfg', '-c',
                 f'init; reset run; sleep 500; rtt setup 0x20000000 0x20000 "SEGGER RTT"; rtt polling_interval 1; rtt start; rtt server start {port} 0; rtt server start {port+1} 1; rtt server start {port+2} 2']
        self.events.put(('status', 'OpenOCD接続・MCUリセット・再起動待ち…'))
        self.openocd = ManagedOpenOCD(args, self.logfile, serial=serial, ports=(port, port+1, port+2))
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if self.stop.is_set() or cancelled.is_set() or self.aborted.is_set():
                raise InterruptedError('接続を中断しました')
            if self.openocd.poll() is not None:
                raise RuntimeError(f'OpenOCDが終了しました。ログ: {log_path}')
            try:
                self.client = Client(host, port)
                self.stop_socket = socket.create_connection((host, port+1), timeout=0.2)
                self.stop_socket.settimeout(0.02)
                self.stream = Receiver(socket.create_connection((host, port+2), timeout=0.2))
                return
            except OSError:
                for name in ('client', 'stop_socket', 'stream'):
                    connection = getattr(self, name, None)
                    if connection: connection.close()
                    setattr(self, name, None)
                if self.aborted.wait(0.05): raise InterruptedError('接続を中断しました')
        raise TimeoutError(f'OpenOCDへの接続がタイムアウトしました。ログ: {log_path}')

    def cleanup(self):
        try:
            self.release_connection()
        except Exception as error:
            self.cleanup_error = str(error)
            self.events.put(('status', 'OpenOCD終了失敗: ' + str(error)))

    def worker(self):
        try:
            self.run_worker()
        finally:
            self.cleanup()

    def run_worker(self):
        samples = []; candidate = None; last_state = None; capture = False; phase_origin = 0
        next_status = 0; last_sequence = None; stream_started = False; stream_complete = False; terminal_at = None; next_graph = 0
        while not self.stop.is_set():
            try:
                try: action, arg = self.jobs.get(timeout=0.005)
                except queue.Empty: action, arg = None, None
                if action == 'connect':
                    samples = []; candidate = None; capture = False
                    self.session_dir = None
                    self.events.put(('curve', [])); self.events.put(('lut_curve', []))
                    self.events.put(('detail', ''))
                    self.open_connection(arg)
                    identity = self.client.request(1)
                    if len(identity) != 18 or struct.unpack_from('<H', identity, 14)[0] != SETTINGS.size:
                        raise ValueError('FWの設定形式が不一致です')
                    self.client.request(2, cancel=self.aborted)
                    initial_state = STATUS.unpack(self.client.request(13, cancel=self.aborted))
                    if initial_state[0] != 0:
                        raise RuntimeError('リセット後の校正状態が待機ではありません')
                    settings = unpack_settings(self.client.read_settings())
                    stream_deadline = time.monotonic() + 1
                    while not self.stream.drain():
                        if self.stop.is_set() or self.aborted.wait(0.01): raise InterruptedError('接続を中断しました')
                        if time.monotonic() >= stream_deadline: raise RuntimeError('校正ストリーム未受信。1 kHz対応FWを確認してください')
                        self.client.request(4, cancel=self.aborted)
                    uid = identity[:12].hex()
                    samples = []; candidate = None; last_state = None; capture = False
                    next_status = 0; stream_complete = False; terminal_at = None
                    self.events.put(('status', 'リセット・接続完了。範囲・中立測定を開始できます'))
                elif action == 'disconnect':
                    self.release_connection()
                    capture = False
                    self.events.put(('status', '切断済み。OpenOCDを終了しました'))
                elif action and (not self.client or self.aborted.is_set()):
                    raise ValueError('先に接続してください')
                elif action == 'range':
                    candidate = None; samples = []; capture = False
                    settings = unpack_settings(self.client.read_settings())
                    self.start_log(settings, uid)
                    self.log_record('events', dict(event='current_limit', current_limit_a=arg))
                    self.client.request(14, struct.pack('<f', arg), cancel=self.aborted)
                    self.client.request(10, retry=False, cancel=self.aborted)
                elif action == 'lut':
                    samples = []; candidate = None
                    self.log_record('events', {'event': 'lut_start'})
                    self.stream.drain()
                    self.client.request(11, retry=False, cancel=self.aborted); capture = True
                    last_sequence = None; stream_started = False; stream_complete = False; terminal_at = None
                    next_status = 0
                elif action == 'save':
                    if candidate is None: raise ValueError('先にLUT往復を完了してください')
                    candidate['zero_trim_rad'] = arg
                    data = pack_settings(candidate)
                    self.client.write_settings(data)
                    if self.aborted.is_set(): continue
                    self.client.request(8)
                    if self.client.read_settings() != data: raise ValueError('保存読み戻し不一致')
                    path = self.session_dir / 'calibrated_settings.json'
                    path.write_text(json.dumps(dict(uid=uid, settings=candidate, samples=samples), ensure_ascii=False), encoding='utf-8')
                    self.events.put(('status', '校正結果をFlash保存しました。ログ: ' + str(path)))
                if self.client and not self.aborted.is_set():
                    batch = []; ranges = []
                    for sequence, sample_phase, sample in self.stream.drain():
                        if capture:
                            if sample_phase == 5: stream_started = True
                            if stream_started and not stream_complete:
                                last_sequence = next_sequence(last_sequence, sequence)
                                if sample_phase not in (5, 6, 7, 8): raise ValueError('校正動作が中断されました。再試行してください')
                                samples.append(sample); batch.append(sample)
                                if sample_phase == 8: stream_complete = True
                        elif sample_phase in (1, 2, 3, 4): ranges.append(sample)
                    if batch: self.log_samples('samples', batch)
                    if ranges: self.log_samples('range_samples', ranges)
                    if batch and time.monotonic() >= next_graph:
                        next_graph = time.monotonic() + 0.1
                        self.events.put(('curve', [(s[1], s[2]) for s in samples[::max(1, len(samples)//1200)]]))
                    if time.monotonic() < next_status: continue
                    next_status = time.monotonic() + 0.1
                    state = STATUS.unpack(self.client.request(13, cancel=self.aborted))
                    phase = state[0]
                    if phase != last_state:
                        phase_origin = state[5]
                        reason = REASONS[state[1]] if state[1] < len(REASONS) else str(state[1])
                        self.log_record('events', dict(event='state', state=list(state), reason=reason))
                        self.events.put(('status', (STATES[phase] if phase < len(STATES) else str(phase)) + ' / 理由: ' + reason))
                    travel = abs((state[5]-phase_origin+2147483648)%4294967296-2147483648)*360/settings['counts_per_turn']
                    self.events.put(('detail', f'経過 {state[3]/1000:.1f}/120秒  工程 {state[4]/1000:.1f}/30秒  工程移動 {travel:.1f}/1300°\n端count: {state[6]} / {state[7]}  中立: {state[6]+state[8]:.1f}  raw: {state[9]}  取得: {len(samples)}点'))
                    if phase == 8 and capture and not stream_complete:
                        if terminal_at is None: terminal_at = time.monotonic()
                        if time.monotonic() - terminal_at > 1: raise ValueError('校正終端サンプルが届きません。再試行してください')
                    if phase == 8 and capture and stream_complete:
                        capture = False
                        candidate = fit_automatic_calibration(samples, settings, state[9], state[6], state[7], state[6]+state[8], neutral_sample_count=state[13])
                        self.events.put(('lut_curve', list(enumerate(candidate['lut']))))
                        self.log_record('events', dict(event='calculated', settings=candidate))
                        self.events.put(('status', 'LUT算出完了。微調整を指定してFlash保存してください'))
                    if phase == 9: capture = False
                    last_state = phase

            except Exception as error:
                capture = False
                self.log_record('events', dict(event='error', reason=str(error)))
                if self.client and not self.aborted.is_set():
                    self.aborted.set()
                    try:
                        if self.stop_socket: self.stop_socket.sendall(b'!')
                    except OSError: pass
                    self.client.close(); self.client = None
                self.release_connection()
                self.events.put(('status', str(error) + ' / 再接続してください'))

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind in ('curve', 'lut_curve'):
                    self.draw_curve(self.graph if kind == 'curve' else self.lut_graph, value,
                                    'モーターcount → 磁気raw' if kind == 'curve' else 'LUT index → 補正raw')
                    continue
                if self.aborted.is_set() and kind == 'detail': continue
                (self.detail if kind == 'detail' else self.status).set(value)
        except queue.Empty: pass
        self.poll_id = self.window.after(50, self.poll)


if __name__ == '__main__':
    root = tk.Tk(); CalibrationApp(root); root.mainloop()
