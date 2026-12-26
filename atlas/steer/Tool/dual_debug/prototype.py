"""情報密度と異常表示を検討するQt試作。ダミー状態だけを扱い、実機通信は行わない。"""
import argparse
import math
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QMainWindow, QPushButton, QSizePolicy, QSlider, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)
from .gui import load_offscreen_fonts, number


STYLE = """
QMainWindow { background:#edf1f6; }
QWidget { color:#233248; font-family:'Yu Gothic UI'; font-size:12px; }
QFrame[card='true'] { background:white; border:1px solid #d9e1ec; border-radius:8px; }
QLabel { background:transparent; border:0; }
QLabel[muted='true'] { color:#697a91; font-size:11px; }
QLabel[metric='true'] { font:600 27px Consolas; color:#14263e; }
QLabel[section='true'] { font-weight:700; color:#44566f; }
QPushButton { min-height:19px; padding:2px 10px; background:white; border:1px solid #ccd6e4; border-radius:5px; font-weight:600; }
QPushButton:hover { background:#edf3fc; border-color:#7e9ed2; }
QPushButton:disabled { color:#9aa7b8; background:#f2f4f7; border-color:#e1e6ee; }
QPushButton[primary='true'] { background:#2762d7; color:white; border-color:#2762d7; }
QPushButton[primary='true']:disabled { color:#9aa7b8; background:#f2f4f7; border-color:#e1e6ee; }
QPushButton[danger='true'] { color:#b22036; background:#fff0f2; border-color:#df9aa6; }
QPushButton[reset='true'] { color:white; background:#b7253d; border-color:#b7253d; padding:7px 15px; }
QPushButton[reset='true']:disabled { color:#8a99ad; background:#f0f3f7; border-color:#d8e0ea; }
QPushButton[mode='true']:checked { color:#1957ba; background:#e6efff; border-color:#6b95db; }
QPushButton[mode='true']:checked:disabled { color:#7d91ad; background:#e7edf6; border-color:#ccd8e9; }
QDoubleSpinBox, QComboBox { min-height:19px; padding:2px 6px; background:white; border:1px solid #cbd6e4; border-radius:4px; }
QDoubleSpinBox:disabled, QComboBox:disabled { color:#8c9aad; background:#f1f4f8; border-color:#dde4ed; }
QSlider::groove:horizontal { height:4px; background:#e0e7f1; }
QSlider::sub-page:horizontal { background:#729be5; }
QSlider::handle:horizontal { width:11px; margin:-5px 0; border-radius:5px; background:#3267cd; }
QSlider:disabled { opacity:0.5; }
QTableWidget { background:white; border:0; gridline-color:#e8edf3; selection-background-color:#edf3fd; font-size:11px; }
QHeaderView::section { background:#f3f6fa; color:#64758c; border:0; padding:3px 7px; font-size:11px; }
QTableWidget::item { padding:2px 6px; }
"""


def text(value='', *, muted=False, section=False):
    widget=QLabel(value)
    widget.setProperty('muted',muted);widget.setProperty('section',section)
    return widget


def button(caption, callback=None, **properties):
    widget=QPushButton(caption)
    for key,value in properties.items():widget.setProperty(key,value)
    if callback:widget.clicked.connect(callback)
    return widget


def card():
    widget=QFrame();widget.setProperty('card',True)
    layout=QVBoxLayout(widget);layout.setContentsMargins(12,10,12,10);layout.setSpacing(7)
    return widget,layout


def pill(value, foreground, background):
    widget=text(value)
    widget.setStyleSheet(f'color:{foreground};background:{background};border-radius:4px;padding:3px 7px;font-weight:700;')
    return widget


SCENARIOS={
    'normal':('正常 / 角度保持',None),
    'sensor':('M1 センサー異常',dict(code=1,axis=1,title='角度センサーの更新停止',
        detected='M1 / MA732 の更新経過 27 ms',condition='更新停止が20 ms以上',
        present='更新再開：1 ms前に取得。異常は保持中。',cause='配線・電源・SPI通信を確認してください。発生原因は未特定です。')),
    'can':('CAN 通信異常',dict(code=2,axis=255,title='CAN通信異常',
        detected='CAN受信エラー / 通信断を検出',condition='FWのCAN異常検出',
        present='CANは未復旧。状態は最後に取得した値。',cause='CAN配線・終端抵抗・アダプターの接続を確認してください。')),
    'timing':('制御周期超過',dict(code=3,axis=255,title='制御周期の超過',
        detected='制御間隔 1,420 μs',condition='制御間隔が1,000 μsを超過',
        present='現在の制御間隔：500 μs。異常は保持中。',cause='制御処理の遅延を検出しました。割込み負荷・処理時間の履歴を確認してください。')),
}


class Trend(QWidget):
    """停止前後のダミー波形を省スペースで描画する。実測値の表示ではない。"""
    def __init__(self,axis):
        super().__init__();self.axis=axis;self.fault=True;self.phase=0
        self.setMinimumHeight(72);self.setMaximumHeight(104)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.width(),self.height();left,top,right,bottom=32,18,w-8,h-18
        p.fillRect(self.rect(),QColor('#f7f9fc'))
        p.setFont(QFont('Yu Gothic UI',8));p.setPen(QColor('#74849a'))
        p.drawText(7,12,'平均電流 / A');p.drawText(w-92,12,'ダミー · 直近2秒')
        for ratio,caption in ((0,'1.0'),(.5,'0.5'),(1,'0.0')):
            y=top+(bottom-top)*ratio;p.setPen(QColor('#e2e8f0'));p.drawLine(left,int(y),right,int(y))
            p.setPen(QColor('#8290a4'));p.drawText(5,int(y)+4,caption)
        path=QPainterPath()
        for i in range(121):
            current=.43+.055*math.sin(i*.19+self.phase+self.axis)+.018*math.sin(i*1.2)
            if self.fault and i>=76:current=.008+.003*math.sin(i)
            x=left+(right-left)*i/120;y=bottom-(bottom-top)*current
            if i==0:path.moveTo(x,y)
            else:path.lineTo(x,y)
        p.setPen(QPen(QColor('#3269cf' if self.axis==0 else '#0c8d82'),1.7));p.drawPath(path)
        if self.fault:
            x=left+(right-left)*76/120
            p.setPen(QPen(QColor('#c32e45'),1,Qt.PenStyle.DashLine));p.drawLine(int(x),top,int(x),bottom)
            p.drawText(int(x)+4,top+12,'異常検出・出力停止')
        p.setPen(QColor('#8190a5'));p.drawText(left,h-3,'−2 s');p.drawText(right-25,h-3,'現在')


class AxisCard(QFrame):
    """1軸の操作・初期化設定・計測を同じカードにまとめる試作表示。"""
    def __init__(self,axis,window):
        super().__init__();self.axis=axis;self.window=window;self.setProperty('card',True)
        body=QVBoxLayout(self);body.setContentsMargins(12,10,12,10);body.setSpacing(5)
        self.controls=[]
        heading=QHBoxLayout()
        heading.addWidget(pill(f'M{axis}','#2363c3' if axis==0 else '#07887b','#eaf1ff' if axis==0 else '#e4f5f0'))
        heading.addWidget(text(f'ステアリング {axis}',section=True));heading.addStretch()
        self.temperature=text('温度 — ℃',muted=True)
        heading.addWidget(self.temperature)
        self.status=pill('停止','#a22c40','#fff0f2');heading.addWidget(self.status)
        heading_box=QWidget();heading_box.setLayout(heading);heading.setContentsMargins(0,0,0,0);heading_box.setFixedHeight(27);body.addWidget(heading_box)
        metrics=QGridLayout();metrics.setHorizontalSpacing(12);metrics.setVerticalSpacing(1)
        self.metrics={};self.submetrics={}
        for column,(key,title) in enumerate((('angle','現在角度'),('duty','出力 Duty'),('current','平均電流'))):
            metrics.addWidget(text(title,muted=True),0,column)
            value=text();value.setProperty('metric',True);self.metrics[key]=value;metrics.addWidget(value,1,column)
            self.submetrics[key]=text('',muted=True);metrics.addWidget(self.submetrics[key],2,column)
            metrics.setColumnStretch(column,1)
        body.addLayout(metrics)
        self.mode=0
        self.mode_group=QButtonGroup(self);self.mode_group.setExclusive(True)
        self.mode_buttons=[];mode_row=QHBoxLayout();mode_row.setSpacing(4)
        for mode,caption in ((1,'Duty'),(0,'角度指令')):
            item=button(caption,mode=True);item.setCheckable(True);item.setChecked(mode==self.mode)
            self.mode_group.addButton(item,mode);self.mode_buttons.append(item);mode_row.addWidget(item)
            self.controls.append(item)
        self.mode_group.idClicked.connect(self.mode_changed)
        operation=QGridLayout();operation.setHorizontalSpacing(7);operation.setVerticalSpacing(5)
        operation.addWidget(text('操作モード'),0,0);operation.addLayout(mode_row,0,1,1,3)
        self.target=number(-470,470,45 if axis==0 else -30,' °');self.target.setMinimumWidth(70)
        self.duty=number(-80,80,0,' %');self.duty.setMinimumWidth(70)
        self.limit=number(.001,2,1,' A',3);self.limit.setMinimumWidth(70)
        operation.addWidget(text('目標角度'),1,0);operation.addWidget(self.target,1,1)
        operation.addWidget(text('電流制限'),1,2);operation.addWidget(self.limit,1,3)
        self.duty_label=text('Duty指令');operation.addWidget(self.duty_label,2,0);operation.addWidget(self.duty,2,1)
        self.range=text('角度範囲 −470° ～ +470°',muted=True);operation.addWidget(self.range,2,2,1,2)
        operation.setColumnStretch(1,1);operation.setColumnStretch(3,1);body.addLayout(operation)
        self.controls.extend((self.target,self.duty,self.limit))
        self.slider=QSlider(Qt.Orientation.Horizontal);self.slider.setRange(-4700,4700);self.slider.setValue(round(self.target.value()*10))
        self.slider.valueChanged.connect(lambda v:self.target.setValue(v/10));self.target.valueChanged.connect(lambda v:self.slider.setValue(round(v*10)))
        self.target.valueChanged.connect(lambda _:window.command(axis,'角度指令を変更'))
        self.duty.valueChanged.connect(lambda _:window.command(axis,'Duty指令を変更'))
        self.limit.valueChanged.connect(lambda _:window.command(axis,'電流制限を変更'))
        body.addWidget(self.slider);self.controls.append(self.slider)
        quick=QHBoxLayout();quick.setSpacing(5);self.angle_buttons=[]
        for caption,value in (('−90°',-90),('中立 0°',0),('+90°',90)):
            item=button(caption,lambda checked=False,v=value:self.target.setValue(v));quick.addWidget(item);self.controls.append(item);self.angle_buttons.append(item)
        self.stop=button('■ 軸停止',lambda:window.stop_axis(axis),danger=True);quick.addWidget(self.stop);body.addLayout(quick)
        init=QFrame();init.setStyleSheet('QFrame {background:#f3f6fa;border-radius:5px;}')
        init_layout=QGridLayout(init);init_layout.setContentsMargins(8,6,8,7);init_layout.setSpacing(5)
        init_layout.addWidget(text('角度初期化',section=True),0,0)
        self.init_state=text('未初期化',muted=True);init_layout.addWidget(self.init_state,0,1)
        self.initialise=button('初期化',lambda:window.initialise(axis));init_layout.addWidget(self.initialise,0,2)
        self.controls.append(self.initialise);self.init_fields=[];self.init_labels=[]
        for col,(name,value,suffix) in enumerate((('探索Duty',15,' %'),('中立上限',20,' %'),('初期化電流',1,' A'))):
            # Captions and values share a single compact row.
            field=number(.1 if col<2 else .001,20 if col<2 else 2,value,suffix,1 if col<2 else 3)
            field.setMinimumWidth(62);field.setMaximumWidth(82)
            caption=text(name,muted=True);self.init_labels.append(caption)
            pair=QHBoxLayout();pair.setSpacing(4);pair.addWidget(caption);pair.addWidget(field)
            init_layout.addLayout(pair,1,col);self.controls.append(field);self.init_fields.append(field)
        body.addWidget(init)
        details=QGridLayout();details.setSpacing(4);self.details={}
        for index,(key,caption) in enumerate((('ab','AB count'),('spi','SPI角'),('age','センサー更新'),('ref','角度基準'))):
            row,col=divmod(index,2);details.addWidget(text(caption,muted=True),row,col*2)
            value=text();value.setAlignment(Qt.AlignmentFlag.AlignRight);details.addWidget(value,row,col*2+1);self.details[key]=value
            details.setColumnStretch(col*2+1,1)
        body.addLayout(details)
        self.trend=Trend(axis);body.addWidget(self.trend,1)
        self.foot=text('指令の変更で即時反映 · 角度制御Duty上限20%',muted=True);body.addWidget(self.foot)

    def mode_changed(self,mode):
        if self.mode==mode:return
        self.mode=mode
        self.window.command(self.axis,'操作モードを変更');self.window.refresh()

    def refresh(self):
        fault=self.window.fault;ready=self.window.initialised[self.axis];stopped=self.window.stopped[self.axis]
        origin=fault and fault['axis']==self.axis
        caption='異常発生軸' if origin else '連動停止' if fault else '角度保持' if ready and not stopped else '停止 / 未初期化' if not ready else '停止'
        self.status.setText(caption)
        self.status.setStyleSheet(f'color:{"#b52139" if origin else "#875328" if fault else "#087f70"};background:{"#ffe4e9" if origin else "#fff2df" if fault else "#e4f5ef"};border-radius:4px;padding:3px 7px;font-weight:700;')
        self.setStyleSheet(f'QFrame[card="true"] {{border:{"2px solid #cf4258" if origin else "1px solid #df9caa" if fault else "1px solid #d9e1ec"};}}')
        measured=37.4 if self.axis==0 else -28.6
        active=ready and not stopped and not fault
        self.metrics['angle'].setText(f'{measured:+.1f}°' if ready else '— °')
        self.metrics['duty'].setText(f'{12.8 if self.axis==0 else -8.4:+.1f}%' if active else '0.0%')
        stale=fault and fault['code']==2
        self.metrics['current'].setText('— A' if stale else '0.438 A' if active else '0.008 A')
        self.submetrics['angle'].setText(f'停止直前 {measured:+.1f}°' if fault else f'目標 {self.target.value():+.1f}°' if ready else '角度の再初期化が必要')
        self.submetrics['duty'].setText('異常で出力停止' if fault else '上限 ±20% / 角度制御')
        self.submetrics['current'].setText('最終取得値 0.008 A' if stale else f'制限 {self.limit.value():.3f} A · 20ms平均')
        self.details['ab'].setText('−40,234' if self.axis==0 else '+30,769')
        self.details['spi'].setText('125.64°' if self.axis==0 else '262.88°')
        self.details['age'].setText('1 ms / 最終取得' if stale else '1 ms / 現在')
        self.details['ref'].setText('有効' if ready else '無効')
        self.init_state.setText('初期化済み' if ready else '未初期化')
        for widget in self.controls:widget.setEnabled(not fault)
        self.target.setEnabled(not fault and ready and self.mode==0)
        self.slider.setEnabled(self.target.isEnabled())
        for item in self.angle_buttons:item.setEnabled(self.target.isEnabled())
        self.duty.setEnabled(not fault and self.mode==1)
        self.trend.fault=bool(fault);self.trend.update()
        self.foot.setText('両軸停止中 · MCUリセット以外ではエラー解除不可' if fault else '入力の変更は模擬状態へ反映 · 実機送信なし')


class PrototypeWindow(QMainWindow):
    """FHD向けの密度・異常導線を確認する独立したダミー専用ウィンドウ。"""
    axis_class=AxisCard

    def __init__(self,scenario='sensor',animate=True):
        super().__init__();self.fault=None;self.initialised=[True,True];self.stopped=[False,False];self.events=[]
        self.setWindowTitle('Dual Axis Studio — GUI試作 / ダミーデータ専用')
        self.setStyleSheet(STYLE);self.resize(1500,860);self.setMinimumSize(1180,700)
        central=QWidget();self.setCentralWidget(central);root=QVBoxLayout(central)
        root.setContentsMargins(12,10,12,8);root.setSpacing(8)
        header=QHBoxLayout();header.setSpacing(10)
        logo=text('D²');logo.setStyleSheet('font:700 23px Consolas;color:white;background:#1e314b;border-radius:6px;padding:5px 9px;')
        header.addWidget(logo);title=text('Dual Axis Studio');title.setStyleSheet('font-size:18px;font-weight:700;');header.addWidget(title)
        header.addWidget(pill('V4 / 2軸','#526980','#e3eaf3'));header.addStretch()
        self.identity=pill('試作 · ダミーデータ · 実機接続なし','#705b2d','#fff0cb');header.addWidget(self.identity)
        header.addWidget(button('■ 両軸停止  Esc',self.stop_all,danger=True));root.addLayout(header)
        strip,strip_layout=card();strip_layout.setContentsMargins(10,4,10,4)
        line=QHBoxLayout();line.setSpacing(15);self.connection_line=line
        self.connection_text=text('● 模擬接続 CAN / COM12',section=True)
        line.addWidget(self.connection_text);line.addWidget(text('1 Mbps',muted=True))
        line.addWidget(text('電源 24.83 V'));line.addWidget(text('制御 2 kHz'));line.addWidget(text('状態更新 10 Hz'))
        line.addStretch();line.addWidget(text('表示シナリオ',muted=True))
        self.scenario=QComboBox()
        for key,(caption,_) in SCENARIOS.items():self.scenario.addItem(caption,key)
        self.scenario.setMinimumWidth(172);line.addWidget(self.scenario)
        strip_layout.addLayout(line);root.addWidget(strip)
        self.alarm=QFrame();self.alarm.setObjectName('alarm');alarm_layout=QHBoxLayout(self.alarm);alarm_layout.setContentsMargins(13,9,13,9);alarm_layout.setSpacing(14)
        self.severity=text();self.severity.setMinimumWidth(93);alarm_layout.addWidget(self.severity)
        alarm_words=QVBoxLayout();alarm_words.setSpacing(3);self.alarm_title=text();self.alarm_title.setStyleSheet('font-size:16px;font-weight:700;')
        self.alarm_sub=text();alarm_words.addWidget(self.alarm_title);alarm_words.addWidget(self.alarm_sub)
        alarm_layout.addLayout(alarm_words,1)
        self.reset=button('復帰：MCUリセット',self.reset_mcu,reset=True);alarm_layout.addWidget(self.reset)
        root.addWidget(self.alarm)
        middle=QHBoxLayout();middle.setSpacing(9)
        self.axes=[self.axis_class(i,self) for i in (0,1)]
        for axis in self.axes:middle.addWidget(axis,1)
        self.diagnostic,diag=card();self.diagnostic.setMinimumWidth(270);self.diagnostic.setMaximumWidth(330)
        diag.setSpacing(6)
        detail_heading=QHBoxLayout();detail_heading.addWidget(text('異常の詳細',section=True));detail_heading.addStretch()
        self.latch=pill('LATCH','#a62a3d','#ffedf0');detail_heading.addWidget(self.latch);diag.addLayout(detail_heading)
        self.detail_title=text();self.detail_title.setWordWrap(True);self.detail_title.setStyleSheet('font-size:15px;font-weight:700;')
        diag.addWidget(self.detail_title)
        self.detail_rows={};detail_grid=QGridLayout();detail_grid.setHorizontalSpacing(8);detail_grid.setVerticalSpacing(7)
        for key,caption in (('time','発生時刻'),('axis','発生箇所'),('detected','検出値'),('condition','停止条件'),('present','現在の状態')):
            row=len(self.detail_rows)
            detail_grid.addWidget(text(caption,muted=True),row,0,Qt.AlignmentFlag.AlignTop)
            value=text();value.setWordWrap(True);detail_grid.addWidget(value,row,1);self.detail_rows[key]=value
        detail_grid.setColumnStretch(1,1);diag.addLayout(detail_grid)
        self.cause=text();self.cause.setWordWrap(True);diag.addWidget(self.cause)
        for heading,copy in (
            ('異常時の停止範囲','M0 / M1の両軸を停止。角度基準を無効化。'),
            ('復帰手順','① 原因を確認\n② MCUリセット\n③ 角度を再初期化')):
            diag.addWidget(text(heading,section=True));value=text(copy);value.setWordWrap(True);diag.addWidget(value)
        diag.addStretch()
        diag.addWidget(text('エラー解除：MCUリセットのみ',section=True))
        self.detail_note=text('発生時の記録項目は提案です。\nすべてダミー値です。',muted=True);self.detail_note.setWordWrap(True);diag.addWidget(self.detail_note)
        middle.addWidget(self.diagnostic);root.addLayout(middle,1)
        logs,log_layout=card();log_layout.setContentsMargins(10,6,10,6);log_layout.setSpacing(4)
        log_heading=QHBoxLayout();log_heading.addWidget(text('イベント履歴',section=True));log_heading.addStretch()
        log_heading.addWidget(text('発生 → 停止 → 復帰を追跡 / 新しい順',muted=True));log_layout.addLayout(log_heading)
        self.log=QTableWidget(0,4);self.log.setHorizontalHeaderLabels(['時刻','種別','対象','内容'])
        self.log.verticalHeader().hide();self.log.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.log.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows);self.log.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.log.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch)
        for col,width in ((0,105),(1,66),(2,75)):self.log.setColumnWidth(col,width)
        self.log.verticalHeader().setDefaultSectionSize(23);self.log.setFixedHeight(94)
        log_layout.addWidget(self.log);root.addWidget(logs)
        self.footer=QWidget();footer=QHBoxLayout(self.footer);footer.setContentsMargins(0,0,0,0);footer.addWidget(text('操作変更はダミー状態にのみ反映。基板・モーターへの送信はありません。',muted=True));footer.addStretch()
        footer.addWidget(text('電流：20ms平均 · 表示値はすべてサンプル',muted=True));root.addWidget(self.footer)
        self.scenario.currentIndexChanged.connect(self.select_scenario)
        index=list(SCENARIOS).index(scenario);self.scenario.blockSignals(True);self.scenario.setCurrentIndex(index);self.scenario.blockSignals(False)
        self.apply_scenario(scenario)
        self.timer=QTimer(self);self.timer.setInterval(100);self.timer.timeout.connect(self.animate)
        if animate:self.timer.start()

    def add_event(self,kind,axis,message):
        self.events.insert(0,(datetime.now(timezone(timedelta(hours=9))).strftime('%H:%M:%S.%f')[:-3],kind,axis,message))
        self.log.setRowCount(min(12,len(self.events)))
        for row,event in enumerate(self.events[:12]):
            for col,value in enumerate(event):
                item=QTableWidgetItem(value)
                if event[1]=='異常':item.setForeground(QColor('#b52039'));item.setBackground(QColor('#fff0f2'))
                self.log.setItem(row,col,item)

    def select_scenario(self):self.apply_scenario(self.scenario.currentData())

    def apply_scenario(self,key):
        self.fault=SCENARIOS[key][1]
        self.initialised=[not bool(self.fault)]*2;self.stopped=[bool(self.fault)]*2
        self.event_time=datetime.now(timezone(timedelta(hours=9))).strftime('%H:%M:%S.%f')[:-3]
        self.add_event('状態','基板','模擬接続 CAN / 1 Mbps / 状態更新 10 Hz')
        if self.fault:
            self.add_event('停止','M0 / M1','出力を停止。角度基準を無効化。エラーを保持。')
            self.add_event('異常',f'M{self.fault["axis"]}' if self.fault['axis']<2 else '基板',self.fault['title']+' — '+self.fault['detected'])
        else:self.add_event('操作','M0 / M1','角度初期化済み。ダミー目標を保持中。')
        self.refresh()

    def refresh(self):
        fault=self.fault
        offline=fault and fault['code']==2
        self.connection_text.setText('● CAN通信断 / 最終取得値（模擬）' if offline else '● 模擬接続 CAN / COM12')
        self.connection_text.setStyleSheet('color:#b32039;font-weight:700;' if offline else 'color:#405d7e;font-weight:700;')
        self.alarm.setStyleSheet('QFrame#alarm {background:#ffedf0;border:1px solid #e59ba8;border-left:5px solid #bc2942;border-radius:6px;}' if fault else 'QFrame#alarm {background:#e7f5ef;border:1px solid #a7d5c3;border-left:5px solid #158568;border-radius:6px;}')
        self.severity.setText('■ FAULT\n異常停止' if fault else '● NORMAL\n異常なし')
        self.severity.setStyleSheet(f'color:{"#b32039" if fault else "#087657"};font-weight:700;font-size:13px;')
        self.alarm_title.setText((f'M{fault["axis"]}  ' if fault and fault['axis']<2 else '')+fault['title'] if fault else '異常なし — '+('操作可能' if all(self.initialised) else '角度の再初期化が必要'))
        normal_status='MCUリセット後は出力0で待機。角度操作には再初期化が必要です。' if not all(self.initialised) else '両軸停止・出力0で待機中。' if all(self.stopped) else '角度保持中。値の変更は模擬状態へ反映します。'
        self.alarm_sub.setText(f'code {fault["code"]}  ·  両軸出力停止  ·  エラー保持中  ·  検出 {self.event_time}' if fault else normal_status)
        self.latch.setText('保持中' if fault else '正常')
        self.latch.setStyleSheet('padding:3px 7px;border-radius:4px;font-weight:700;'+('color:#a62a3d;background:#ffedf0;' if fault else 'color:#087657;background:#e5f6ed;'))
        self.reset.setEnabled(bool(fault));self.detail_title.setText(fault['title'] if fault else '現在、異常はありません')
        self.detail_title.setStyleSheet(f'font-size:15px;font-weight:700;color:{"#b32039" if fault else "#087657"};')
        values=dict(time=self.event_time if fault else '—',axis=(f'M{fault["axis"]} / code {fault["code"]}' if fault['axis']<2 else f'基板全体 / code {fault["code"]}') if fault else '—',
            detected=fault['detected'] if fault else '—',condition=fault['condition'] if fault else '—',present=fault['present'] if fault else '模擬センサー・通信は正常')
        for key,value in self.detail_rows.items():value.setText(values[key])
        self.cause.setText(fault['cause'] if fault else 'シナリオを切り替えると、異常検出・連動停止・復帰の表示を確認できます。')
        for axis in self.axes:axis.refresh()

    def command(self,axis,description):
        if self.fault:return
        self.stopped[axis]=False
        self.add_event('操作',f'M{axis}',description+'（ダミー）');self.refresh()

    def stop_axis(self,axis):
        self.stopped[axis]=True;self.add_event('停止',f'M{axis}','停止指示。'+('異常は保持。' if self.fault else '出力0で待機。'));self.refresh()

    def stop_all(self):
        self.stopped=[True,True];self.add_event('停止','M0 / M1','両軸停止。'+('異常は保持。' if self.fault else '出力0で待機。'));self.refresh()

    def reset_mcu(self):
        self.fault=None;self.initialised=[False,False];self.stopped=[True,True]
        self.add_event('復帰','基板','MCUリセットを模擬。異常解除・角度未初期化・出力0。')
        self.scenario.blockSignals(True);self.scenario.setCurrentIndex(0);self.scenario.blockSignals(False);self.refresh()

    def initialise(self,axis):
        if self.fault:return
        self.initialised[axis]=True;self.stopped[axis]=True
        self.add_event('操作',f'M{axis}','角度初期化の完了を模擬。出力0で待機。');self.refresh()

    def animate(self):
        for axis in self.axes:
            axis.trend.phase+=.09;axis.trend.update()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if not hasattr(self,'log'):return
        compact=self.height()<800
        for axis in self.axes:
            axis.trend.setVisible(not compact);axis.foot.setVisible(not compact)
        self.log.setFixedHeight(72 if compact else 94)
        self.footer.setVisible(not compact)

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape:self.stop_all()
        else:super().keyPressEvent(event)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario',choices=SCENARIOS,default='sensor')
    parser.add_argument('--snapshot',type=Path)
    parser.add_argument('--width',type=int,default=1500);parser.add_argument('--height',type=int,default=860)
    args=parser.parse_args(argv)
    if args.snapshot:os.environ['QT_QPA_PLATFORM']='offscreen'
    app=QApplication.instance() or QApplication(sys.argv[:1]);load_offscreen_fonts()
    app.setFont(QFont('Yu Gothic UI',9))
    window=PrototypeWindow(args.scenario,animate=not bool(args.snapshot))
    width,height=args.width,args.height
    if not args.snapshot:
        area=app.primaryScreen().availableGeometry();width=min(width,area.width()-30);height=min(height,area.height()-60)
    window.resize(width,height);window.show()
    if args.snapshot:
        app.processEvents();args.snapshot.parent.mkdir(parents=True,exist_ok=True)
        assert window.grab().save(str(args.snapshot));window.close();return 0
    return app.exec()


if __name__=='__main__':raise SystemExit(main())
