"""CANデバッグGUIの現在角度ダイヤルと直近10秒の角度履歴を表示する。"""
from collections import deque
import math
import tkinter as tk
from tkinter import ttk


class AnglePlots(ttk.Frame):
    def __init__(self, master):
        super().__init__(master, padding=8)
        self.history = deque(maxlen=250)
        self.magnetic_previous = None
        self.magnetic_unwrapped = 0.0
        self.magnetic_at = None
        self.magnetic_offset = None
        self.reference_seen = False
        ttk.Label(self, text='現在角度（初期化基準・360°表示）').pack()
        self.dial = tk.Canvas(self, width=440, height=325, bg='white', highlightthickness=0)
        self.dial.pack(fill='x')
        ttk.Label(self, text='直近10秒：青＝モーター角／橙＝目標角／緑＝磁気角').pack(pady=(16,4))
        self.chart = tk.Canvas(self, width=490, height=340, bg='white', highlightthickness=0)
        self.chart.pack(fill='both', expand=True)
        ttk.Label(self, text='円形表示：上が0°、正方向は反時計回り。\n時系列は多回転角度[deg]を保持。表示更新20 Hz。\n基準無効時も参考値を表示。受信途絶時は非表示。', wraplength=490).pack(pady=8)
        self.update_view(0, {}, False)

    def clear(self):
        self.magnetic_at = None
        self.magnetic_offset = None
        self.reference_seen = False
        self.history.clear()
        self.update_view(0, {}, False)
        self.history.clear()

    def update_view(self, now, view, connected=True):
        item = view.get('values', {}).get(2)
        status = view.get('values', {}).get(11)
        valid = (connected and item and status and now-item[1]<.1 and now-status[1]<.3
                 and math.isfinite(item[0][1]))
        actual = math.degrees(item[0][1]) if valid else None
        magnetic = (math.degrees(item[0][0]) if connected and item and now-item[1]<.1
                    and math.isfinite(item[0][0]) else None)
        target = view.get('target_angle')
        target = (math.degrees(target) if connected and view.get('mode') in ('angle','sine','step')
                  and target is not None and math.isfinite(target) else None)
        referenced = bool(valid and status[0][3]&128)
        if connected and status and now-status[1]<.3:
            current_reference = bool(status[0][3]&128)
            if current_reference and not self.reference_seen:
                self.magnetic_offset = None
            self.reference_seen = current_reference
        if magnetic is None:
            self.magnetic_previous = None
            magnetic_continuous = None
        else:
            if self.magnetic_previous is None or now-self.magnetic_at > .1:
                self.magnetic_unwrapped = magnetic
                self.magnetic_offset = None
            else:
                self.magnetic_unwrapped += (magnetic-self.magnetic_previous+180)%360-180
            self.magnetic_previous = magnetic
            self.magnetic_at = now
            if referenced and self.magnetic_offset is None:
                self.magnetic_offset = actual-self.magnetic_unwrapped
            magnetic_continuous = self.magnetic_unwrapped + (self.magnetic_offset or 0.0)
        self.history.append((now, actual, target, magnetic_continuous))
        while self.history and self.history[0][0] < now-10:
            self.history.popleft()
        self.draw_dial(actual, referenced, magnetic)
        self.draw_chart(now)

    def draw_dial(self, actual, referenced=True, magnetic=None):
        c=self.dial; c.delete('all')
        cx=max(c.winfo_width(),440)/2; cy=124; r=90
        c.create_oval(cx-r,cy-r,cx+r,cy+r,outline='#617184',width=2)
        for angle in range(0,360,30):
            a=math.radians(angle)
            x,y=-math.sin(a),-math.cos(a)
            c.create_line(cx+x*(r-7),cy+y*(r-7),cx+x*r,cy+y*r,fill='#617184')
            if angle%90==0:c.create_text(cx+x*(r+19),cy+y*(r+19),text=f'{angle}°')
        if actual is not None:
            a=math.radians(actual%360)
            c.create_line(cx,cy,cx-r*.87*math.sin(a),cy-r*.87*math.cos(a),fill='#1763a6',width=4,arrow=tk.LAST)
            text=f'モーター {actual%360:.1f}°  ／  多回転角 {actual:+.1f}°'
            if not referenced: text+='\n基準無効・診断用参考値'
        else:text='モーター角：無効／未受信'
        c.create_text(cx,250,text=text,fill='#1763a6',font=('',12))
        if magnetic is not None:
            a=math.radians(magnetic%360)
            c.create_line(cx,cy,cx-r*.7*math.sin(a),cy-r*.7*math.cos(a),
                          fill='#16854b',width=3,dash=(5,3),arrow=tk.LAST,tags='magnetic_needle')
            magnetic_text=f'磁気エンコーダー {magnetic%360:.1f}°'
        else: magnetic_text='磁気エンコーダー：無効／未受信'
        c.create_text(cx,298,text=magnetic_text,fill='#16854b',font=('',12))

    def draw_chart(self, now):
        c=self.chart;c.delete('all')
        w=max(c.winfo_width(),490);h=max(c.winfo_height(),340)
        left,right,top,bottom=58,w-16,25,h-45
        values=[v for row in self.history for v in row[1:] if v is not None]
        limit=max(360,math.ceil(max((abs(v) for v in values),default=0)/180)*180)
        for k in (-1,-.5,0,.5,1):
            y=top+(1-k)*(bottom-top)/2
            c.create_line(left,y,right,y,fill='#e2e6ea')
            c.create_text(left-6,y,text=f'{k*limit:g}',anchor='e')
        for seconds in range(-10,1,2):
            x=left+(seconds+10)/10*(right-left)
            c.create_line(x,top,x,bottom,fill='#e2e6ea')
            c.create_text(x,bottom+15,text=str(seconds))
        c.create_text(left,10,text='角度 [deg]',anchor='w')
        c.create_text((left+right)/2,h-9,text='現在からの時間 [s]')
        for index,color in ((1,'#1763a6'),(2,'#df7020'),(3,'#16854b')):
            points=[]
            def flush():
                if len(points)>=4:c.create_line(*points,fill=color,width=2)
            for row in self.history:
                if row[index] is None:
                    flush();points=[];continue
                points.extend((left+(row[0]-now+10)/10*(right-left),top+(limit-row[index])/(2*limit)*(bottom-top)))
            flush()
