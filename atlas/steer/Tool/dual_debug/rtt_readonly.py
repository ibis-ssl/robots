"""RTTの識別・状態・設定/LUT読出しのみを提供し、駆動や停止・リセットを送らない。"""
from copy import deepcopy
import hashlib
import json
import socket
import struct
import threading
import time
from .model import MockBackend, CommandError
from .recorder import make_recorder
from .rpc import RttWire


class ReadWire(RttWire):
    def session(self):self.info=self.read(0)

    def read(self, operation, argument=0):
        if operation not in (0,1,9):raise CommandError('RTTは情報・状態・設定読出しのみです')
        if self.flash_pending():raise CommandError('FW書込み待ちのためRTTを解放します')
        self.sequence=(self.sequence+1)&0xffffffff
        packet=f'D4 {self.sequence} {operation} 0 {argument}\n'.encode()
        self.recorder.wire('rtt','tx',packet);self.socket.sendall(packet)
        end=time.monotonic()+1
        while time.monotonic()<end:
            while b'\n' in self.buffer:
                line,self.buffer=self.buffer.split(b'\n',1)
                try:row=json.loads(line)
                except (ValueError,UnicodeDecodeError):continue
                if row.get('seq')!=self.sequence:continue
                if not row.get('ok'):raise CommandError(row.get('error_text','RTT読出し拒否'))
                return row
            try:data=self.socket.recv(4096)
            except socket.timeout:continue
            if not data:raise ConnectionError('RTT接続が切断されました')
            self.recorder.wire('rtt','rx',data);self.buffer+=data
            if len(self.buffer)>65536:raise CommandError('RTT応答が長すぎます')
        raise TimeoutError('RTT読出しタイムアウト')

    def emergency_stop(self):pass


class ReadOnlyBackend:
    transport='rtt'

    def __init__(self,transport='rtt',*,host='127.0.0.1',port=19021,serial='',recorder=None,log_dir=None,**kwargs):
        self.host,self.port,self.serial=host,port,serial;self._wire=None;self._lock=threading.RLock()
        self._closed=threading.Event();self._monitor_thread=None
        self.recorder,self._owns=make_recorder(recorder,log_dir,{'transport':'rtt','read_only':True})
        self._state=MockBackend().snapshot()
        self._state.update(connected=False,connecting=False,read_only=True,drive_ready=False,protocol='rtt_read_only',route='RTT',transport='rtt',auto=False,battery=None)
        for axis in self._state['axes']:axis.update(ab_count=None,spi_degrees=None,duty=None,initialised=False,actual=0,measured_current=None,sensor_age_ms=None)

    def snapshot(self):
        with self._lock:state=deepcopy(self._state)
        state['logging']=self.recorder.status();return state

    def execute(self,operation,args=None):
        args=args or {}
        with self._lock:
            if operation=='route':
                if args.get('route','RTT')!='RTT':raise CommandError('経路変更はCANを指定してGUIを起動し直してください')
                return self.snapshot()
            if operation=='connect':
                if self._wire is None:
                    self._wire=ReadWire(self.host,self.port,self.serial);self._wire.recorder=self.recorder
                    try:self._wire.connect()
                    except BaseException:self._wire.close();self._wire=None;raise
                    self._state.update(connected=True,connecting=False,board_id=self._wire.info.get('board_id'),uid=self._wire.info.get('uid'))
                    self.recorder.metadata(fw_info=self._wire.info)
                    if self._monitor_thread is None:
                        self._monitor_thread=threading.Thread(target=self._monitor,daemon=True,name='RTT read-only status')
                        self._monitor_thread.start()
                return self.execute('status')
            if operation=='disconnect':
                if self._wire:self._wire.close();self._wire=None
                self._state['connected']=False;return self.snapshot()
            if operation=='info':return self._wire.info if self._wire else dict(transport='rtt',read_only=True)
            if operation=='status':
                if self._wire:
                    row=self._wire.read(1);self._state.update(error=row.get('error',0),fault_axis=row.get('fault_axis',255),board_mode=row.get('mode'),sampled_at=time.monotonic())
                return self.snapshot()
            if operation in ('read_settings','lut'):
                if self._wire is None:raise CommandError('先に接続してください')
                size=self._wire.info.get('settings_size')
                if size not in (1152,1160,1176,1192):raise CommandError('設定サイズが不正です')
                data=bytearray()
                for offset in range(0,size,32):
                    row=self._wire.read(9,offset);chunk=bytes.fromhex(row['hex'])
                    if row.get('offset')!=offset or len(chunk)!=min(32,size-offset):raise CommandError('設定チャンクが不正です')
                    data.extend(chunk)
                if operation=='read_settings':result=dict(size=size,hex=data.hex(),sha256=hashlib.sha256(data).hexdigest())
                else:
                    axis=args.get('axis')
                    if type(axis) is not int or axis not in (0,1):raise CommandError('axisは0/1です')
                    result=dict(axis=axis,lut=list(struct.unpack_from('<256h',data,16+axis*568+56)))
                self.recorder.event('debug.read',operation=operation,result=result)
                if self.recorder.path:
                    path=self.recorder.path/f'{operation}_{args.get("axis",0)}.json'
                    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
                    result['path']=str(path)
                return result
            if operation=='stop':return self.snapshot() # 読出し専用接続でCAN駆動へ介入しない。
            raise CommandError('RTTは読出し専用です。駆動・初期化・リセットはCANを使ってください')

    def _monitor(self):
        while not self._closed.wait(.3):
            try:
                with self._lock:
                    if self._wire and self._wire.flash_pending():
                        self.execute('disconnect')
                        continue
                self.execute('status')
            except Exception as error:
                self.recorder.event('backend.message',message='RTT状態読出し: '+str(error))
                self.execute('disconnect')

    def close(self):
        self._closed.set()
        self.execute('disconnect')
        if self._monitor_thread:self._monitor_thread.join(2)
        if self._owns:self.recorder.close()
