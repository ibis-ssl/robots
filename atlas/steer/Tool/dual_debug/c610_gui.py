"""4軸共通画面のC610速度操作、車輪割り当て、受信表示を担当する。"""
from dataclasses import asdict
import json
from time import monotonic

from PySide6.QtCore import QSettings, QSignalBlocker, Qt
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QSlider

from .c610_drive import FEEDBACK_TIMEOUT, MAX_CURRENT, MAX_SPEED, SpeedTuning, TUNING_LIMITS, WheelConfig
from .model import CommandError
from .prototype import button, card, text


class C610Pane:
    def __init__(self, drive):
        self.drive = drive
        self.settings = QSettings('G474_SWCLDvier', 'DualAxisStudio')
        self.error = ''
        self.widget, layout = card()
        controls = QHBoxLayout()
        controls.addWidget(text('駆動速度', section=True))
        self.scope = QComboBox()
        self.scope.addItems(('4輪共通', 'g0 のみ', 'g1 のみ', 'g2 のみ', 'g3 のみ'))
        controls.addWidget(self.scope)
        self.target = QDoubleSpinBox()
        self.target.setDecimals(2)
        self.target.setRange(-MAX_SPEED, MAX_SPEED)
        self.target.setSingleStep(.05)
        self.target.setKeyboardTracking(False)
        self.target.setSuffix(' rps')
        self.target.setAccessibleName('車輪の目標速度')
        controls.addWidget(self.target)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(-round(MAX_SPEED * 100), round(MAX_SPEED * 100))
        self.slider.setAccessibleName('車輪の目標速度スライダー')
        self.slider.valueChanged.connect(lambda value: self.target.setValue(value / 100))
        controls.addWidget(self.slider, 1)
        self.current = QDoubleSpinBox()
        self.current.setRange(.05, MAX_CURRENT)
        self.current.setSingleStep(.05)
        self.current.setKeyboardTracking(False)
        self.current.setValue(.5)
        self.current.setSuffix(' A')
        controls.addWidget(text('電流上限'))
        controls.addWidget(self.current)
        self.start = button('駆動開始', self._start)
        self.stop = button('駆動停止', lambda: self.drive.stop(), danger=True)
        controls.addWidget(self.start)
        controls.addWidget(self.stop)
        layout.addLayout(controls)
        self.target.valueChanged.connect(self._set_target)

        tuning_row = QHBoxLayout()
        self.tuning_fields = {}
        tuning = self._load_tuning()
        for name, label, units, decimals, step in (
            ('kp', '速度P', 'A/rpm', 6, .0001),
            ('ki', '速度I', 'A/(rpm·s)', 6, .0001),
            ('integral_limit', '積分上限', 'A', 2, .05),
            ('ff_static', '静摩擦FF', 'A', 3, .01),
            ('ff_speed', '速度FF', 'A/rpm', 7, .00001),
            ('ramp', '加減速', 'rps/s', 1, 1.),
        ):
            field = QDoubleSpinBox()
            field.setDecimals(decimals)
            field.setRange(*TUNING_LIMITS[name])
            field.setSingleStep(step)
            field.setKeyboardTracking(False)
            field.setValue(getattr(tuning, name))
            field.setAccessibleName(label)
            field.setToolTip(f'{label} [{units}]')
            field.setMaximumWidth(120)
            self.tuning_fields[name] = field
            tuning_row.addWidget(text(label, muted=True))
            tuning_row.addWidget(field)
        tuning_row.addStretch()
        layout.addLayout(tuning_row)
        for field in self.tuning_fields.values():
            field.valueChanged.connect(self._save_tuning)
        self.current.valueChanged.connect(self._apply_tuning)

        table = QGridLayout()
        for column, label in enumerate(('車輪', 'C610 ID', '正方向', '目標 rps', '実速度 rps',
                                        '電流指令 A', '受信状態')):
            table.addWidget(text(label, muted=True), 0, column)
        self.config_fields = []
        self.readouts = []
        for wheel, config in enumerate(self._load()):
            row = wheel + 1
            table.addWidget(text(f'g{wheel} / ID{wheel // 2}側'), row, 0)
            esc_id = QComboBox()
            esc_id.addItems(('未割当', '1', '2', '3', '4'))
            esc_id.setCurrentIndex(config.esc_id)
            direction = QComboBox()
            direction.addItems(('+', '−'))
            direction.setCurrentIndex(config.direction == -1)
            fields = (esc_id, direction)
            self.config_fields.append(fields)
            for column, field in enumerate(fields, 1):
                table.addWidget(field, row, column)
            esc_id.currentIndexChanged.connect(self._save)
            direction.currentIndexChanged.connect(self._save)
            labels = [text('—') for _ in range(4)]
            for column, label in enumerate(labels, 3):
                table.addWidget(label, row, column)
            self.readouts.append(labels)
        layout.addLayout(table)
        self.status = text(muted=True)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.refresh()

    def _load(self):
        try:
            rows = json.loads(self.settings.value('c610/wheels', '[]'))
            configs = [WheelConfig(*row) for row in rows]
            if len(configs) == 4 and all(type(c.esc_id) is int and c.esc_id in range(5)
                                         and c.direction in (-1, 1) for c in configs):
                return configs
        except (ValueError, TypeError):
            pass
        return [WheelConfig(esc_id) for esc_id in range(1, 5)]

    def _configs(self):
        return tuple(WheelConfig(esc.currentIndex(), 1 if direction.currentIndex() == 0 else -1)
                     for esc, direction in self.config_fields)

    def _load_tuning(self):
        try:
            return SpeedTuning(**json.loads(self.settings.value('c610/speed_tuning', '{}')))
        except (ValueError, TypeError):
            return SpeedTuning()

    def _tuning(self):
        return SpeedTuning(**{name: field.value() for name, field in self.tuning_fields.items()})

    def _save_tuning(self):
        self.settings.setValue('c610/speed_tuning', json.dumps(asdict(self._tuning())))
        self._apply_tuning()

    def _apply_tuning(self):
        self.drive.configure(self._tuning(), self.current.value())

    def _save(self):
        self.settings.setValue('c610/wheels', json.dumps(
            [(config.esc_id, config.direction) for config in self._configs()]))
        self.error = ''
        self.refresh()

    def _start(self):
        selection = self.scope.currentIndex()
        wheels = (selection - 1,) if selection else (0, 1, 2, 3)
        try:
            self.drive.start(wheels, self._configs(), self.target.value(), self.current.value(), self._tuning())
            self.error = ''
        except CommandError as error:
            self.error = str(error)
        self.refresh()

    def _set_target(self, target):
        with QSignalBlocker(self.slider):
            self.slider.setValue(round(target * 100))
        try:
            self.drive.set_target(target)
            self.error = ''
        except CommandError as error:
            self.drive.stop(str(error))
            self.error = str(error)
        self.refresh()

    def refresh(self):
        state = self.drive.snapshot()
        active = state['active']
        self.start.setEnabled(not active)
        self.stop.setEnabled(bool(active))
        self.scope.setEnabled(not active)
        feedback = state['feedback']
        now = monotonic()
        candidates = []
        for board in range(2):
            ids = sorted(esc for (source, esc), sample in feedback.items()
                         if source == board and now - sample.received < FEEDBACK_TIMEOUT)
            candidates.append(f'ID{board}側 ' + (','.join(map(str, ids)) if ids else '—'))
        for wheel, config in enumerate(self._configs()):
            for field in self.config_fields[wheel]:
                field.setEnabled(not active)
            target, speed, current, status = self.readouts[wheel]
            target.setText(f"{state['target']:+.2f}" if wheel in active else '—')
            sample = feedback.get((wheel // 2, config.esc_id))
            fresh = sample is not None and now - sample.received < FEEDBACK_TIMEOUT
            speed.setText(f'{sample.speed * config.direction / 60:+.2f}' if fresh else '—')
            speed.setToolTip(f'{sample.rpm:+d} motor rpm / 電流raw {sample.current_raw}' if fresh else '')
            current.setText(f'{state["currents"].get(wheel, 0.):+.3f}' if config.esc_id else '—')
            status.setText('受信中' if fresh else '待機' if config.esc_id else '未割当')
        self.status.setText((self.error or state['message']) + '  ·  検出 ' + ' / '.join(candidates))
