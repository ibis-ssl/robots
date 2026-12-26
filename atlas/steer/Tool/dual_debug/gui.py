"""PySide6製の2軸デバッグGUI。表示とイベントだけを担当し、操作は独立バックエンドへ渡す。"""
import argparse
import os
from pathlib import Path
import sys
import time
import threading

from PySide6.QtCore import Qt, QSignalBlocker, QTimer, Signal
from PySide6.QtGui import QFont, QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QBoxLayout, QCheckBox, QComboBox, QDoubleSpinBox,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QMainWindow, QProgressBar, QPushButton,
    QScrollArea, QSlider, QTabWidget, QTextEdit, QVBoxLayout, QWidget)
from .transports import create_backend
from .model import DEFAULT_CURRENT_A, MAX_CURRENT_A


STYLE = """
QMainWindow, QScrollArea { background: #f2f4f8; }
QWidget { color: #27364d; font-family: 'Yu Gothic UI'; font-size: 12px; }
QFrame[panel='true'] { background: white; border: 1px solid #e0e6ef; border-radius: 10px; }
QFrame#header { background: white; border-bottom: 1px solid #e0e6ef; }
QLabel { background: transparent; border: none; }
QLabel#title { font-size: 20px; font-weight: 700; }
QLabel#eyebrow { color: #8896aa; font-size: 10px; font-weight: 600; }
QLabel#muted { color: #8896aa; font-size: 11px; }
QLabel#actual { font-family: Consolas; font-size: 36px; }
QLabel#error { color: #bc4a58; font-size: 11px; }
QPushButton { background: white; border: 1px solid #dbe3ee; border-radius: 6px; padding: 8px 14px; font-weight: 600; }
QPushButton:hover { background: #f2f6fd; }
QPushButton:disabled { color: #b2bdcc; background: #f5f7fa; border-color: #e6ebf1; }
QPushButton#primary { color: white; background: #326ce5; border: none; }
QPushButton#primary:hover { background: #245bcc; }
QPushButton#primary:disabled { background: #d5dfef; color: #f5f7fa; }
QPushButton#danger { color: #b13847; background: #fff3f4; border: 1px solid #efced3; }
QPushButton[route='true']:checked { color: #2863da; background: #edf3ff; border-color: #a8c0ef; }
QTabWidget::pane { border: 0; background: white; }
QTabBar::tab { padding: 10px 26px; color: #8a97a9; border-bottom: 2px solid #edf0f5; }
QTabBar::tab:selected { color: #326ce5; border-bottom-color: #326ce5; }
QDoubleSpinBox, QComboBox { background: white; border: 1px solid #dbe3ee; border-radius: 5px; padding: 5px 7px; }
QDoubleSpinBox:disabled { color: #b4becc; background: #f6f8fa; }
QSlider::groove:horizontal { height: 5px; border-radius: 2px; background: #e8edf5; }
QSlider::sub-page:horizontal { background: #85a7ee; border-radius: 2px; }
QSlider::handle:horizontal { width: 13px; margin: -5px 0; border-radius: 6px; background: #326ce5; }
QProgressBar { background: #edf1f7; border: none; border-radius: 3px; max-height: 5px; }
QProgressBar::chunk { background: #7198e4; border-radius: 3px; }
QTextEdit { background: white; border: none; color: #6d809b; font-family: Consolas; font-size: 11px; }
QCheckBox { spacing: 7px; color: #64748b; }
"""


def label(text='', name=None):
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    return widget


def panel():
    widget = QFrame()
    widget.setProperty('panel', True)
    return widget


def set_checked(widget, value):
    with QSignalBlocker(widget):
        widget.setChecked(value)


class NumberBox(QDoubleSpinBox):
    def textFromValue(self, value):
        return f'{value:g}'


def number(low, high, value, suffix='', decimals=1):
    widget = NumberBox()
    widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    widget.setDecimals(decimals)
    widget.setRange(low, high)
    widget.setValue(value)
    widget.setSuffix(suffix)
    widget.setMinimumWidth(96)
    widget.setAlignment(Qt.AlignmentFlag.AlignRight)
    return widget


class AxisPanel(QFrame):
    def __init__(self, axis, invoke):
        super().__init__()
        self.axis, self.invoke = axis, invoke
        self.setProperty('panel', True)
        self.setMinimumWidth(470)
        self.accent = '#326ce5' if axis == 0 else '#168f86'
        self.snapshot = None
        body = QVBoxLayout(self)
        body.setContentsMargins(20, 18, 20, 16)
        body.setSpacing(10)
        heading = QHBoxLayout()
        badge = label(f'M{axis}')
        badge.setStyleSheet(f'background: {"#edf3ff" if axis == 0 else "#eaf7f3"}; color: {self.accent}; border-radius: 7px; padding: 8px; font: bold 19px Consolas;')
        names = QVBoxLayout()
        names.addWidget(label(f'ステアリング {axis}'))
        names.addWidget(label('INDEPENDENT AXIS', 'eyebrow'))
        heading.addWidget(badge)
        heading.addLayout(names)
        heading.addStretch()
        self.status = label('未接続')
        heading.addWidget(self.status)
        body.addLayout(heading)
        self.tabs = QTabWidget()
        self.manual_page = QWidget()
        self.angle_page = QWidget()
        self.tabs.addTab(self.manual_page, 'マニュアル Duty')
        self.tabs.addTab(self.angle_page, '角度指定')
        readout = QHBoxLayout()
        position = QVBoxLayout()
        self.position_caption = label('現在角度 / 未初期化', 'muted')
        self.actual = label('— °', 'actual')
        position.addWidget(self.position_caption)
        position.addWidget(self.actual)
        output = QVBoxLayout()
        self.duty_output = label('+0 %')
        self.duty_output.setStyleSheet(f'color: {self.accent}; font: 22px Consolas;')
        self.angle_error = label('角度誤差の判定なし', 'muted')
        output.addWidget(label('出力 Duty', 'muted'))
        output.addWidget(self.duty_output)
        output.addWidget(self.angle_error)
        readout.addLayout(position)
        readout.addStretch()
        readout.addLayout(output)
        body.addLayout(readout)
        body.addWidget(self.tabs)
        manual = QVBoxLayout(self.manual_page)
        manual.setContentsMargins(0, 8, 0, 0)
        note = label('初期角度・原点に依存せず指定Dutyで駆動します。\nSPIエンコーダーとの角度差は判定しません。', 'muted')
        note.setWordWrap(True)
        note.setStyleSheet('background:#f5f7fb; padding:10px; border-radius:6px; color:#75869f;')
        manual.addWidget(note)
        duty_row = QHBoxLayout()
        duty_row.addWidget(label('Duty 指令'))
        duty_row.addStretch()
        self.duty = number(-80, 80, 0, ' %')
        self.duty.setAccessibleName(f'M{axis} Dutyパーセント')
        duty_row.addWidget(self.duty)
        manual.addLayout(duty_row)
        self.duty_slider = QSlider(Qt.Orientation.Horizontal)
        self.duty_slider.setRange(-800, 800)
        self.duty_slider.setValue(0)
        self.duty.valueChanged.connect(lambda value: self.duty_slider.setValue(round(value * 10)))
        self.duty_slider.valueChanged.connect(lambda value: self.duty.setValue(value / 10))
        manual.addWidget(self.duty_slider)
        marks = QHBoxLayout()
        marks.addWidget(label('−80%', 'muted'))
        marks.addStretch()
        marks.addWidget(label('0', 'muted'))
        marks.addStretch()
        marks.addWidget(label('+80%', 'muted'))
        manual.addLayout(marks)
        self.duty_buttons = []
        manual.addLayout(self.quick_buttons(self.duty, [(-15, '−15%'), (0, '0%'), (15, '+15%')], self.duty_buttons))
        manual.addStretch()
        angle = QVBoxLayout(self.angle_page)
        angle.setContentsMargins(0, 8, 0, 0)
        init_row = QHBoxLayout()
        self.init_status = label('○ 未初期化', 'muted')
        self.init_button = QPushButton('角度初期化')
        self.init_button.clicked.connect(lambda: self.invoke('initialize', axis=axis, **self.initialization_settings()))
        init_row.addWidget(self.init_status)
        init_row.addStretch()
        init_row.addWidget(self.init_button)
        angle.addLayout(init_row)
        init_parameters=QHBoxLayout()
        self.init_duty=number(.1,20,15,' %')
        self.init_neutral_duty=number(.1,20,20,' %')
        self.init_current=number(.001,MAX_CURRENT_A,DEFAULT_CURRENT_A,' A',3)
        self.init_duty.setSingleStep(.5);self.init_neutral_duty.setSingleStep(.5);self.init_current.setSingleStep(.05)
        for title,widget in (('探索Duty',self.init_duty),('中立上限',self.init_neutral_duty),('初期化電流',self.init_current)):
            init_parameters.addWidget(label(title,'muted'));init_parameters.addWidget(widget)
            widget.setToolTip('初期化ボタンを押した時点で送信します。編集中は駆動しません。')
        angle.addLayout(init_parameters)
        self.allowed_text = label('端位置を確認後、中立点へ移動します。完了まで角度指令は無効です。', 'muted')
        self.allowed_text.setWordWrap(True)
        angle.addWidget(self.allowed_text)
        target_row = QHBoxLayout()
        target_row.addWidget(label('目標角度'))
        target_row.addStretch()
        self.target = number(-1080, 1080, 0, ' °')
        self.target.setAccessibleName(f'M{axis} 目標角度')
        target_row.addWidget(self.target)
        angle.addLayout(target_row)
        self.target_slider = QSlider(Qt.Orientation.Horizontal)
        self.target_slider.setRange(-4700, 4700)
        self.target.valueChanged.connect(self.target_changed)
        self.target_slider.valueChanged.connect(lambda value: self.target.setValue(value / 10))
        angle.addWidget(self.target_slider)
        self.range_labels = label('—        中立 0°        —', 'muted')
        self.range_labels.setAlignment(Qt.AlignmentFlag.AlignCenter)
        angle.addWidget(self.range_labels)
        self.target_buttons = []
        angle.addLayout(self.quick_buttons(self.target, [(-90, '−90°'), (0, '中立 0°'), (90, '+90°')], self.target_buttons))
        self.mechanical = label('機械端 —  /  各端から30°のマージン  /  —', 'muted')
        self.mechanical.setAlignment(Qt.AlignmentFlag.AlignCenter)
        angle.addWidget(self.mechanical)
        angle.addStretch()
        parameters = QHBoxLayout()
        parameters.addWidget(label('電流上限', 'muted'))
        self.current = number(.001, MAX_CURRENT_A, DEFAULT_CURRENT_A, ' A', 3)
        self.current.setSingleStep(.05)
        parameters.addWidget(self.current)
        parameters.addStretch()
        parameters.addWidget(label('指令の変更で即時反映', 'muted'))
        body.addLayout(parameters)
        self.validation = label('', 'error')
        self.validation.setMinimumHeight(17)
        body.addWidget(self.validation)
        actions = QHBoxLayout()
        self.stop_button = QPushButton(f'■ M{axis} 停止')
        self.stop_button.setObjectName('danger')
        self.stop_button.clicked.connect(lambda: self.invoke('stop', axis=axis))
        actions.addWidget(self.stop_button)
        body.addLayout(actions)
        timing = QHBoxLayout()
        self.timing = label('開始操作待ち', 'muted')
        self.progress = QProgressBar()
        self.progress.setRange(0, 3000)
        self.progress.setTextVisible(False)
        self.reason = label('待機', 'muted')
        timing.addWidget(self.timing)
        timing.addWidget(self.progress, 1)
        body.addLayout(timing)
        body.addWidget(self.reason)
        telemetry = QGridLayout()
        self.readouts = {}
        for column, (key, title) in enumerate([('ab_count', 'AB / count'), ('spi_degrees', 'SPI / °'), ('measured_current', '平均電流 / A'), ('reference', '角度基準')]):
            telemetry.addWidget(label(title, 'eyebrow'), 0, column)
            value = label('—')
            if key=='measured_current':
                value.setToolTip('PWM周期内16点 × 10周期の平均を取得し、最大20 msの移動平均を表示します。IPROPIによる電流の大きさの推定値です。')
            value.setStyleSheet('font:12px Consolas; color:#5e7491;')
            telemetry.addWidget(value, 1, column)
            self.readouts[key] = value
        body.addLayout(telemetry)
        self.tabs.currentChanged.connect(lambda index: self.invoke('mode', axis=axis, mode='manual' if index == 0 else 'angle'))
        self.duty.valueChanged.connect(self.validate)
        self.target.valueChanged.connect(self.validate)
        self.change_timer = QTimer(self)
        self.change_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.change_timer.setInterval(100)
        self.edit_pending=False
        self.change_timer.timeout.connect(self.flush_edit)
        self.duty.valueChanged.connect(self.edited)
        self.target.valueChanged.connect(self.edited)
        self.current.valueChanged.connect(self.edited)

    def initialization_settings(self):
        return {'search_duty':self.init_duty.value(),'neutral_duty':self.init_neutral_duty.value(),'current':self.init_current.value()}

    def edited(self, *_):
        if not self.snapshot or not self.snapshot[1]:return
        axis=self.snapshot[0]
        if axis['phase']=='initialising' or axis['cool']>0:return
        if self.tabs.currentIndex()==0 and self.duty.value()==0:
            self.change_timer.stop()
            self.edit_pending=False
            self.invoke('stop',axis=self.axis)
            return
        self.edit_pending=True
        if not self.change_timer.isActive():self.change_timer.start()

    def flush_edit(self):
        if not self.edit_pending:
            self.change_timer.stop();return
        self.edit_pending=False
        self.send_realtime()

    def cancel_realtime(self):
        self.change_timer.stop()
        self.edit_pending=False
        with QSignalBlocker(self.duty):self.duty.setValue(0)
        with QSignalBlocker(self.duty_slider):self.duty_slider.setValue(0)

    def send_realtime(self):
        if not self.snapshot or not self.snapshot[1]:return
        operation='duty' if self.tabs.currentIndex()==0 else 'angle'
        self.invoke('realtime',axis=self.axis,mode='manual' if operation=='duty' else 'angle',
                    value=self.duty.value() if operation=='duty' else self.target.value(),current=self.current.value())

    def quick_buttons(self, field, values, buttons=None):
        layout = QHBoxLayout()
        layout.addStretch()
        for value, caption in values:
            button = QPushButton(caption)
            button.clicked.connect(lambda checked=False, value=value: self.select_value(field,value))
            layout.addWidget(button)
            if buttons is not None:
                buttons.append(button)
        layout.addStretch()
        return layout

    def select_value(self,field,value):
        unchanged=field.value()==value
        field.setValue(value)
        if unchanged:self.edited()

    def target_changed(self, value):
        with QSignalBlocker(self.target_slider):
            self.target_slider.setValue(round(value * 10))

    def validate(self, *_):
        if not self.snapshot:
            return
        axis, connected = self.snapshot
        manual = axis['mode'] == 'manual'
        error = ''
        if not manual and axis['initialised'] and not axis['allowed']['low'] <= self.target.value() <= axis['allowed']['high']:
            error = f"指定可能範囲 {axis['allowed']['low']:g}° 〜 +{axis['allowed']['high']:g}°"
        self.validation.setText(error)

    def refresh(self, axis, connected, fault=False):
        old = self.snapshot[0] if self.snapshot else None
        self.snapshot = axis, connected and not fault
        manual = axis['mode'] == 'manual'
        busy = axis['phase'] in ('running', 'initialising')
        ready = connected and not fault and axis['phase'] == 'idle' and axis['cool'] <= 0
        with QSignalBlocker(self.tabs):
            self.tabs.setCurrentIndex(0 if manual else 1)
        self.tabs.tabBar().setEnabled(not busy)
        self.status.setText('異常停止' if fault else '未接続' if not connected else '初期化中' if axis['phase'] == 'initialising' else '駆動中' if axis['phase'] == 'running' else '冷却中' if axis['cool'] else '操作可能')
        self.status.setStyleSheet(f'color:{self.accent if ready or busy else "#9a804f"};font-weight:600;')
        self.position_caption.setText('現在角度 / 機械中立基準' if axis['initialised'] else '現在角度 / 未初期化')
        self.actual.setText(f"{axis['actual']:+.1f} °" if connected and axis['initialised'] else '— °')
        self.duty_output.setText(f"{axis['duty']:+.1f} %")
        self.angle_error.setText('角度誤差の判定なし' if manual else f"目標との差 {axis['angle_error']:+.1f}°" if axis['initialised'] else '角度基準なし')
        self.init_status.setText('◌ ' + axis['reason'] if axis['phase'] == 'initialising' else '● 初期化済み' if axis['initialised'] else '○ 未初期化')
        self.init_button.setText('再初期化' if axis['initialised'] else '角度初期化')
        self.init_button.setEnabled(ready)
        for widget in (self.init_duty,self.init_neutral_duty,self.init_current):widget.setEnabled(not busy and not fault)
        if axis['initialised']:
            low, high = axis['allowed']['low'], axis['allowed']['high']
            self.allowed_text.setText(f'指定可能範囲 {low:g}° 〜 +{high:g}° / 各機械端から30°内側')
            self.range_labels.setText(f'{low:g}°                 中立 0°                 +{high:g}°')
            self.mechanical.setText(f"機械端 {axis['low']:g}°     ← 30° →     +{axis['high']:g}° 機械端")
            with QSignalBlocker(self.target_slider):
                self.target_slider.setRange(round(low * 10), round(high * 10))
                self.target_slider.setValue(round(self.target.value() * 10))
            if old and not old['initialised']:
                with QSignalBlocker(self.target):self.target.setValue(0)
        else:
            self.allowed_text.setText('端位置を確認後、中立点へ移動します。完了まで角度指令は無効です。')
            self.range_labels.setText('—                 中立 0°                 —')
            self.mechanical.setText('機械端 —  /  各端から30°のマージン  /  —')
        for widget in (self.duty, self.duty_slider, self.current, *self.duty_buttons):
            widget.setEnabled(connected and not fault and axis['phase']!='initialising' and axis['cool']<=0)
        for widget in (self.target, self.target_slider, *self.target_buttons):
            widget.setEnabled(connected and not fault and axis['phase']!='initialising' and axis['cool']<=0 and axis['initialised'])
        self.timing.setText(f"冷却 {axis['cool']:.1f} s" if axis['cool'] else '停止まで継続' if axis.get('continuous') and axis['phase']=='running' else f"残り {max(0, axis['seconds'] - axis['elapsed']):.1f} s" if axis['phase'] == 'running' else '初期化中' if axis['phase'] == 'initialising' else '指令の変更待ち')
        self.progress.setValue(round(axis['cool'] / 30 * 3000) if axis['cool'] else round((1 - axis['elapsed'] / axis['seconds']) * 3000) if axis['phase'] == 'running' else 0)
        self.reason.setText(axis['reason'])
        self.readouts['ab_count'].setText(f"{axis['ab_count']:,}" if connected else '—')
        self.readouts['spi_degrees'].setText(f"{axis['spi_degrees']:.1f}" if connected else '—')
        self.readouts['measured_current'].setText(f"{axis['measured_current']:.3f}" if connected and axis['measured_current'] is not None else 'NA')
        self.readouts['reference'].setText('確定 / 0°基準' if axis['initialised'] else '未確定')
        self.validate()


class MainWindow(QMainWindow):
    operation_done = Signal(object)
    def __init__(self, backend=None, *, animate=True, auto_connect=True):
        super().__init__()
        self.backend = backend or create_backend('mock')
        initial = self.backend.execute('status')
        if not initial['connected'] and all(axis['phase'] == 'idle' for axis in initial['axes']):
            self.backend.execute('mode', {'axis': 0, 'mode': 'angle'})
        self.last_events = None
        self._closing=False
        self._was_connected=False
        self.operation_done.connect(self.finish_action)
        self.setWindowTitle('Dual Axis Studio — ' + ('Python GUI Mockup' if self.backend.transport=='mock' else 'CAN / RTT Debug'))
        self.resize(1320, 940)
        self.setMinimumSize(760, 700)
        self.setStyleSheet(STYLE)
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        header = QFrame()
        header.setObjectName('header')
        top = QHBoxLayout(header)
        top.setContentsMargins(28, 14, 28, 14)
        mark = label('D²')
        mark.setStyleSheet('background:#23334a;color:white;border-radius:8px;padding:8px 12px;font:bold 24px Consolas;')
        title = QVBoxLayout()
        title.addWidget(label('Dual Axis Studio   V4', 'title'))
        title.addWidget(label('ステアリング・デバッグコンソール', 'muted'))
        top.addWidget(mark)
        top.addLayout(title)
        top.addStretch()
        top.addWidget(label('●  PYTHON GUI MOCK  /  実機送信なし' if self.backend.transport == 'mock' else '●  LIVE DEVICE  /  実機操作', 'eyebrow'))
        stop = QPushButton('■ 両軸停止   Esc')
        stop.setObjectName('danger')
        stop.clicked.connect(lambda: self.action('stop'))
        top.addWidget(stop)
        root.addWidget(header)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        scroll.setWidget(content)
        root.addWidget(scroll)
        body = QVBoxLayout(content)
        body.setContentsMargins(26, 20, 26, 18)
        body.setSpacing(16)
        connection = panel()
        line = QHBoxLayout(connection)
        line.setContentsMargins(18, 14, 18, 14)
        labels = QVBoxLayout()
        labels.addWidget(label('CONNECTION', 'eyebrow'))
        self.connection_state = label('○ 未接続')
        labels.addWidget(self.connection_state)
        line.addLayout(labels)
        self.route_buttons = {}
        for route, text in [('CAN', 'CAN'), ('RTT', 'RTT / ST-Link')]:
            button = QPushButton(text)
            button.setCheckable(True)
            button.setProperty('route', True)
            button.clicked.connect(lambda checked=False, route=route: self.action('route', route=route, auto=False))
            line.addWidget(button)
            self.route_buttons[route] = button
        self.auto_route = QCheckBox('自動選択')
        self.auto_route.toggled.connect(lambda checked: self.action('route', auto=checked))
        line.addWidget(self.auto_route)
        self.route_note = label('CANを優先', 'muted')
        line.addWidget(self.route_note)
        line.addStretch()
        self.adapter_name = label('CANRush / USB CAN', 'muted')
        line.addWidget(self.adapter_name)
        self.connect_button = QPushButton('接続する ↗')
        self.connect_button.setObjectName('primary')
        self.connect_button.clicked.connect(self.connect_clicked)
        line.addWidget(self.connect_button)
        body.addWidget(connection)
        fault_line=QHBoxLayout()
        self.fault_status=label('異常状態：未取得','muted')
        self.fault_status.setWordWrap(True)
        fault_line.addWidget(self.fault_status,1)
        self.reset_button=QPushButton('復帰：MCUリセット')
        self.reset_button.setToolTip('両軸を停止してMCUを再起動します。エラーはリセット時だけ解除されます。再接続後は角度の再初期化が必要です。')
        self.reset_button.clicked.connect(lambda:self.action('reset'))
        fault_line.addWidget(self.reset_button)
        body.addLayout(fault_line)
        heading = QHBoxLayout()
        names = QVBoxLayout()
        names.addWidget(label('AXIS CONTROL', 'eyebrow'))
        names.addWidget(label('M0 / M1 を、それぞれ独立操作'))
        heading.addLayout(names)
        heading.addStretch()
        self.voltage = label('電源 —   |   上限2 A   ·   連続3秒   ·   冷却30秒', 'muted')
        heading.addWidget(self.voltage)
        body.addLayout(heading)
        together=QHBoxLayout()
        self.init_both=QPushButton('M0 / M1 同時角度初期化')
        self.init_both.clicked.connect(lambda:self.action('initialize_both',configs=[c.initialization_settings() for c in self.cards]))
        self.angle_both=QPushButton('両軸の目標角を同時反映')
        self.angle_both.clicked.connect(self.apply_both_angles)
        together.addWidget(self.init_both);together.addWidget(self.angle_both);together.addStretch()
        together.addWidget(label('指令・状態更新 約10 Hz','muted'))
        body.addLayout(together)
        self.cards_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.cards_layout.setSpacing(18)
        self.cards = [AxisPanel(i, self.action) for i in (0, 1)]
        for card in self.cards:
            self.cards_layout.addWidget(card, 1)
        body.addLayout(self.cards_layout)
        bottom = QHBoxLayout()
        logs = panel()
        log_layout = QVBoxLayout(logs)
        log_layout.addWidget(label('操作ログ'))
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(82)
        self.log_view.setMinimumHeight(65)
        log_layout.addWidget(self.log_view)
        bottom.addWidget(logs, 1)
        demo = panel()
        demo_layout = QVBoxLayout(demo)
        demo_layout.addWidget(label('モック設定 / 画面確認用'))
        self.adapter_present = QCheckBox('CANアダプター接続あり')
        self.adapter_present.toggled.connect(lambda checked: self.action('adapter', present=checked))
        demo_layout.addWidget(self.adapter_present)
        speed = QHBoxLayout()
        speed.addWidget(label('デモ時間', 'muted'))
        self.speed = QComboBox()
        self.speed.addItems(['×1', '×5', '×10'])
        self.speed.setCurrentIndex(1)
        speed.addWidget(self.speed)
        speed.addWidget(label('冷却も同じ倍率', 'muted'))
        demo_layout.addLayout(speed)
        demo.setVisible(self.backend.transport == 'mock')
        bottom.addWidget(demo)
        body.addLayout(bottom)
        self.message = label('表示値・可動範囲はサンプルです。実機への接続・指令送信は行いません。' if self.backend.transport=='mock' else '実機モード。値を変更すると即時反映します。0%・停止・Esc・切断で停止。電流上限2 A。摩擦停止を機械端として採用しないでください。', 'muted')
        self.message.setWordWrap(True)
        body.addWidget(self.message)
        self.shortcut = QShortcut(QKeySequence('Escape'), self)
        self.shortcut.activated.connect(lambda: self.action('stop'))
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.animate)
        self.previous_time = time.monotonic()
        self.refresh()
        if animate:
            self.timer.start()
        if auto_connect:QTimer.singleShot(0,self.start_connection)

    def start_connection(self):
        if not self._closing and not self.backend.execute('status')['connected']:
            self.action('connect')

    def connect_clicked(self):
        state = self.backend.execute('status')
        self.action('disconnect' if state['connected'] or state.get('connecting') else 'connect')

    def apply_both_angles(self):
        for card in self.cards:
            card.change_timer.stop();card.edit_pending=False
        self.action('realtime_both',values=[c.target.value() for c in self.cards],currents=[c.current.value() for c in self.cards])

    def action(self, operation, **args):
        if operation in ('stop','disconnect','initialize_both','reset'):
            for card in self.cards:
                if operation!='stop' or args.get('axis') in (None,card.axis):card.cancel_realtime()
        if operation in ('realtime','realtime_both') or (operation=='stop' and 'axis' in args):
            try:
                self.backend.execute('realtime_stop' if operation=='stop' else operation,args)
                self.finish_action((operation,None))
            except Exception as error:self.finish_action((operation,str(error)))
            return
        if self.backend.transport == 'mock':
            try:
                self.backend.execute(operation, args)
                self.finish_action((operation, None))
            except (ValueError, OSError) as error:
                self.finish_action((operation, str(error)))
            return
        def run():
            try:
                self.backend.execute(operation, args)
                if not self._closing:self.operation_done.emit((operation, None))
            except Exception as error:
                if not self._closing:self.operation_done.emit((operation, str(error)))
        threading.Thread(target=run, daemon=True, name='gui-command').start()
        self.message.setText(operation + ' 処理中…')

    def finish_action(self, outcome):
        operation, error = outcome
        self.message.setObjectName('error' if error else 'muted')
        self.message.setText(error or ('モック操作。実機への送信なし。' if self.backend.transport=='mock' else operation + ' 実行完了'))
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
        self.refresh()

    def animate(self):
        now = time.monotonic()
        delta = min(.2, now - self.previous_time)
        self.previous_time = now
        if self.backend.transport == 'mock':
            self.backend.execute('advance', {'seconds': delta * [1, 5, 10][self.speed.currentIndex()]})
        self.refresh()

    def refresh(self):
        state = self.backend.execute('status')
        fault=state.get('error',0)
        if (self._was_connected and not state['connected']) or fault or state.get('resetting'):
            for card in self.cards:card.cancel_realtime()
        self._was_connected=state['connected']
        self.init_both.setEnabled(state['connected'] and not fault and all(a['phase']=='idle' and a['cool']<=0 for a in state['axes']))
        self.angle_both.setEnabled(state['connected'] and not fault and all(a['initialised'] and a['cool']<=0 and a['phase']!='initialising' and (a['phase']!='running' or a['mode']=='angle') for a in state['axes']))
        names={1:'角度センサー異常',2:'CAN異常',3:'制御周期超過',4:'原点探索異常',5:'校正異常'}
        axis=state.get('fault_axis',255)
        if state.get('resetting'):fault_text='MCUリセット中・再接続待ち。駆動は再開しません。'
        elif fault:fault_text=f'異常停止：{names.get(fault,"不明な異常")}（code {fault} / '+(f'M{axis}' if axis in (0,1) else '基板全体')+'）'+('' if state['connected'] else '［直近の取得状態］')+' — MCUリセットでのみ解除'
        else:fault_text='異常なし' if state['connected'] else '異常状態：未取得'
        self.fault_status.setText(fault_text)
        self.fault_status.setStyleSheet('color:#bc4a58;font-weight:600;' if fault else 'color:#23876b;')
        self.reset_button.setEnabled(state['connected'] and not state.get('resetting'))
        self.connection_state.setText('● ' + state['route'] + ' 接続済み' if state['connected'] else '◌ 接続中' if state.get('connecting') else '○ 未接続')
        self.connection_state.setStyleSheet('color:#23876b;' if state['connected'] else 'color:#8896aa;')
        for route, button in self.route_buttons.items():
            set_checked(button, route == state['route'])
            button.setEnabled(not state['connected'] and not state.get('connecting'))
        set_checked(self.auto_route, state['auto'])
        self.auto_route.setEnabled(not state['connected'] and not state.get('connecting'))
        set_checked(self.adapter_present, state['adapter_present'])
        self.route_note.setText(('CANを優先検出' if state['route'] == 'CAN' else 'CANなし → RTT') if state['auto'] else '手動選択')
        self.adapter_name.setText('CANRush / USB CAN' if state['route'] == 'CAN' and state['adapter_present'] else 'CANアダプターなし' if state['route'] == 'CAN' else 'ST-Link / RTT')
        self.connect_button.setText('切断する' if state['connected'] else '接続中止' if state.get('connecting') else '接続する ↗')
        self.connect_button.setEnabled(True)
        policy = '自動テスト · 冷却30秒' if state.get('automatic_test',True) else 'ユーザー操作 · 冷却待ちなし'
        duration='連続3秒' if state.get('automatic_test',True) else '停止まで継続'
        self.voltage.setText((f'電源 {state["battery"]:.1f} V' if state['connected'] and state['battery'] is not None else '電源 —') + '   |   上限2 A   ·   '+duration+'   ·   ' + policy)
        for card, axis in zip(self.cards, state['axes']):
            card.refresh(axis, state['connected'],bool(fault))
        if self.last_events != state['events']:
            self.last_events = state['events']
            self.log_view.setPlainText('\n'.join(f"{event['time']}   {event['message']}" for event in state['events'][:20]) or '接続・初期化・指令・停止を記録します。')

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'cards_layout'):
            direction = QBoxLayout.Direction.TopToBottom if self.width() < 1050 else QBoxLayout.Direction.LeftToRight
            self.cards_layout.setDirection(direction)

    def closeEvent(self, event):
        self._closing=True
        for card in self.cards:card.cancel_realtime()
        self.timer.stop()
        self.backend.close()
        event.accept()


def load_offscreen_fonts():
    """WindowsのoffscreenプラグインでもOS既存フォントで描画できるようにする。"""
    if os.name == 'nt' and QApplication.platformName() == 'offscreen':
        folder = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
        for name in ('YuGothR.ttc', 'YuGothM.ttc', 'YuGothB.ttc', 'segoeui.ttf', 'segoeuib.ttf', 'consola.ttf', 'consolab.ttf', 'seguisym.ttf'):
            path = folder / name
            if path.is_file():
                QFontDatabase.addApplicationFont(str(path))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--transport', choices=('auto','mock','rtt','can'), default='auto')
    p.add_argument('--channel')
    p.add_argument('--serial', default='')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=19021)
    p.add_argument('--snapshot', type=Path, help='画面操作なしでオフスクリーンPNGを生成して終了する')
    p.add_argument('--demo-state', action='store_true', help='M0初期化済み・M1手動の表示例')
    args = p.parse_args(argv)
    if args.snapshot:
        os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    app = QApplication.instance() or QApplication(sys.argv[:1])
    load_offscreen_fonts()
    app.setFont(QFont('Yu Gothic UI', 10))
    backend = create_backend('mock' if args.snapshot or args.demo_state else args.transport, host=args.host, port=args.port, channel=args.channel, serial=args.serial, automatic_test=False)
    if args.demo_state:
        backend.execute('connect')
        backend.execute('initialize', {'axis': 0})
        backend.execute('advance', {'seconds': 33})
    window = MainWindow(backend, animate=not bool(args.snapshot), auto_connect=not bool(args.snapshot))
    if args.demo_state:
        window.cards[0].target.setValue(90)
        if args.snapshot:
            window.resize(1320, 1060)
    window.show()
    if args.snapshot:
        app.processEvents()
        args.snapshot.parent.mkdir(parents=True, exist_ok=True)
        if not window.grab().save(str(args.snapshot)):
            raise RuntimeError('PNG保存に失敗しました')
        window.close()
        return 0
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
