"""高密度2軸GUI。CAN/RTTの実状態表示・明示操作・異常復帰を担当し、通信はバックエンドへ委譲する。"""
import argparse
from collections import deque
from datetime import datetime, timezone, timedelta
import math
import os
from pathlib import Path
import sys
import threading
import time

from PySide6.QtCore import QUrl, Qt, QSignalBlocker, QTimer, Signal
from PySide6.QtGui import QDesktopServices, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QWidget
from .gui import load_offscreen_fonts
from .prototype import AxisCard, PrototypeWindow, button, text
from .model import MAX_CURRENT_A
from .atlas_protocol import INIT_CURRENT_LIMIT_A, INIT_DUTY_LIMIT_PERCENT

EDIT_INTERVAL_MS = 100
ANGLE_PRESETS = (-90, 0, 90)
ANGLE_PRESET_LABELS = ('−90°', '中立 0°', '+90°')
INIT_STAGE_LABELS = {1: '片端を探索', 2: '反対端を探索', 3: '中立へ移動'}


FAULTS={
    1:('角度センサー異常','磁気センサー未取得 / 更新停止20 ms以上','配線・電源・SPI通信を確認してください。'),
    2:('CAN異常','FWのCAN異常検出','CAN配線・終端抵抗・アダプターを確認してください。'),
    3:('制御周期超過','制御間隔が1,000 μsを超過','割込み負荷と制御処理の実行時間を確認してください。'),
    4:('原点探索異常','原点探索の監視条件に抵触','可動範囲・負荷・センサーを確認してください。'),
    5:('校正異常','校正の監視条件に抵触','校正条件・機構・センサーを確認してください。'),
    6:('ロボット共通エラー','CAN 0x000のエラーを受信','送信元を含むロボット全体のエラー原因を確認してください。'),
}


class CurrentTrend(QWidget):
    """取得済みの平均電流だけを2秒の時系列で描画する。未取得区間は線をつながない。"""
    def __init__(self,axis):
        super().__init__();self.axis=axis;self.samples=deque(maxlen=80);self.fault_at=None;self.online=False
        self.setMinimumHeight(72);self.setMaximumHeight(104)

    def push(self,stamp,value):
        if not self.samples or stamp!=self.samples[-1][0]:self.samples.append((stamp,value))
        while self.samples and stamp-self.samples[0][0]>2:self.samples.popleft()
        self.update()

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.width(),self.height();left,top,right,bottom=32,18,w-8,h-18
        p.fillRect(self.rect(),QColor('#f7f9fc'));p.setFont(QFont('Yu Gothic UI',8));p.setPen(QColor('#74849a'))
        p.drawText(7,12,'平均電流 / A');p.drawText(w-125,12,getattr(self,'average_label','20ms平均 · 直近2秒'))
        valid=[v for _,v in self.samples if v is not None and math.isfinite(v)]
        full=max(1,math.ceil(max(valid,default=0)*2)/2)
        for ratio in (0,.5,1):
            y=top+(bottom-top)*ratio;p.setPen(QColor('#e2e8f0'));p.drawLine(left,int(y),right,int(y))
            p.setPen(QColor('#8290a4'));p.drawText(3,int(y)+4,f'{full*(1-ratio):.1f}')
        end=self.samples[-1][0] if self.samples else time.monotonic()
        path=QPainterPath();started=False;last=None
        for stamp,value in self.samples:
            if value is None or not math.isfinite(value):started=False;last=stamp;continue
            x=left+(right-left)*(1-(end-stamp)/2);y=bottom-(bottom-top)*value/full
            if not started or last is None or stamp-last>.35:path.moveTo(x,y)
            else:path.lineTo(x,y)
            started=True;last=stamp
        p.setPen(QPen(QColor('#3269cf' if self.axis==0 else '#0c8d82'),1.7));p.drawPath(path)
        if self.fault_at is not None and end-2<=self.fault_at<=end:
            x=left+(right-left)*(1-(end-self.fault_at)/2)
            p.setPen(QPen(QColor('#c32e45'),1,Qt.PenStyle.DashLine));p.drawLine(int(x),top,int(x),bottom)
        p.setPen(QColor('#8190a5'));p.drawText(left,h-3,'−2 s');p.drawText(right-45,h-3,'現在' if self.online else '最終取得')
        if not valid:p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'電流データ未取得')


class LiveAxisCard(AxisCard):
    """実状態に基づく有効条件と100msの指令集約。表示更新から駆動指令を発行しない。"""
    def __init__(self,axis,window):
        super().__init__(axis,window)
        self.mode=1;self.mode_group.button(1).setChecked(True);self.pending=False;self.previous_reference=False
        self.edit_timer=QTimer(self);self.edit_timer.setInterval(EDIT_INTERVAL_MS);self.edit_timer.setSingleShot(True)
        self.edit_timer.timeout.connect(self.flush_edit)
        self.position_limit=self.init_fields[1];self.position_limit.setRange(.1,80)
        self.init_labels[1].setText('移動上限')
        self.position_limit.setToolTip('角度指令と初期化の中立移動で共用するDuty上限。0.1～80%。変更だけでは駆動を開始しません。')
        self.position_timer=QTimer(self);self.position_timer.setInterval(100);self.position_timer.setSingleShot(True)
        self.position_timer.timeout.connect(self.flush_position_limit)
        self.position_limit.valueChanged.connect(self.position_edited)
        for field in (self.target,self.duty,self.limit):field.valueChanged.disconnect()
        self.slider.valueChanged.disconnect()
        with QSignalBlocker(self.target):self.target.setValue(0)
        with QSignalBlocker(self.slider):self.slider.setValue(0)
        self.target.valueChanged.connect(lambda _:self.edited('angle'))
        self.duty.valueChanged.connect(self.duty_edited)
        self.limit.valueChanged.connect(lambda _:self.edited('current'))
        self.slider.valueChanged.connect(self.slider_edited)
        for index,item in enumerate(self.angle_buttons):
            item.clicked.disconnect();item.clicked.connect(lambda checked=False,i=index:self.quick_value(i))
        old=self.trend;self.trend=CurrentTrend(axis);self.layout().replaceWidget(old,self.trend)
        old.hide();old.deleteLater()

    def cancel_edits(self,clear=True):
        self.edit_timer.stop();self.position_timer.stop();self.pending=False
        if clear:
            with QSignalBlocker(self.duty):self.duty.setValue(0 if self.mode else self.position_limit.value())
            for field in (self.target,self.slider):
                with QSignalBlocker(field):field.setValue(0)

    def duty_edited(self,value):
        if self.mode:self.edited('manual')
        else:self.position_limit.setValue(value)

    def position_edited(self,value):
        if not self.mode:
            with QSignalBlocker(self.duty):self.duty.setValue(value)
        # A limit edit changes configuration only; do not replay an unsent target.
        self.edit_timer.stop();self.pending=False
        if self.window.can_configure_position(self.axis):self.position_timer.start()

    def flush_position_limit(self):
        if not self.window.can_configure_position(self.axis):return
        if not self.window.request('angle_limit',axes=(self.axis,),axis=self.axis,duty_limit=self.position_limit.value()):
            self.position_timer.start()

    def mode_changed(self,mode):
        if self.mode==mode:return
        self.cancel_edits()
        self.window.switch_mode(self.axis,mode)
        with QSignalBlocker(self.mode_group):self.mode_group.button(self.mode).setChecked(True)

    def slider_edited(self,value):
        (self.duty if self.mode==1 else self.target).setValue(value/10)

    def quick_value(self,index):
        field=self.duty if self.mode==1 else self.target
        value=((-15,0,15) if self.mode==1 else ANGLE_PRESETS)[index]
        if field.value()==value:self.edited('manual' if self.mode==1 else 'angle')
        else:field.setValue(value)

    def edited(self,source):
        getattr(self.window,'recorder',None) and self.window.recorder.event('gui.input',source='gui',axis=self.axis,field=source,value=self.limit.value() if source=='current' else self.duty.value() if source=='manual' else self.target.value())
        if source==('manual' if self.mode==1 else 'angle'):
            with QSignalBlocker(self.slider):self.slider.setValue(round((self.duty if self.mode==1 else self.target).value()*10))
        if source not in ('current','manual' if self.mode==1 else 'angle'):return
        state=self.window.backend.snapshot()
        if not self.window.can_operate(state,self.axis):return
        if self.mode==1 and self.duty.value()==0:
            self.cancel_edits(clear=False);self.window.stop_axis(self.axis);return
        self.pending=True
        if not self.edit_timer.isActive():self.edit_timer.start()

    def flush_edit(self):
        self.pending=False
        state=self.window.backend.snapshot()
        if not self.window.can_operate(state,self.axis):return
        if self.mode==0 and not state['axes'][self.axis]['initialised']:return
        try:
            self.window.backend.execute('realtime',{'axis':self.axis,'mode':'manual' if self.mode==1 else 'angle',
                'value':self.duty.value() if self.mode==1 else self.target.value(),'current':self.limit.value(),
                **({'duty_limit':self.position_limit.value()} if not self.mode else {})})
            self.window.local_error=''
        except Exception as error:self.window.show_error(str(error))

    def initialization_settings(self):
        if self.window.state.get('protocol')=='atlas':return {}
        return dict(zip(('search_duty','neutral_duty','current'),(field.value() for field in self.init_fields)))

    def refresh(self):
        window=self.window;state=window.state;a=state['axes'][self.axis]
        fresh=window.fresh(state);fault=state.get('error',0);busy=self.axis in window.busy_axes or a['phase']=='initialising'
        ready=fresh and not fault and not busy and a['cool']<=0
        reference=bool(a['initialised']);running=a['phase']=='running'
        previous_mode=self.mode;mode=1 if a['mode']=='manual' else 0
        if self.axis not in window.busy_axes:self.mode=mode
        if previous_mode!=self.mode:
            with QSignalBlocker(self.duty):
                self.duty.setRange(-80,80) if self.mode else self.duty.setRange(.1,80)
                self.duty.setValue(0 if self.mode else self.position_limit.value())
        self.duty_label.setText('Duty指令' if self.mode else 'Duty上限')
        with QSignalBlocker(self.mode_group):self.mode_group.button(self.mode).setChecked(True)
        origin=fault and state.get('fault_axis')==self.axis
        caption='異常発生軸' if origin else '連動停止' if fault else '通信待ち' if not fresh else '初期化中' if busy else '冷却待ち' if a['cool'] else 'Duty駆動' if running and self.mode else '角度保持' if running else '停止'
        temperature=a.get('temperature')
        self.temperature.setText(f'温度 {temperature:.1f} ℃' if fresh and temperature is not None else '温度 — ℃')
        self.status.setText(caption)
        self.status.setStyleSheet(f'color:{"#b52139" if origin else "#875328" if fault or not fresh else "#087f70"};background:{"#ffe4e9" if origin else "#fff2df" if fault or not fresh else "#e4f5ef"};border-radius:4px;padding:3px 7px;font-weight:700;')
        self.setStyleSheet(f'QFrame[card="true"] {{border:{"2px solid #cf4258" if origin else "1px solid #df9caa" if fault else "1px solid #d9e1ec"};}}')
        current=a.get('measured_current');valid_current=current is not None and math.isfinite(current)
        self.metrics['angle'].setText(f'{a["actual"]:+.1f}°' if fresh and reference else '— °')
        self.metrics['duty'].setText(f'{a["duty"]:+.1f}%' if fresh and a.get('duty') is not None else '— %')
        self.metrics['current'].setText(f'{current:.3f} A' if fresh and valid_current else '— A')
        last=window.last_angles[self.axis]
        self.submetrics['angle'].setText(f'目標 {a["target"]:+.1f}°' if reference and fresh else f'直前の取得 {last:+.1f}°' if fault and last is not None else '角度未初期化' if fresh else '現在値は未取得')
        self.submetrics['duty'].setText('異常で両軸停止' if fault else '上限 ±80%' if self.mode else '追加上限なし（±100%）' if state.get('protocol')=='atlas' else f'上限 ±{self.position_limit.value():g}% / 中立移動と共用')
        average='0.5ms平均' if state.get('protocol')=='atlas' else '20ms平均'
        self.submetrics['current'].setText(f'設定 {a["current_limit"]:.3f} A · {average}' if fresh else '通信待ち · 現在値は未取得')
        self.details['ab'].setText(f'{a["ab_count"]:,}' if fresh and a.get('ab_count') is not None else '—')
        self.details['spi'].setText(f'{a["spi_degrees"]:.2f}°' if fresh and a.get('spi_degrees') is not None else '—')
        age=a.get('sensor_age_ms');self.details['age'].setText(f'{age} ms / 現在' if fresh and age is not None else '—')
        self.details['ref'].setText('有効' if reference and fresh else '無効')
        stage=INIT_STAGE_LABELS.get(a.get('initial_stage'),'初期化中')
        self.init_state.setText(stage if busy else '初期化済み' if reference else '未初期化')
        if reference:
            low,high=a['allowed']['low'],a['allowed']['high']
            with QSignalBlocker(self.target):self.target.setRange(low,high)
            self.range.setText(f'角度範囲 {low:g}° ～ {high:g}°')
        else:self.range.setText('角度指令には初期化が必要')
        if reference and not self.previous_reference:
            with QSignalBlocker(self.target):self.target.setValue(0)
        self.previous_reference=reference
        with QSignalBlocker(self.slider):
            self.slider.setRange(-800,800) if self.mode else self.slider.setRange(round(self.target.minimum()*10),round(self.target.maximum()*10))
            self.slider.setValue(round((self.duty if self.mode else self.target).value()*10))
        for item in self.controls:item.setEnabled(ready)
        self.target.setEnabled(ready and reference and not self.mode)
        configurable=window.can_configure_position(self.axis)
        self.duty.setEnabled(ready if self.mode else configurable)
        self.position_limit.setEnabled(configurable)
        self.slider.setEnabled(ready and (self.mode==1 or reference))
        for index,item in enumerate(self.angle_buttons):
            value=((-15,0,15) if self.mode else ANGLE_PRESETS)[index]
            item.setText((('−15%','0%','+15%') if self.mode else ANGLE_PRESET_LABELS)[index])
            item.setEnabled(ready and (self.mode==1 or reference and self.target.minimum()<=value<=self.target.maximum()))
        self.initialise.setEnabled(ready and a['phase']=='idle')
        self.stop.setEnabled(state['connected'] and not state.get('read_only'))
        self.trend.online=fresh
        if state.get('protocol')=='atlas':
            self.trend.average_label='0.5ms平均 · 直近2秒'
            self.init_fields[0].setEnabled(False);self.init_fields[2].setEnabled(False)
            with QSignalBlocker(self.init_fields[0]):
                self.init_fields[0].setMaximum(INIT_DUTY_LIMIT_PERCENT);self.init_fields[0].setValue(INIT_DUTY_LIMIT_PERCENT)
            self.init_labels[1].setText('角度上限')
            self.position_limit.setToolTip(f'通常角度制御は追加Duty上限なし（100%）。探索・中立移動はFW固定{INIT_DUTY_LIMIT_PERCENT:g}%です。')
            with QSignalBlocker(self.position_limit):
                self.position_limit.setRange(.5,100);self.position_limit.setValue(100)
            self.position_limit.setEnabled(False)
            if not self.mode:
                with QSignalBlocker(self.duty):self.duty.setRange(.5,100);self.duty.setValue(100)
                self.duty.setEnabled(False)
            with QSignalBlocker(self.init_fields[2]):self.init_fields[2].setValue(INIT_CURRENT_LIMIT_A)
            with QSignalBlocker(self.limit):
                self.limit.setDecimals(2);self.limit.setRange(.01,MAX_CURRENT_A);self.limit.setSingleStep(.01)
        self.foot.setText(f'冷却待ち {a["cool"]:.1f}秒' if a['cool'] else a.get('reason','') if busy else '両軸停止・エラー保持中' if fault else '入力の変更で即時反映 · 切替時は停止')


class DenseWindow(PrototypeWindow):
    """実機用の表示と非同期操作。起動・表示更新・再接続から指令を再生しない。"""
    axis_class=LiveAxisCard
    export_completed=Signal(object)
    completed=Signal(object)

    def __init__(self,backend,auto_connect=True,select_board=True):
        self.backend=backend;self.state=backend.snapshot();self.busy_axes=set();self.closing=False
        self.last_angles=[None,None];self.last_stamp=None;self.fault_record=None;self.seen_events=set()
        self.was_connected=False;self.ever_connected=False;self.was_resetting=False;self.local_error='';self.pending_actions=set()
        super().__init__('normal',animate=False)
        from .recorder import NullRecorder
        self.recorder=getattr(backend,'recorder',NullRecorder())
        heading=self.log.parentWidget().layout().itemAt(0).layout()
        for i in range(2,heading.count()):
            if heading.itemAt(i).widget():heading.itemAt(i).widget().hide()
        self.log_status=text('ログ開始中');heading.addWidget(self.log_status)
        self.log_open=button('保存先',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.recorder.path))) if self.recorder.path else None);heading.addWidget(self.log_open)
        self.log_export=button('異常保存 / ZIP',self.export_log);heading.addWidget(self.log_export)
        self.export_completed.connect(self.export_finished)
        self.setWindowTitle('Dual Axis Studio V4 — CAN / RTT')
        self.identity.setText('実機接続 / CAN・RTT' if backend.transport!='mock' else 'モック / 実機接続なし')
        self.identity.setStyleSheet('color:#385877;background:#e1ebf6;border-radius:4px;padding:3px 7px;font-weight:700;')
        line=self.connection_line
        while line.count():
            item=line.takeAt(0)
            if item.widget():item.widget().hide();item.widget().deleteLater()
        line.setSpacing(8)
        self.connection_text=text('未接続',section=True);line.addWidget(self.connection_text)
        self.route=QComboBox()
        for caption,value in (('自動','auto'),('CAN','can'),('RTT','rtt')):self.route.addItem(caption,value)
        route='auto' if self.state.get('auto') else self.state['route'].lower()
        self.route.setCurrentIndex(max(0,self.route.findData(route)));line.addWidget(self.route)
        self.connect_button=button('接続',self.connect_clicked);line.addWidget(self.connect_button)
        self.select_board=select_board
        self.connect_target=QComboBox()
        for caption,board_id in (('接続先 自動',None),('接続先 ID 0',0),('接続先 ID 1',1)):
            self.connect_target.addItem(caption,board_id)
        self.connect_target.setCurrentIndex(max(0,self.connect_target.findData(getattr(backend,'expected_board_id',None))))
        self.connect_target.setToolTip('切断後に接続先を選択できます。FlashのID設定とは別です。')
        line.addWidget(self.connect_target)
        self.board_selector=QComboBox();self.board_selector.addItems(('保存値 0','保存値 1'));line.addWidget(self.board_selector)
        self.board_save=button('Flash ID保存',lambda:self.request('provision',board_id=self.board_selector.currentIndex()));line.addWidget(self.board_save)
        self.read_axis=QComboBox();self.read_axis.addItems(('M0','M1'));line.addWidget(self.read_axis)
        self.lut_read=button('LUT読出',lambda:self.request('lut',axis=self.read_axis.currentIndex()));line.addWidget(self.lut_read)
        self._seen_board_id=object()
        self.battery=text('電源 —');line.addWidget(self.battery)
        self.update_rate=text('状態更新 —',muted=True);line.addWidget(self.update_rate);line.addStretch()
        self.init_both=button('両軸初期化',self.initialise_both);line.addWidget(self.init_both)
        self.angle_both=button('両軸角度反映',self.apply_both_angles);line.addWidget(self.angle_both)
        self.detail_grid_label=self.diagnostic.findChildren(QLabel)
        for item in self.detail_grid_label:
            if item.text()=='発生時刻':item.setText('GUI検知時刻')
        self.detail_note.setText('発生時の更新経過・処理時間は未記録。\n表示時の値と区別してください。')
        footer=self.footer.findChildren(QLabel)
        footer[0].setText('値の変更で即時反映。モード切替・停止・再接続後は指令を再開しません。')
        footer[-1].setText('電流：0.5ms平均(CAN) / 未取得はNA' if self.state.get('protocol')=='atlas' else '電流：未取得はNA')
        self.completed.connect(self.finish_action);self.timer.setInterval(50);self.timer.start()
        self.alarm_sub.setWordWrap(True)
        self.refresh()
        if auto_connect:QTimer.singleShot(0,lambda:self.request('connect'))

    def export_log(self):
        if not self.recorder.enabled:return
        self.recorder.trigger('manual_capture');self.log_export.setEnabled(False)
        future=self.recorder.export()
        def finished(future):
            try:result={'path':future.result()}
            except Exception as error:result={'error':str(error)}
            if not self.closing:self.export_completed.emit(result)
        future.add_done_callback(finished)

    def export_finished(self,result):
        self.log_export.setEnabled(True)
        self.log_status.setToolTip(result.get('path',result.get('error','')))

    def apply_scenario(self,key):pass # The layout constructor must never install sample values.

    def fresh(self,state):
        return state['connected'] and time.monotonic()-state.get('sampled_at',time.monotonic())<.5

    def can_operate(self,state,axis):
        return self.fresh(state) and not state.get('read_only') and state.get('drive_ready',True) and not state.get('error') and not state.get('resetting') and axis not in self.busy_axes and state['axes'][axis]['phase']!='initialising' and state['axes'][axis]['cool']<=0

    def can_configure_position(self,axis):
        state=self.backend.snapshot()
        return self.fresh(state) and not state.get('read_only') and state.get('drive_ready',True) and not state.get('error') and not state.get('resetting') and axis not in self.busy_axes

    def request(self,operation,axes=(),**args):
        if operation=='connect' and self.select_board and self.state.get('protocol')=='atlas':
            args['board_id']=self.connect_target.currentData()
        self.recorder.event('gui.action',source='gui',operation=operation,axes=list(axes),arguments=dict(args))
        key=(operation,tuple(axes))
        if self.closing or key in self.pending_actions:return False
        self.pending_actions.add(key)
        if operation!='angle_limit':self.busy_axes.update(axes)
        selected_route=self.route.currentData()
        def work():
            error=None
            try:
                if operation=='switch_mode':
                    self.backend.execute('stop',{'axis':args['axis']})
                    self.backend.execute('mode',{'axis':args['axis'],'mode':args['mode']})
                else:
                    if operation=='connect' and self.backend.transport!='mock':
                        self.backend.execute('route',{'auto':selected_route=='auto','route':selected_route.upper() if selected_route!='auto' else self.backend.transport.upper()})
                    self.backend.execute(operation,args)
            except Exception as caught:error=str(caught)
            if not self.closing:self.completed.emit((operation,tuple(axes),error))
        threading.Thread(target=work,daemon=True,name='dense-gui-command').start();self.refresh()
        return True

    def finish_action(self,result):
        operation,axes,error=result;self.pending_actions.discard((operation,axes))
        self.busy_axes={axis for op,axes in self.pending_actions if op!='angle_limit' for axis in axes}
        if error:self.show_error(error)
        else:self.local_error=''
        self.refresh()

    def show_error(self,message):
        self.local_error=message;self.add_event('拒否','操作',message)

    def connect_clicked(self):
        state=self.backend.snapshot()
        self.request('disconnect' if state['connected'] or state.get('connecting') else 'connect',axes=(0,1))

    def switch_mode(self,axis,mode):
        state=self.backend.snapshot()
        if not self.can_operate(state,axis):return
        self.request('switch_mode',axes=(axis,),axis=axis,mode='manual' if mode else 'angle')

    def command(self,axis,description):pass # Edits are collected by LiveAxisCard, not by the prototype callbacks.

    def stop_axis(self,axis):
        self.axes[axis].cancel_edits()
        if self.backend.snapshot().get('error'):self.stop_all();return
        try:self.backend.execute('realtime_stop',{'axis':axis})
        except Exception as error:self.show_error(str(error))

    def stop_all(self):
        for axis in self.axes:axis.cancel_edits()
        self.request('stop',axes=(0,1))

    def initialise(self,axis):
        self.axes[axis].cancel_edits()
        self.request('initialize',axes=(axis,),axis=axis,**self.axes[axis].initialization_settings())

    def initialise_both(self):
        for axis in self.axes:axis.cancel_edits()
        self.request('initialize_both',axes=(0,1),configs=[axis.initialization_settings() for axis in self.axes])

    def apply_both_angles(self):
        for axis in self.axes:axis.cancel_edits(clear=False)
        try:self.backend.execute('realtime_both',{'values':[a.target.value() for a in self.axes],'currents':[a.limit.value() for a in self.axes],
            'duty_limits':[a.position_limit.value() for a in self.axes]})
        except Exception as error:self.show_error(str(error))

    def reset_mcu(self):
        for axis in self.axes:axis.cancel_edits()
        self.last_angles=[None,None]
        for axis in self.axes:axis.trend.samples.clear();axis.trend.fault_at=None
        self.last_stamp=None
        self.request('reset',axes=(0,1))

    def animate(self):
        if self.backend.transport=='mock':self.backend.execute('advance',{'seconds':.05})
        self.refresh()

    def refresh(self):
        if hasattr(self,'log_status'):
            status=self.recorder.status();bad=status.get('state')=='error' or status.get('lost',0)>0 or status.get('export_error')
            self.log_status.setText(('● ログ保存異常' if bad else '● ログ保存中' if status['state']=='recording' else 'ログ '+status['state'])+f" / 欠損 {status.get('lost',0)}"+(f" / 異常 {status['incident_id'][:8]}" if status.get('incident_id') else ''))
            self.log_status.setStyleSheet('color:#b32039;font-weight:700' if bad else 'color:#087657')
            self.log_status.setToolTip(f"{status.get('path')}\n最終保存: {status.get('last_saved_utc')}\n{status.get('error') or ''}\nZIP: {status.get('last_export') or status.get('export_error') or ''}")
            self.log_open.setEnabled(bool(status.get('path')))
        if not hasattr(self,'connect_button'):return
        state=self.backend.snapshot();self.state=state;fresh=self.fresh(state)
        error=state.get('error',0);axis=state.get('fault_axis',255);resetting=state.get('resetting',False)
        if error or self.was_connected and not fresh or resetting and not self.was_resetting:
            for item in self.axes:item.cancel_edits()
        self.was_connected=fresh;self.ever_connected|=fresh;self.was_resetting=resetting
        stamp=state.get('sampled_at',time.monotonic() if self.backend.transport=='mock' else None)
        if fresh and stamp!=self.last_stamp:
            self.last_stamp=stamp
            for index,a in enumerate(state['axes']):
                self.axes[index].trend.push(stamp,a.get('measured_current'))
                if a['initialised']:self.last_angles[index]=a['actual']
        for event in reversed(state['events']):
            key=(event['time'],event['message'])
            if key not in self.seen_events:
                self.seen_events.add(key);self.add_event('状態','通信',event['message'])
        if len(self.seen_events)>400:self.seen_events=set((e['time'],e['message']) for e in state['events'])
        if error and (not self.fault_record or (self.fault_record['code'],self.fault_record['axis'])!=(error,axis)):
            self.fault_record={'code':error,'axis':axis,'time':datetime.now(timezone(timedelta(hours=9))).strftime('%H:%M:%S.%f')[:-3]}
            self.add_event('異常',f'M{axis}' if axis in (0,1) else '基板',f'FW code {error} / '+FAULTS.get(error,('不明な異常','',''))[0])
            for item in self.axes:item.trend.fault_at=stamp
        elif not error and fresh:self.fault_record=None
        channel=getattr(self.backend,'channel',None)
        route_name=state['route']+(f' / {channel}' if state['route']=='CAN' and channel else '')
        self.connection_text.setText(('● ' if fresh else '◌ ')+route_name+(' 接続済み' if fresh else ' 接続中' if state.get('connecting') else ' 未接続'))
        self.connection_text.setToolTip(f'CAN: {channel or "自動検出"}' if state['route']=='CAN' else f'RTT: {getattr(self.backend,"host","127.0.0.1")} / ST-Link {getattr(self.backend,"serial","") or "自動検出"}')
        self.connection_text.setStyleSheet(f'color:{"#087f70" if fresh else "#a44b38"};font-weight:700;')
        self.route.setEnabled(not state['connected'] and not state.get('connecting') and not self.pending_actions)
        if state.get('protocol') in ('atlas','rtt_read_only'):self.route.setEnabled(False)
        self.connect_target.setVisible(self.select_board and state.get('protocol')=='atlas')
        self.connect_target.setEnabled(not state['connected'] and not state.get('connecting') and not self.pending_actions)
        board_id=state.get('board_id')
        if board_id!=self._seen_board_id:
            self._seen_board_id=board_id
            if board_id in (0,1):self.board_selector.setCurrentIndex(board_id)
        self.board_save.setEnabled(state['connected'] and state.get('protocol')=='atlas' and not error and not self.busy_axes and getattr(self,'allow_provision',True))
        show_save=state.get('protocol')=='atlas' and getattr(self,'allow_provision',True)
        self.board_selector.setVisible(show_save);self.board_save.setVisible(show_save)
        self.lut_read.setEnabled(state['connected'] and state.get('protocol') in ('atlas','rtt_read_only'))
        if state.get('protocol') in ('atlas','rtt_read_only'):
            self.identity.setText(f'{state["route"]} / '+('読出し専用' if state.get('read_only') else f'board_id {board_id if board_id is not None else "未設定"}'))
        self.connect_button.setText('切断' if state['connected'] else '接続中止' if state.get('connecting') else '接続')
        self.connect_button.setEnabled(not any(op=='disconnect' for op,_ in self.pending_actions))
        self.battery.setText(f'電源 {state["battery"]:.2f} V' if fresh and state['battery'] is not None else '電源 —')
        period=state.get('sample_period_ms');self.update_rate.setText(f'更新 {1000/period:.1f} Hz' if fresh and period and period>0 else '状態更新 —')
        operating=fresh and not error and not resetting and not state.get('read_only') and state.get('drive_ready',True)
        self.init_both.setEnabled(operating and not self.busy_axes and all(a['phase']=='idle' and not a['cool'] for a in state['axes']))
        self.angle_both.setEnabled(operating and not self.busy_axes and all(a['initialised'] and a['phase']!='initialising' and not a['cool'] and (a['phase']!='running' or a['mode']=='angle') for a in state['axes']))
        self.reset.setEnabled(state['connected'] and not state.get('read_only') and not resetting and not any(op=='reset' for op,_ in self.pending_actions))
        lost=not fresh and self.ever_connected and state.get('connecting') and not resetting
        trouble=bool(error) or not fresh
        color='#b32039' if error or lost else '#875328' if not fresh else '#087657'
        self.alarm.setStyleSheet(f'QFrame#alarm {{background:{"#ffedf0" if error or lost else "#fff5e5" if not fresh else "#e7f5ef"};border:1px solid {"#e59ba8" if error or lost else "#d7c19c" if not fresh else "#a7d5c3"};border-left:5px solid {color};border-radius:6px;}}')
        self.severity.setStyleSheet(f'color:{color};font-weight:700;font-size:13px;')
        self.severity.setText('■ FAULT\n異常停止' if error else '■ LINK\n通信切断' if lost else '◌ WAIT\n通信待ち' if not fresh else '● NORMAL\n異常なし')
        if error:
            title,condition,cause=FAULTS.get(error,('不明な異常','FWエラー','コードを記録して確認してください。'))
            who=f'M{axis}' if axis in (0,1) else '基板全体'
            self.alarm_title.setText(f'{who}  {title}')
            self.alarm_sub.setText(f'code {error} · 両軸停止 · エラー保持中'+(' · 直近の取得状態' if not fresh else ''))
            self.detail_title.setText(title)
            values=dict(time=self.fault_record['time'],axis=f'{who} / code {error}',detected='FWが異常を検出。発生時の詳細値は未記録。',condition=condition,
                present=(f'現在の更新経過 {state["axes"][axis].get("sensor_age_ms","—")} ms。エラーは保持中。' if error==1 and axis in (0,1) and fresh else 'FWでエラーを保持中。' if fresh else '通信待ち。直近の異常状態を表示。'))
            self.cause.setText(cause)
        else:
            self.alarm_title.setText('MCUリセット・再接続待ち' if resetting else '通信切断 — 再接続中・駆動指令は破棄' if lost else '接続待ち — 駆動操作は無効' if not fresh else '異常なし — 操作可能')
            self.alarm_sub.setText(self.local_error or ('接続・切替・再接続だけでは駆動を開始しません。角度操作には初期化が必要です。'))
            self.detail_title.setText('異常情報は未取得' if not fresh else '現在、異常はありません')
            values=dict(time='—',axis='—',detected='—',condition='—',present='通信待ち' if not fresh else 'FWエラーなし')
            latest=state['events'][0]['message'] if state['events'] and not fresh else ''
            self.cause.setText(self.local_error or latest[:160] or ('接続経路と基板の電源を確認してください。' if not fresh else '異常時は検出コード・発生軸・復帰方法をここに表示します。'))
        for key,item in self.detail_rows.items():item.setText(values[key])
        self.detail_title.setStyleSheet(f'font-size:15px;font-weight:700;color:{color};')
        self.latch.setText('保持中' if error else '未取得' if not fresh else '正常')
        self.latch.setStyleSheet(f'padding:3px 7px;border-radius:4px;color:{color};background:{"#ffe4e9" if trouble else "#e4f5ef"};font-weight:700;')
        for item in self.axes:item.refresh()

    def closeEvent(self,event):
        self.closing=True;self.timer.stop()
        for axis in self.axes:axis.cancel_edits()
        self.backend.close();event.accept()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--transport',choices=('auto','can','rtt','mock'),default='can')
    parser.add_argument('--channel');parser.add_argument('--serial',default='');parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=19021)
    from .board_connections import add_board_arguments
    add_board_arguments(parser, fixed_pair=True)
    # 現行実機の保守offsetはID 0が16、ID 1が0。
    parser.add_argument('--offset',type=int,choices=(0,16),default=16)
    parser.add_argument('--log-dir',type=Path)
    parser.add_argument('--snapshot',type=Path)
    args=parser.parse_args(argv)
    if args.snapshot:os.environ['QT_QPA_PLATFORM']='offscreen'
    app=QApplication.instance() or QApplication(sys.argv[:1]);load_offscreen_fonts();app.setFont(QFont('Yu Gothic UI',9))
    from .multi_board import create_window
    try:window=create_window(args)
    except ValueError as error:parser.error(str(error))
    if not args.snapshot:
        area=app.primaryScreen().availableGeometry();window.resize(min(1500,area.width()-30),min(860,area.height()-60))
    window.show()
    if args.snapshot:
        app.processEvents();args.snapshot.parent.mkdir(parents=True,exist_ok=True)
        assert window.grab().save(str(args.snapshot));window.close();return 0
    return app.exec()


if __name__=='__main__':raise SystemExit(main())
