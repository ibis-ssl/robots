"""ST-Link/OpenOCD RTTによる個体設定GUI。通信はワーカースレッドで実行する。"""
import json
import math
from pathlib import Path
import queue
import re
import struct
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import _project_paths
from firmware_tools.openocd_process import ManagedOpenOCD
from maintenance_protocol import Client, SAMPLE, SETTINGS, unpack_settings, pack_settings


class App:
    def __init__(self, window):
        self.window=window;window.title("ステアリング基板 RTT個体設定")
        self.jobs=queue.Queue();self.events=queue.Queue();self.client=None
        self.capture=False;self.samples=[];self.settings=None;self.uid=None;self.openocd=None
        self.stop=threading.Event();self.logfile=None;self.cleanup_error=None;self.cancel_connect=threading.Event()
        self.host=tk.StringVar(value="127.0.0.1");self.port=tk.StringVar(value="19021")
        self.executable=tk.StringVar(value="openocd");self.serial=tk.StringVar()
        self.offset=tk.StringVar(value="0");self.trim=tk.StringVar(value="0")
        self.ratio=tk.StringVar(value="387286");self.direction=tk.StringVar(value="1")
        self.status=tk.StringVar(value="未接続");self.sample_text=tk.StringVar(value="個体設定: モーターは常に無通電")
        top=ttk.Frame(window,padding=10);top.pack(fill="both",expand=True)
        for row,(label,var) in enumerate((("OpenOCD実行ファイル",self.executable),("ST-Link serial（省略可）",self.serial),("RTT host",self.host),("RTT port",self.port))):
            ttk.Label(top,text=label).grid(row=row,column=0,sticky="w")
            ttk.Entry(top,textvariable=var,width=45).grid(row=row,column=1,sticky="ew")
        row=4
        for label,callback in (("接続（OpenOCD起動・保守へ移行）",self.connect),("切断（保守終了・OpenOCD終了）",self.disconnect)):
            ttk.Button(top,text=label,command=callback).grid(row=row,column=0,columnspan=2,sticky="ew");row+=1
        for label,var in (("CAN offset（0 または 16、保存後再起動）",self.offset),("ゼロ微調整 [rad]",self.trim),("モーター count / ステアリング1回転",self.ratio),("磁気方向（+1 または -1）",self.direction)):
            ttk.Label(top,text=label).grid(row=row,column=0,sticky="w")
            ttk.Entry(top,textvariable=var).grid(row=row,column=1,sticky="ew");row+=1
        buttons=(("設定読込",lambda:self.jobs.put(("read",None))),
                 ("編集値をRAM反映",self.apply),
                 ("Flash保存・読み戻し",lambda:self.jobs.put(("save",None))),
                 ("JSONバックアップ",self.backup),("JSON復元（RAM反映）",self.restore))
        for label,callback in buttons:
            ttk.Button(top,text=label,command=callback).grid(row=row,column=0,columnspan=2,sticky="ew");row+=1
        ttk.Label(top,text="エンコーダー校正は独立GUIで実施: uv run python Tool/diagnostics/encoder_calibration_gui.py").grid(row=row,column=0,columnspan=2);row+=1
        ttk.Label(top,textvariable=self.sample_text).grid(row=row,column=0,columnspan=2);row+=1
        ttk.Label(top,textvariable=self.status,wraplength=650).grid(row=row,column=0,columnspan=2)
        self.worker_thread=threading.Thread(target=self.worker,daemon=False)
        self.worker_thread.start()
        self.poll_id=window.after(50,self.poll);window.protocol("WM_DELETE_WINDOW",self.close)

    def connect(self):
        try:
            port=int(self.port.get());host=self.host.get().strip();serial=self.serial.get().strip()
            if not 1<=port<65535:raise ValueError('port範囲')
            if host not in ('127.0.0.1','localhost','::1'):raise ValueError('接続先はローカルホストを指定してください')
            if serial and not re.fullmatch(r'[A-Za-z0-9_-]+',serial):raise ValueError('serialの形式が不正です')
            if self.client:self.status.set('接続済みです');return
            self.cancel_connect=threading.Event()
            self.jobs.put(('connect',(host,port,self.executable.get().strip(),serial,self.cancel_connect)))
        except ValueError as error:messagebox.showerror('接続',str(error))

    def disconnect(self):
        self.cancel_connect.set()
        while True:
            try:self.jobs.get_nowait()
            except queue.Empty:break
        self.jobs.put(('disconnect',None))

    def open_connection(self,config):
        host,port,executable,serial,cancelled=config
        self.release_connection()
        if self.stop.is_set() or cancelled.is_set():raise InterruptedError('接続を中断しました')
        log_dir=Path(__file__).resolve().parents[1]/'log';log_dir.mkdir(parents=True,exist_ok=True)
        log_path=log_dir/'maintenance_openocd.log'
        self.logfile=log_path.open('w',encoding='utf-8')
        args=[executable,'-f','interface/stlink.cfg']
        if serial:args+=['-c',f'adapter serial {serial}']
        args+=['-c','transport select hla_swd','-f','target/stm32g4x.cfg','-c',
               f'init; rtt setup 0x20000000 0x20000 "SEGGER RTT"; rtt polling_interval 1; rtt start; rtt server start {port} 0; rtt server start {port+1} 1']
        self.openocd=ManagedOpenOCD(args,self.logfile,serial=serial,ports=(port,port+1))
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            if self.stop.is_set() or cancelled.is_set():raise InterruptedError('接続を中断しました')
            if self.openocd.poll() is not None:raise RuntimeError(f'OpenOCDが終了しました。ログ: {log_path}')
            try:self.client=Client(host,port);return
            except OSError:
                if cancelled.wait(.05):raise InterruptedError('接続を中断しました')
        raise TimeoutError(f'OpenOCD接続タイムアウト。ログ: {log_path}')

    def release_connection(self):
        if self.client:
            try:self.client.close()
            except OSError:pass
            self.client=None
        if self.openocd:
            if self.openocd.poll() is None:time.sleep(.65)
            self.openocd.close()
            self.openocd=None
        if self.logfile:self.logfile.close();self.logfile=None
        self.cleanup_error=None

    def cleanup(self):
        try:self.release_connection()
        except Exception as error:
            self.cleanup_error=str(error)
            self.events.put(('status','OpenOCD終了失敗: '+str(error)))

    def apply(self):
        try:
            if not self.settings:raise ValueError("先に設定読込")
            s=dict(self.settings,can_offset=int(self.offset.get(),0),zero_trim_rad=float(self.trim.get()),
                   counts_per_turn=float(self.ratio.get()),magnetic_direction=int(self.direction.get()))
            self.jobs.put(("write",pack_settings(s)))
        except Exception as e:messagebox.showerror("入力",str(e))

    def backup(self):
        if not self.settings:return
        path=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("JSON","*.json")])
        if path:Path(path).write_text(json.dumps(dict(version=1,uid=self.uid,settings=self.settings),ensure_ascii=False,indent=2),encoding="utf-8")

    def restore(self):
        path=filedialog.askopenfilename(filetypes=[("JSON","*.json")])
        if not path:return
        try:
            record=json.loads(Path(path).read_text(encoding="utf-8"))
            if record["version"]!=1 or record["uid"]!=self.uid:raise ValueError("形式版またはボードUIDが不一致")
            self.jobs.put(("write",pack_settings(record["settings"])))
        except Exception as e:messagebox.showerror("復元",str(e))

    def worker(self):
        try:self.run_worker()
        finally:self.cleanup()

    def run_worker(self):
        last_poll=0;candidate=None
        while not self.stop.is_set():
            try:
                try:action,arg=self.jobs.get(timeout=0.003)
                except queue.Empty:action,arg=None,None
                if action=="connect":
                    candidate=None;self.samples=[];self.capture=False
                    self.events.put(("identity",None));self.events.put(("clear",None))
                    if self.client:continue
                    self.open_connection(arg);identity=self.client.request(1)
                    if len(identity)!=18 or struct.unpack_from("<H",identity,14)[0]!=SETTINGS.size:
                        self.client.close();self.client=None
                        raise ValueError("ボード識別情報または設定形式が不一致")
                    uid=identity[:12].hex();active=struct.unpack_from("<H",identity,12)[0]
                    self.client.request(2);self.events.put(("identity",uid))
                    self.events.put(("status",f"UID {uid} / 実効offset {active} / 保守中"));action="read"
                if action=="disconnect":
                    candidate=None;self.samples=[];self.capture=False
                    self.events.put(("identity",None));self.events.put(("clear",None))
                    if self.client:
                        try:self.client.request(3)
                        finally:self.client.close();self.client=None
                    self.release_connection()
                    self.capture=False;self.events.put(("status","切断済み。OpenOCDを終了しました"));continue
                if action and not self.client:raise ValueError("先に接続してください")
                if action=="read":self.events.put(("settings",unpack_settings(self.client.read_settings())))
                elif action=="write":
                    self.client.write_settings(arg);self.events.put(("settings",unpack_settings(arg)))
                    self.events.put(("status","RAM反映・照合済み。Flash保存は別操作、CAN offsetは再起動時反映"))
                elif action=="save":
                    before=self.client.read_settings();self.client.request(8)
                    if before!=self.client.read_settings():raise RuntimeError("保存後読み戻し不一致")
                    self.events.put(("status","Flash保存・読み戻し完了。offset変更は再起動後に実効値確認"))
                now=time.monotonic()
                if self.client and now-last_poll>=(0.005 if self.capture else 0.1):
                    sample=SAMPLE.unpack(self.client.request(9));last_poll=now
                    if self.capture:self.samples.append(sample)
                    self.events.put(("sample",f"raw={sample[2]} count={sample[1]} / {len(self.samples)}点"))
            except Exception as e:
                self.capture=False;self.events.put(("status",str(e)))
                if action=="connect" or isinstance(e,(OSError,TimeoutError,ConnectionError)):
                    self.release_connection()
        if self.client:
            try:self.client.request(3)
            except Exception:pass
            self.client.close()

    def poll(self):
        try:
            while True:
                kind,value=self.events.get_nowait()
                if kind=="identity":self.uid=value
                elif kind=="clear":self.settings=None
                elif kind=="settings":
                    self.settings=value
                    for var,key in ((self.offset,"can_offset"),(self.trim,"zero_trim_rad"),(self.ratio,"counts_per_turn"),(self.direction,"magnetic_direction")):
                        var.set(str(value[key]))
                elif kind=="sample":self.sample_text.set(value)
                else:self.status.set(value)
        except queue.Empty:pass
        self.poll_id=self.window.after(50,self.poll)

    def close(self):
        self.stop.set();self.cancel_connect.set()
        self.window.after_cancel(self.poll_id)
        self.window.withdraw()
        if not self.worker_thread.is_alive() and self.openocd:
            self.worker_thread=threading.Thread(target=self.cleanup,daemon=False)
            self.worker_thread.start()
        self.finish_close()

    def finish_close(self):
        if self.worker_thread.is_alive():self.window.after(50,self.finish_close)
        elif self.cleanup_error:
            self.window.deiconify()
            self.status.set('OpenOCD終了失敗: '+self.cleanup_error+'。閉じる操作で再試行します。')
        else:self.window.destroy()


if __name__=="__main__":
    root=tk.Tk();App(root);root.mainloop()
