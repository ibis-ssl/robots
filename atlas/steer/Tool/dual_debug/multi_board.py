"""2基板4軸GUIの接続設定、基板別画面・ログ、共通停止と終了処理を担当する。"""
import math
import threading
import time

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QDoubleSpinBox, QGridLayout, QHBoxLayout, QLineEdit,
                               QMainWindow, QPushButton, QScrollArea, QSlider, QTabWidget, QVBoxLayout, QWidget)
from .dense_gui import (ANGLE_PRESETS, ANGLE_PRESET_LABELS, CurrentTrend, DenseWindow,
                        EDIT_INTERVAL_MS, FAULTS, INIT_STAGE_LABELS)
from .prototype import STYLE, button, card, pill, text
from .transports import create_backend, detect
from .board_connections import board_options, discover_can_routes
from .model import MAX_CURRENT_A
from .atlas_protocol import INIT_CURRENT_LIMIT_A, INIT_DUTY_LIMIT_PERCENT, STEERING_FIELDS, format_gain, steering_profile
from .c610_drive import C610Drive
from .c610_gui import C610Pane


class BoardPane(DenseWindow):
    def __init__(self, backend, *, auto_connect, discovery_issue=None):
        self.discovery_issue = discovery_issue
        super().__init__(backend, auto_connect=auto_connect and not discovery_issue, select_board=False)

    def refresh(self):
        super().refresh()
        # 2基板モードでは起動引数で個体と経路を固定し、別個体へ誤接続しない。
        if hasattr(self, 'route'):
            self.route.setEnabled(False)
        if self.discovery_issue:
            self.connect_button.setEnabled(False)
            self.connection_text.setText('◌ ' + self.discovery_issue.splitlines()[0])
            self.connection_text.setToolTip(self.discovery_issue)
            self.connect_button.setToolTip(self.discovery_issue)


class CommonSteeringPane(QWidget):
    """4軸の状態を照合し、同じ初期化・角度指令を各基板へ送る。"""

    steering_saved = Signal(object)

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.active = None
        self.message = ''
        self.edit_timer = QTimer(self)
        self.edit_timer.setInterval(EDIT_INTERVAL_MS)
        self.edit_timer.setSingleShot(True)
        self.edit_timer.timeout.connect(lambda: self.send('realtime_both'))
        self.tuning_timer = QTimer(self)
        self.tuning_timer.setInterval(EDIT_INTERVAL_MS)
        self.tuning_timer.setSingleShot(True)
        self.tuning_timer.timeout.connect(self.save_tuning)
        self.steering_saved.connect(self.finish_tuning)
        self.tuning_busy = False
        self.tuning_profiles = None
        self.tuning_result = ''
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        outer.addWidget(scroll)
        contents = QWidget()
        scroll.setWidget(contents)
        layout = QVBoxLayout(contents)
        controls, control_layout = card()
        settings = QHBoxLayout()
        self.angle = QDoubleSpinBox()
        self.angle.setRange(-1877.3, 1877.3)
        self.angle.setDecimals(1)
        self.angle.setSingleStep(.1)
        self.angle.setSuffix(' °')
        self.angle.setMaximumWidth(140)
        self.current = QDoubleSpinBox()
        self.current.setRange(.01, 2)
        self.current.setValue(1)
        self.current.setSingleStep(.01)
        self.current.setSuffix(' A')
        self.current.setMaximumWidth(140)
        settings.addWidget(text('目標角度', section=True))
        settings.addWidget(self.angle)
        settings.addWidget(text('電流制限', section=True))
        settings.addWidget(self.current)
        self.initialize = button('4軸初期化', lambda: self.send('initialize_both'))
        settings.addStretch()
        settings.addWidget(text(f'探索・中立 {INIT_DUTY_LIMIT_PERCENT:g}%  /  初期化 {INIT_CURRENT_LIMIT_A:g} A', muted=True))
        settings.addWidget(self.initialize)
        control_layout.addLayout(settings)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName('4軸共通の目標角度')
        self.slider.valueChanged.connect(lambda value: self.angle.setValue(value / 10))
        control_layout.addWidget(self.slider)
        quick = QHBoxLayout()
        self.quick_angles = []
        for value, caption in zip(ANGLE_PRESETS, ANGLE_PRESET_LABELS):
            item = button(caption, lambda checked=False, target=value: self.quick_angle(target))
            quick.addWidget(item)
            self.quick_angles.append(item)
        quick.addStretch()
        control_layout.addLayout(quick)
        self.status = text(muted=True)
        self.status.setWordWrap(True)
        control_layout.addWidget(self.status)
        layout.addWidget(controls)

        self.driving = C610Pane(window.drive)
        layout.addWidget(self.driving.widget)

        tuning, tuning_layout = card()
        fields = QHBoxLayout()
        self.tuning_fields = []
        for label, step, low, high, default in STEERING_FIELDS:
            if step is None:
                field = QLineEdit(f'{default:g}')
                field.setMaximumWidth(115)
                field.setReadOnly(low == high)
                field.editingFinished.connect(self.queue_tuning)
            else:
                field = QDoubleSpinBox()
                field.setDecimals(1)
                field.setRange(low, high)
                field.setSingleStep(step)
                field.setValue(default)
                field.setKeyboardTracking(False)
                field.valueChanged.connect(self.queue_tuning)
            field.setAccessibleName(label)
            fields.addWidget(text(label, section=True))
            fields.addWidget(field)
            self.tuning_fields.append(field)
        fields.addStretch()
        tuning_layout.addLayout(fields)
        self.tuning_status = text(muted=True)
        self.tuning_status.setWordWrap(True)
        tuning_layout.addWidget(self.tuning_status)
        layout.addWidget(tuning)

        boards = QHBoxLayout()
        self.board_status = []
        self.axis_status = []
        for board in range(2):
            panel, panel_layout = card()
            header = QHBoxLayout()
            header.addWidget(text(f'基板 {board}', section=True))
            header.addStretch()
            status = text(section=True)
            header.addWidget(status)
            self.board_status.append(status)
            panel_layout.addLayout(header)
            for axis in range(2):
                row = QHBoxLayout()
                row.addWidget(pill(f'M{axis} / g{2 * board + axis}', '#385877', '#e1ebf6'))
                row.addStretch()
                phase = text(section=True)
                row.addWidget(phase)
                panel_layout.addLayout(row)
                metrics = QGridLayout()
                values = []
                for column, label in enumerate(('現在角度', '出力 Duty', '平均電流')):
                    metrics.addWidget(text(label, muted=True), 0, column)
                    value = text('—')
                    value.setProperty('metric', True)
                    metrics.addWidget(value, 1, column)
                    metrics.setColumnStretch(column, 1)
                    values.append(value)
                panel_layout.addLayout(metrics)
                detail = text(muted=True)
                panel_layout.addWidget(detail)
                sensors = text(muted=True)
                panel_layout.addWidget(sensors)
                trend = CurrentTrend(axis)
                panel_layout.addWidget(trend)
                self.axis_status.append((phase, *values, detail, sensors, trend))
            boards.addWidget(panel, 1)
        layout.addLayout(boards)
        layout.addStretch()
        self.angle.valueChanged.connect(lambda _: self.edited())
        self.current.valueChanged.connect(lambda _: self.edited())

    def cancel_edits(self, clear=False):
        self.edit_timer.stop()
        if clear:
            with QSignalBlocker(self.angle), QSignalBlocker(self.slider):
                self.angle.setValue(0)
                self.slider.setValue(round(self.angle.value() * 10))

    def quick_angle(self, target):
        if self.angle.value() == target:
            self.edited()
        else:
            self.angle.setValue(target)

    def edited(self):
        with QSignalBlocker(self.slider):
            self.slider.setValue(round(self.angle.value() * 10))
        if self.window.tabs.currentWidget() is self and self.angle.isEnabled() and not self.edit_timer.isActive():
            self.edit_timer.start()

    def check(self, operation, states, *, check_values=True):
        if operation=='initialize_both' and (self.tuning_busy or self.tuning_timer.isActive()):
            return 'ステア制御設定の反映を待っています'
        for index, (pane, state) in enumerate(zip(self.window.panes, states)):
            if not pane.fresh(state) or state.get('error') or state.get('resetting'):
                return f'ID {index}の接続・異常状態を確認してください'
            if state.get('read_only') or not state.get('drive_ready', True):
                return f'ID {index}は駆動可能なCAN接続が必要です'
            if pane.busy_axes or pane.pending_actions:
                return f'ID {index}の操作完了を待ってください'
            for axis, item in enumerate(state['axes']):
                label = f'ID {index} M{axis}'
                if item['cool']:
                    return f'{label}は冷却待ちです'
                if operation == 'initialize_both':
                    if item['phase'] != 'idle':
                        return f'{label}を停止してから初期化してください'
                    continue
                if item['phase'] != 'idle' and not (item['phase'] == 'running' and item['mode'] == 'angle'):
                    return f'{label}の現在の操作を停止してください'
                if not item['initialised']:
                    return f'{label}の初期化が必要です'
                if check_values and not item['allowed']['low'] <= self.angle.value() <= item['allowed']['high']:
                    return f'{label}の指令範囲内の角度を指定してください'
        return ''

    def tuning_ready(self, states):
        return all(pane.fresh(state) and state.get('steering') is not None and not state.get('error')
                   and not state.get('resetting') and not pane.pending_actions
                   and all(axis['phase'] in ('idle', 'cooling') or
                           (axis['phase'] == 'running' and axis['mode'] == 'angle') for axis in state['axes'])
                   for pane, state in zip(self.window.panes, states))

    def queue_tuning(self):
        if self.tuning_busy or not self.tuning_fields[0].isEnabled():
            return
        self.tuning_result = ''
        self.tuning_timer.start()
        self.refresh()

    def save_tuning(self):
        panes = self.window.panes
        if self.window.tabs.currentWidget() is not self or not self.tuning_ready([p.backend.snapshot() for p in panes]):
            self.tuning_result = '停止中または角度制御中に設定値を編集してください'
            self.tuning_profiles = None
            self.refresh()
            return
        try:
            values = tuple(float(field.text()) if isinstance(field, QLineEdit) else field.value()
                           for field in self.tuning_fields)
            steering_profile(values)
        except (ValueError, TypeError) as error:
            self.tuning_result = f'制御設定を反映できません ({error})'
            self.refresh()
            return
        self.tuning_busy = True
        self.refresh()
        for index in range(len(panes)):
            self.window.tabs.setTabEnabled(index, False)

        def save():
            results = []
            for index, pane in enumerate(panes):
                if pane.closing:
                    break
                try:
                    pane.backend.execute('apply_steering', {'values': values})
                    results.append(f'ID {index} 反映済み')
                except Exception as error:
                    results.append(f'ID {index} 反映を確認できません ({error})')
            if not any(pane.closing for pane in panes):
                self.steering_saved.emit(results)

        threading.Thread(target=save, daemon=True, name='steering-settings-save').start()

    def finish_tuning(self, results):
        self.tuning_busy = False
        self.tuning_profiles = None
        self.tuning_result = ' / '.join(results)
        for index in range(len(self.window.panes)):
            self.window.tabs.setTabEnabled(index, True)
        self.refresh()

    def refresh_tuning(self, states):
        profiles = tuple(tuple(profile) for state in states for profile in (state.get('steering') or ()))
        supported = len(profiles) == 4
        ready = supported and self.tuning_ready(states)
        if not ready and self.tuning_timer.isActive():
            self.tuning_timer.stop()
            self.tuning_profiles = None
            self.tuning_result = '状態が変わったため未反映の編集を取り消しました'
        if not self.tuning_busy and not self.tuning_timer.isActive() and profiles != self.tuning_profiles:
            self.tuning_profiles = profiles
            if supported:
                for field, raw, (_, step, _, _, _) in zip(self.tuning_fields, profiles[0], STEERING_FIELDS):
                    with QSignalBlocker(field):
                        if step is None:
                            field.setText(format_gain(raw))
                        else:
                            field.setValue(raw * step)
        for index, field in enumerate(self.tuning_fields):
            field.setEnabled(ready and not self.tuning_busy)
            _, step, low, high, _ = STEERING_FIELDS[index]
            bounds = f'設定範囲 {low:g}～{high:g}' if low != high else f'{low:g} 固定'
            if supported:
                displayed = [format_gain(p[index]) if step is None else f'{p[index] * step:g}' for p in profiles]
                axis_values = (f'ID {axis // 2} M{axis % 2}  {value}' for axis, value in enumerate(displayed))
                field.setToolTip('\n'.join((bounds, *axis_values)))
            else:
                field.setToolTip(bounds)
        if self.tuning_busy:
            status = 'CAN経由で反映中'
        elif self.tuning_timer.isActive():
            status = '編集後に自動反映'
        elif not supported:
            status = '制御設定の編集には対応FWの2基板への接続が必要です'
        elif self.tuning_result:
            status = self.tuning_result
            if len(set(profiles)) != 1:
                status += ' / 4軸の反映値が揃っていません'
        elif not ready:
            status = '停止中または角度制御中に編集できます'
        elif len(set(profiles)) != 1:
            status = '軸ごとの反映値が異なります。欄はID 0 M0の値。編集すると4軸に適用します'
        else:
            status = '編集を4軸へ即時反映し、停止後にFlashへ保存'
        if supported and not self.tuning_busy:
            labels = {0: '保存済み', 1: '停止後に保存', 2: 'Flash保存失敗'}
            flash = [labels.get(state.get('steering_status'), '確認中') for state in states]
            status += ' / Flash ' + ' · '.join(f'ID {i} {label}' for i, label in enumerate(flash))
        self.tuning_status.setText(status)

    def send(self, operation):
        self.cancel_edits(clear=operation == 'initialize_both')
        if operation == 'realtime_both' and self.window.tabs.currentWidget() is not self:
            return
        panes = self.window.panes
        self.message = self.check(operation, [pane.backend.snapshot() for pane in panes])
        if self.message:
            self.refresh()
            return
        args = {} if operation == 'initialize_both' else {
            'values': [self.angle.value()] * 2, 'currents': [self.current.value()] * 2,
        }
        for pane in panes:
            for axis in pane.axes:
                axis.cancel_edits(clear=False)
        for index, pane in enumerate(panes):
            try:
                pane.backend.execute(operation, args)
            except Exception as error:
                self.window.stop_all(drive_reason=f'基板ID {index}の操舵指令失敗で停止: {error}')
                self.message = f'ID {index}で指令が成立しませんでした。4軸停止を要求しました。{error}'
                self.refresh()
                return
        self.active = operation
        self.message = '4軸の初期化を開始しました' if operation == 'initialize_both' else f'4軸を {self.angle.value():g}° に指令しました'
        self.refresh()

    def refresh(self):
        self.driving.refresh()
        states = [pane.backend.snapshot() for pane in self.window.panes]
        axes = [axis for state in states for axis in state['axes']]
        if self.active:
            unavailable = any(not pane.fresh(state) or state.get('error') or state.get('resetting')
                              for pane, state in zip(self.window.panes, states))
            initializing = self.active == 'initialize_both'
            interrupted = any(not a['initialised'] and a['phase'] != 'initialising' for a in axes) if initializing else any(
                a['phase'] != 'running' or a['mode'] != 'angle' for a in axes)
            if unavailable or interrupted:
                self.window.stop_all(drive_reason='4軸共通の操舵操作が中断したため停止')
                self.message = '4軸共通操作を終了し、両基板に停止を要求しました'
            elif initializing and all(a['initialised'] for a in axes):
                self.active = None
                self.message = '4軸の初期化が完了しました'

        for board, (pane, state) in enumerate(zip(self.window.panes, states)):
            fresh = pane.fresh(state)
            error = state.get('error')
            if error:
                name = FAULTS.get(error, ('異常',))[0]
                caption, color = f'異常停止  {name} ({error})', '#b32039'
            elif fresh:
                caption, color = f'{state["route"]} 接続済み', '#087f70'
            else:
                caption, color = ('接続中' if state.get('connecting') else '通信待ち'), '#875328'
            self.board_status[board].setText(caption)
            self.board_status[board].setStyleSheet(f'color:{color};')
            for index, axis in enumerate(state['axes']):
                phase, angle, duty, current, detail, sensors, trend = self.axis_status[2 * board + index]
                ready = fresh and axis['initialised']
                captions = {'initialising': INIT_STAGE_LABELS.get(axis.get('initial_stage'), '初期化中'),
                            'running': '角度保持' if axis['mode'] == 'angle' else 'Duty駆動',
                            'cooling': '冷却待ち'}
                if error or not fresh:
                    phase.setText('異常停止' if error else '通信待ち')
                else:
                    phase.setText(captions.get(axis['phase'], '初期化済み' if ready else '未初期化'))
                angle.setText(f"{axis['actual']:+.1f}°" if ready else '— °')
                duty.setText(f"{axis['duty']:+.1f}%" if fresh and axis.get('duty') is not None else '— %')
                measured = axis.get('measured_current')
                current.setText(f'{measured:.3f} A' if fresh and measured is not None else '— A')
                trend.average_label = '0.5ms平均 · 直近2秒' if state.get('protocol') == 'atlas' else '直近2秒'
                if fresh:
                    trend.push(state.get('sampled_at', time.monotonic()), measured)
                elif trend.online:
                    trend.update()
                trend.online = fresh
                limits = axis['allowed']
                detail.setText(f"目標 {axis['target']:+.1f}°  /  角度範囲 {limits['low']:+.1f}° ～ {limits['high']:+.1f}°"
                               if ready else '角度指令には初期化が必要' if fresh else '現在値は未取得')
                ab = axis.get('ab_count') if fresh else None
                spi = axis.get('spi_degrees') if fresh else None
                ab_text = f'{ab:,}' if ab is not None else '—'
                spi_text = f'{spi:.2f}°' if spi is not None else '—'
                sensors.setText(f'AB count {ab_text}  /  SPI角 {spi_text}')

        self.refresh_tuning(states)
        init_reason = self.check('initialize_both', states)
        angle_reason = self.check('realtime_both', states, check_values=False)
        # 個別タブと同じ0.1°刻みで、4軸すべてに許可される範囲だけを使う。
        limits = [a['allowed'] for a in axes]
        low = max(-18773, math.ceil(10 * max(limit['low'] for limit in limits)))
        high = min(18773, math.floor(10 * min(limit['high'] for limit in limits)))
        if not angle_reason and low >= high:
            angle_reason = '4軸共通の角度範囲と電流上限の取得を待っています'
        ready = not angle_reason
        if not ready:
            self.cancel_edits()
        with QSignalBlocker(self.angle), QSignalBlocker(self.slider), QSignalBlocker(self.current):
            if ready:
                self.angle.setRange(low / 10, high / 10)
                self.slider.setRange(low, high)
                self.current.setMaximum(MAX_CURRENT_A)
            self.slider.setValue(round(self.angle.value() * 10))
        for field in (self.angle, self.slider, self.current):
            field.setEnabled(ready)
        for value, item in zip(ANGLE_PRESETS, self.quick_angles):
            item.setEnabled(ready and low <= value * 10 <= high)
        self.slider.setToolTip(f'4軸共通の角度範囲 {low / 10:g}° ～ {high / 10:g}°' if ready else angle_reason)
        self.initialize.setEnabled(not init_reason)
        self.initialize.setToolTip(init_reason)
        self.status.setText(self.message or angle_reason or '入力の変更で即時反映 · 停止は Esc')


class MultiBoardWindow(QMainWindow):
    def __init__(self, backends, auto_connect=True, unavailable=None):
        super().__init__()
        self.setWindowTitle('Dual Axis Studio V4 — 2基板 / 4ステア')
        self.setStyleSheet(STYLE)
        body = QWidget(); self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        header = QHBoxLayout()
        header.addWidget(text('Dual Axis Studio', section=True))
        header.addWidget(pill('2基板 / 4ステア', '#385877', '#e1ebf6'))
        header.addStretch()
        self.stop_button = button('■ 全停止  Esc', self.stop_all, danger=True)
        header.addWidget(self.stop_button); layout.addLayout(header)
        self.tabs = QTabWidget(); layout.addWidget(self.tabs)
        self.panes = []
        unavailable = unavailable or {}
        for index, backend in enumerate(backends):
            pane = BoardPane(backend, auto_connect=auto_connect, discovery_issue=unavailable.get(index))
            pane.allow_provision=False
            pane.setWindowFlags(Qt.WindowType.Widget)
            pane.identity.setText(f'基板{index} / g{2*index},g{2*index+1} / '
                                  f'{backend.transport.upper()} / offset {getattr(backend,"offset",0)}')
            for control in pane.findChildren(QPushButton):
                if '両軸停止' in control.text() and 'Esc' in control.text():
                    control.setText('■ この基板の両軸停止')
            self.tabs.addTab(pane, f'基板{index} · g{2*index}/g{2*index+1} · 未接続')
            if pane.discovery_issue:
                self.tabs.setTabToolTip(index, pane.discovery_issue)
            elif backend.transport == 'can' and backend.channel:
                self.tabs.setTabToolTip(index, f'{backend.channel} / 保守offset {backend.offset}')
            self.panes.append(pane)
        self.drive = C610Drive(backends,
                               automatic_test=all(getattr(b, 'automatic_test', False) for b in backends),
                               background=any(b.transport == 'can' for b in backends))
        self.common = CommonSteeringPane(self)
        self.tabs.addTab(self.common, '4軸共通')
        self.tabs.setCurrentWidget(self.common)
        self.tabs.currentChanged.connect(self.cancel_pending_edits)
        self.escape = QShortcut(QKeySequence('Escape'), self)
        self.escape.activated.connect(self.stop_all)
        self.status_timer = QTimer(self); self.status_timer.setInterval(200)
        self.status_timer.timeout.connect(self.refresh_status); self.status_timer.start()
        self.resize(1500, 930)
        self.refresh_status()

    def refresh_status(self):
        for index, pane in enumerate(self.panes):
            state = pane.backend.snapshot()
            status = 'FAULT' if state.get('error') else '接続中' if state.get('connected') else '未接続'
            self.tabs.setTabText(index, f'基板{index} · g{2*index}/g{2*index+1} · {status}')
        self.common.refresh()

    def stop_all(self, *, drive_reason='全停止を要求しました'):
        self.drive.stop(drive_reason)
        self.common.cancel_edits(clear=True)
        self.common.active = None
        self.common.message = '4軸停止を要求しました'
        # 一方の切断・例外で他方への停止要求を省略しない。
        for pane in self.panes:
            try:
                pane.stop_all()
            except Exception as error:
                pane.show_error(str(error))

    def cancel_pending_edits(self):
        self.common.cancel_edits()
        if self.common.tuning_timer.isActive():
            self.common.tuning_timer.stop()
            self.common.tuning_profiles = None
            self.common.tuning_result = '未反映の編集を取り消しました'

    def closeEvent(self, event):
        self.status_timer.stop()
        self.cancel_pending_edits()
        self.stop_all()
        self.drive.close()
        for pane in self.panes:
            pane.close()
        event.accept()


def create_window(args):
    routes, unavailable = None, {}
    if not args.snapshot and args.transport in ('can', 'auto') and not (args.channel or args.channel2):
        channels = [adapter['channel'] for adapter in detect()['adapters']]
        if channels or args.transport == 'can':
            routes, unavailable = discover_can_routes(channels)
    options_by_board = board_options(args, can_routes=routes)
    backends = []
    try:
        for index, options in enumerate(options_by_board):
            backend = create_backend(**options, log_dir=args.log_dir)
            backends.append(backend)
            backend.recorder.metadata(board_slot=index, global_axes=[2*index, 2*index+1],
                                      debug_offset=options['offset'], probe_serial=options['serial'])
        return MultiBoardWindow(backends, auto_connect=not bool(args.snapshot), unavailable=unavailable)
    except BaseException:
        for backend in backends:
            backend.close()
        raise
