"""V4専用GUI。試験制限、軸付き極性/CPR設定・記録駆動、診断と校正を担当する。"""
import json
import math
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk
from dual_v4 import Client, Recorder, decoded_snapshot, fit_candidate, pack_settings, unpack_settings
import _project_paths
from dual_debug.probe import DebugProbe
from firmware_tools.probe_access import flash_pending
from axis_characterization import SurveyLimitReached, SETUP_FIELDS, validate_setup


class App:
    def __init__(self, root):
        self.root = root
        self.client = self.recorder = self.candidate = None
        self.jobs, self.events = queue.Queue(), queue.Queue()
        self.quit = threading.Event()
        self.cancel = threading.Event()
        self.drive = None
        self.probe = None
        self.connection_spec = None
        self.want_connection = False
        self.suspended = False
        self.retry_at = 0
        self.host = tk.StringVar(value='127.0.0.1')
        self.port = tk.StringVar(value='19021')
        self.executable = tk.StringVar(value='openocd')
        self.serial = tk.StringVar(value='')
        self.axis = tk.StringVar(value='0')
        self.duty = tk.StringVar(value='0.00')
        self.current = tk.StringVar(value='0.00')
        self.seconds = tk.StringVar(value='1.0')
        self.trial_status = tk.StringVar(value='段階1：通電制限・停止 / FW接続待ち')
        self.range_status = tk.StringVar(value='段階3：15%・0.5 A。端/3秒で停止し、30秒冷却後に明示再開')
        self.last_snapshot = None
        self.survey = None
        self.setup_loaded_axis = None
        self.setup_vars = {key: tk.StringVar(value='387286' if key == 'counts_per_turn' else '1') for key in SETUP_FIELDS}
        self.survey_status = tk.StringVar(value='段階2：記録試験はDuty 20%以下。CPR候補は自動反映しません')
        self.status = tk.StringVar(value='未接続。接続ボタンでOpenOCDを起動します')
        self.worker = threading.Thread(target=self.work, daemon=True)
        root.title('DualDCMotorDriver_V4 — 2軸診断・校正')
        f = ttk.Frame(root, padding=12); f.pack(fill='both', expand=True)
        row = ttk.Frame(f); row.pack(fill='x')
        for label, var, width in (('RTT host', self.host, 18), ('port', self.port, 8), ('物理軸 M', self.axis, 3)):
            ttk.Label(row, text=label).pack(side='left')
            if var is self.axis:
                choice = ttk.Combobox(row, textvariable=var, values=('0', '1'), state='readonly', width=width)
                choice.pack(side='left')
                choice.bind('<<ComboboxSelected>>', self.axis_changed)
            else:
                ttk.Entry(row, textvariable=var, width=width).pack(side='left')
        row = ttk.Frame(f); row.pack(fill='x')
        for label, var, width in (('OpenOCD', self.executable, 45), ('ST-Link serial（省略可）', self.serial, 26)):
            ttk.Label(row, text=label).pack(side='left')
            ttk.Entry(row, textvariable=var, width=width).pack(side='left')
        ttk.Button(f, text='接続（OpenOCD自動起動・読出しのみ）', command=lambda: self.submit('connect')).pack(fill='x', pady=3)
        self.text = tk.Text(f, width=100, height=8, state='disabled'); self.text.pack(fill='both', expand=True)
        setup = ttk.LabelFrame(f, text='段階2：選択軸の極性・換算係数'); setup.pack(fill='x', pady=4)
        for key, label in zip(SETUP_FIELDS, ('CPR', 'モーター符号', 'AB符号', 'SPI符号')):
            ttk.Label(setup, text=label).pack(side='left')
            if key == 'counts_per_turn':
                ttk.Entry(setup, textvariable=self.setup_vars[key], width=10).pack(side='left')
            else:
                ttk.Combobox(setup, textvariable=self.setup_vars[key], values=('1', '-1'), width=3, state='readonly').pack(side='left')
        for label, job in (('読出し', 'setup_read'), ('RAM反映', 'setup_ram'), ('反映・保存', 'setup_save')):
            ttk.Button(setup, text=label, command=lambda j=job: self.submit(j)).pack(side='left', padx=2)
        row = ttk.LabelFrame(f, text='Duty試験（選択した1軸のみ・Flash保存なし）'); row.pack(fill='x', pady=5)
        for label, var in (('Duty [-0.8～0.8]', self.duty), ('電流上限 [A]', self.current), ('駆動時間 [s]', self.seconds)):
            ttk.Label(row, text=label).pack(side='left')
            ttk.Entry(row, textvariable=var, width=8).pack(side='left')
        self.duty_button = ttk.Button(row, text='指定Dutyで開始', command=lambda: self.submit('duty'), state='disabled')
        self.duty_button.pack(side='left', padx=5)
        ttk.Button(row, text='段階2 記録試験', command=lambda: self.submit('survey')).pack(side='left', padx=3)
        ttk.Label(f, textvariable=self.trial_status, wraplength=900).pack(fill='x')
        ttk.Label(f, textvariable=self.survey_status, wraplength=900).pack(fill='x')
        ttk.Label(f, textvariable=self.range_status, wraplength=900).pack(fill='x')
        for label, job in (('軸の設定バックアップ', 'backup'), ('同じUID・物理軸へ復元して保存', 'restore'),
                           ('保守開始・選択軸を確定', 'enter'), ('段階3：可動範囲測定を新規開始（15%）', 'range'),
                           ('段階3：冷却後に選択軸の次区間を再開', 'range_resume'), ('段階3：進捗を保持して一時停止', 'range_pause'),
                           ('段階4：分割LUT往復を開始（15%）', 'lut'), ('校正候補を計算・ファイルへ出力', 'fit'),
                           ('レビュー済み候補をRAM反映・保存', 'apply'), ('保守終了・両軸停止', 'exit')):
            ttk.Button(f, text=label, command=lambda j=job: self.submit(j)).pack(fill='x', pady=2)
        tk.Button(f, text='両軸停止 [Esc]', bg='#b51f22', fg='white', font=('', 16), command=self.stop).pack(fill='x', pady=8)
        ttk.Label(f, text='段階1：各軸0.5 A以下・最大3秒。終了後30秒冷却。起動後も30秒待機。指令途絶100 msで停止。').pack()
        ttk.Label(f, textvariable=self.status, wraplength=800).pack()
        root.bind('<Escape>', lambda e: self.stop())
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.worker.start(); root.after(50, self.poll)

    def submit(self, job):
        axis = int(self.axis.get())
        file = None
        if job in ('backup', 'fit'):
            file = filedialog.asksaveasfilename(defaultextension='.json', initialfile=f'v4_M{axis}_{job}.json')
        elif job == 'restore':
            file = filedialog.askopenfilename(filetypes=[('JSON', '*.json')])
        if job in ('backup', 'restore', 'fit') and not file:
            return
        if job == 'connect':
            file = (self.executable.get(), self.serial.get().strip())
        if job in ('setup_ram', 'setup_save'):
            try:
                if self.setup_loaded_axis != axis:
                    raise ValueError('先に選択した物理軸の設定を読出してください')
                file = {key: float(var.get()) if key == 'counts_per_turn' else int(var.get()) for key, var in self.setup_vars.items()}
                validate_setup(file)
            except ValueError as e:
                self.status.set(str(e)); return
        if job in ('duty', 'survey'):
            try:
                duty, current, seconds = float(self.duty.get()), float(self.current.get()), float(self.seconds.get())
                Client.duty_arguments(duty, current)
                if not math.isfinite(seconds) or not 0.1 <= seconds <= 3:
                    raise ValueError('駆動時間は0.1～3秒です')
                if job == 'survey' and not 0 < abs(duty) <= .2:
                    raise ValueError('記録試験は非ゼロDuty・絶対値20%以下です')
                file = (duty, current, seconds)
            except ValueError as e:
                self.status.set(str(e)); return
        self.jobs.put((job, axis, file, self.host.get(), int(self.port.get())))

    def stop(self):
        self.want_connection = False
        self.cancel.set()
        while True:
            try: self.jobs.get_nowait()
            except queue.Empty: break
        # Separate connection never waits behind the request worker.
        host, port = self.host.get(), int(self.port.get())
        def send():
            import socket
            try:
                with socket.create_connection((host, port+1), timeout=1) as s:
                    s.sendall(b'!')
                self.events.put(('status', '専用停止チャンネルへ送信済み'))
            except Exception as e:
                self.events.put(('status', str(e)))
        threading.Thread(target=send, daemon=True).start()
        self.jobs.put(('stopped', 0, None, None, None))

    def work(self):
        last = 0
        while not self.quit.is_set():
            try:
                item = self.jobs.get(timeout=0.01 if self.drive else 0.03)
            except queue.Empty:
                item = None
            try:
                if self.want_connection and self.connection_spec:
                    if flash_pending():
                        self.cancel.set()
                        self.cleanup()
                        self.candidate = None
                        while True:
                            try: self.jobs.get_nowait()
                            except queue.Empty: break
                        if not self.suspended:
                            self.events.put(('status', 'FW書込を優先：両軸停止・ST-Link解放中。完了後に診断接続を復帰します'))
                        self.suspended = True
                        continue
                    if not self.client and time.monotonic() >= self.retry_at:
                        self.reconnect()
                if item:
                    job, axis, file, host, port = item
                    if self.drive and job not in ('stopped', 'exit', 'connect'):
                        raise RuntimeError('Duty駆動中の操作を中止しました。停止後に再接続してください')
                    if job == 'connect':
                        self.cleanup()
                        self.connection_spec = (host, port, *file)
                        self.want_connection = True
                        self.retry_at = 0
                        self.candidate = None
                        self.reconnect()
                    else:
                        c = self.client
                        if c is None:
                            raise RuntimeError('先に接続してください')
                        if job in ('duty', 'survey'):
                            duty, current, seconds = file
                            if job == 'survey':
                                self.survey = c.start_survey(axis, duty, current)
                            else:
                                c.begin_duty(axis, duty, current)
                            self.drive = (axis, duty, current, c.duty_started+seconds)
                        elif job == 'setup_read':
                            self.events.put(('setup', (axis, c.info['uid'], unpack_settings(c.read_settings())['axis'][axis])))
                        elif job in ('setup_ram', 'setup_save'):
                            backup = self.log_path('axis_setup', axis)
                            _, values = c.configure_axis(axis, file, save=job == 'setup_save', backup_path=backup)
                            self.events.put(('setup', (axis, c.info['uid'], values)))
                        elif job == 'backup':
                            Path(file).write_text(json.dumps(c.backup(axis), ensure_ascii=False, indent=2), encoding='utf8')
                        elif job == 'restore':
                            self.candidate = None
                            c.restore(json.loads(Path(file).read_text(encoding='utf8')), axis); c.request(13, axis); c.request(4); c.service = False
                        elif job == 'enter':
                            if self.recorder: self.recorder.close(); self.recorder = None
                            self.candidate = None; c.enter(); c.request(5, axis)
                        elif job == 'range':
                            self.candidate = None
                            c.begin_range(axis)
                        elif job == 'range_resume': c.resume_range(axis)
                        elif job == 'range_pause': c.pause_range(axis)
                        elif job == 'lut':
                            self.candidate = None
                            if self.recorder: self.recorder.close()
                            self.recorder = Recorder(c.host, c.port, axis)
                            c.begin_lut(axis)
                        elif job == 'fit':
                            if self.recorder is None:
                                raise ValueError('LUT測定がありません')
                            result = c.request(17, axis)
                            if result['state'] != 8: raise ValueError('LUT往復が未完了です')
                            deadline = time.monotonic()+2
                            while not self.recorder.completed.wait(.05):
                                c.heartbeat()
                                if self.recorder.error: raise self.recorder.error
                                if time.monotonic()>deadline: raise ValueError('LUT完了フレームがありません')
                            self.recorder.close()
                            if self.recorder.error: raise self.recorder.error
                            before = unpack_settings(c.read_settings())
                            settings = fit_candidate(self.recorder.samples, before, result, axis)
                            from segmented_calibration import compare_candidate
                            quality = compare_candidate(self.recorder.samples, before, settings, axis)
                            self.events.put(('quality', quality))
                            self.candidate = dict(quality=quality, hardware=c.info['hw'], version=3, uid=c.info['uid'], axis_id=axis, settings=settings)
                            Path(file).write_text(json.dumps(self.candidate, ensure_ascii=False, indent=2), encoding='utf8')
                            Path(file).with_suffix('.samples.json').write_text(json.dumps(self.recorder.samples), encoding='utf8')
                        elif job == 'apply':
                            if not self.candidate or self.candidate['axis_id'] != axis:
                                raise ValueError('同じ軸で候補計算が必要です')
                            c.apply_calibration(self.candidate, axis, self.log_path('calibration_backup', axis)); self.candidate = None
                        elif job in ('exit', 'stopped'):
                            self.drive = None
                            if job == 'stopped': c.stop()
                            c.service = False
                            self.candidate = None
                            if job == 'exit': c.request(4)
                            if self.recorder: self.recorder.close(); self.recorder = None
                        message = f'M{axis}: Duty={duty:+.3f}、上限{current:.3f} A、{seconds:g}秒 駆動中' if job in ('duty', 'survey') else f'{job}: 完了 (M{axis})'
                        self.events.put(('status', message))
                if self.client:
                    if self.drive:
                        axis, duty, current, end = self.drive
                        if time.monotonic() >= end:
                            self.client.stop(); self.drive = None
                            self.finish_survey(True, 'duration')
                            self.events.put(('status', '駆動時間終了・両軸停止。再試験は開始ボタンから'))
                        else:
                            self.client.send_duty(axis, duty, current)
                            if self.survey:
                                self.survey.add(decoded_snapshot(self.client.request(1)), time.monotonic())
                    self.client.heartbeat()
                    if time.monotonic()-last > 0.2:
                        self.events.put(('snapshot', decoded_snapshot(self.client.request(1))))
                        if self.client.service and self.client.info.get('segmented_range'):
                            self.events.put(('range', self.client.request(17)))
                        last = time.monotonic()
            except SurveyLimitReached:
                self.client.stop()
                self.drive = None
                self.finish_survey(True, 'travel_limit')
                self.events.put(('status', '移動上限で停止・冷却。上限前の記録を保存しました'))
            except Exception as e:
                self.events.put(('status', str(e)))
                self.cleanup(str(e))
                self.retry_at = time.monotonic() + 1
        self.cleanup()

    def reconnect(self):
        host, port, executable, serial = self.connection_spec
        if host not in ('127.0.0.1', 'localhost', '::1'):
            raise ValueError('自動退避に対応するRTT hostはローカルのみです')
        if self.probe is None:
            self.probe = DebugProbe(executable, serial, port)
        if not self.probe.start():
            self.retry_at = time.monotonic() + .1
            return
        try:
            self.client = Client(host, port)
        except (OSError, TimeoutError):
            if self.probe.process.poll() is not None:
                raise RuntimeError('OpenOCD起動失敗。Tool/log/dual_v4_openocd.logを確認してください')
            self.retry_at = time.monotonic() + .2
            return
        self.cancel.clear()
        self.client.cancel = self.cancel
        self.suspended = False
        self.events.put(('status', f'接続済み UID={self.client.info["uid"]}。駆動・校正は開始操作が必要です'))

    def cleanup(self, reason='stopped_or_disconnected'):
        self.drive = None
        self.setup_loaded_axis = None
        if self.recorder:
            self.recorder.close(); self.recorder = None
        if self.client:
            if self.client.service:
                try: self.client.stop()
                except OSError: pass
            self.client.close(); self.client = None
        if self.probe:
            self.probe.close(); self.probe = None
        self.finish_survey(False, reason)

    def poll(self):
        while True:
            try: kind, data = self.events.get_nowait()
            except queue.Empty: break
            if kind == 'status': self.status.set(data)
            elif kind == 'setup':
                axis, uid, values = data
                if self.client and uid == self.client.info['uid'] and axis == int(self.axis.get()):
                    for key in SETUP_FIELDS: self.setup_vars[key].set(str(values[key]))
                    self.setup_loaded_axis = axis
            elif kind == 'quality':
                self.survey_status.set(f'段階4 M{data["axis"]}: 補正前RMS {data["before"]["rms_deg"]:.3f}° → 補正後 {data["after"]["rms_deg"]:.3f}° / '
                                       f'補正後の往復差 最大 {data["after"]["direction_gap_max_deg"]:.3f}°（同じ記録内での比較）')
            elif kind == 'range':
                names = {1:'片端探索', 2:'反対端探索', 3:'中立へ移動', 4:'範囲測定完了', 5:'LUT始点へ移動', 6:'LUT往路', 7:'LUT復路', 8:'LUT往復完了', 9:'中断'}
                why = {1:'手動一時停止', 2:'3秒上限', 3:'工程完了・次工程待ち'}
                self.range_status.set(f'段階3/4 M{data["axis"]}: {names.get(data["state"], data["state"])} / '
                                      f'{why.get(data.get("pause_reason"), "駆動中") if data.get("paused") else ""} / '
                                      f'累積実行 {data.get("active_ms", 0)} ms・移動 {data.get("total_travel", 0)} count / 理由 {data["reason"]}')
            elif kind == 'survey':
                path, summary = data
                self.survey_status.set(f'記録: {path}\n結果: {json.dumps(summary, ensure_ascii=False)}')
            else:
                self.last_snapshot = data
                self.text.configure(state='normal'); self.text.delete('1.0', 'end')
                self.text.insert('end', json.dumps(data, ensure_ascii=False, indent=2)); self.text.configure(state='disabled')
        self.update_trial_view()
        if not self.quit.is_set(): self.root.after(50, self.poll)

    def update_trial_view(self):
        names = ('冷却待ち', '開始可能', '開始許可済み', '通電試験中')
        reasons = ('起動後待機', 'なし', '停止', '3秒上限', '異常停止', '開始許可失効')
        ready = False
        if self.last_snapshot and self.client:
            parts = []
            for i, a in enumerate(self.last_snapshot['axis']):
                state = a.get('trial_state', -1)
                reason = a.get('trial_reason', -1)
                label = names[state] if state in range(4) else '非対応FW'
                why = reasons[reason] if reason in range(6) else '?'
                parts.append(f'M{i}: {label} / 駆動残り{a.get("run_ms", 0)} ms / 冷却{a.get("cool_ms", 0)} ms / {why}')
            self.trial_status.set('段階1：' + ' | '.join(parts))
            axis = self.last_snapshot['axis'][int(self.axis.get())]
            ready = axis.get('trial_state') == 1 and not self.last_snapshot['error'] and not self.drive and not self.suspended
        else:
            self.trial_status.set('段階1：未接続 / FW更新中は駆動禁止')
        self.duty_button.configure(state='normal' if ready else 'disabled')

    def axis_changed(self, event=None):
        self.setup_loaded_axis = None
        self.update_trial_view()

    def log_path(self, kind, axis):
        directory = Path(__file__).resolve().parents[1]/'log'/kind
        directory.mkdir(parents=True, exist_ok=True)
        return directory/f'M{axis}_{time.time_ns()}.json'

    def finish_survey(self, completed, reason):
        if self.survey is not None:
            survey, self.survey = self.survey, None
            report = survey.report(completed, reason)
            path = self.log_path('axis_survey', survey.axis)
            path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
            self.events.put(('survey', (str(path), report['summary'])))

    def close(self):
        self.stop(); self.quit.set()
        self.finish_close()

    def finish_close(self):
        if self.worker.is_alive():
            self.root.after(50, self.finish_close)
        else:
            self.root.destroy()


if __name__ == '__main__':
    window = tk.Tk(); App(window); window.mainloop()
