"""CAN/RTTで共通のFWデバッグRPC。セッション排他、重複再送、独立した緊急停止を扱う。"""
import json
import secrets
import socket
import struct
import threading
import time
import uuid
from .recorder import NullRecorder, _rpc
from .model import CommandError

INFO, OPEN, STOP_ALL, STOP_AXIS, CLOSE, PING = range(6)
POLICY = 6
LIVE_DUTY, LIVE_ANGLE, LIVE_CONFIG = 25, 26, 27
INIT_BOTH, ANGLE_BOTH = 28, 29
INIT_CONFIG, RESET, ANGLE_CONFIG = 30, 31, 32

def pack_init_config(config):
    return round(config['current']*1000)|(round(config['search_duty']*10)<<11)|(round(config['neutral_duty']*10)<<19)
AXIS, BOARD, CONFIG, DUTY, INIT, ANGLE, RESUME = 10, 11, 20, 21, 22, 23, 24


class RemoteError(CommandError):
    def __init__(self, code):
        self.code = code
        names = {1:'未対応のコマンド',2:'開始不可（異常/動作状態）',3:'別のデバッグ接続が使用中',4:'値/時間の上限',5:'センサー異常',6:'角度範囲/初期化を確認'}
        super().__init__(f'FW拒否 {code}: {names.get(code,"不明")}')


class RpcWire:
    def __init__(self):
        self.recorder=NullRecorder()
        self.token = secrets.randbelow(127)+1
        self.nonce = secrets.randbits(32)
        self.opened = False
        self.last_ping = 0
        self._log_stats={'calls':0,'failures':0,'elapsed_us':0};self._stats_at=time.monotonic()

    def call(self, op, axis=0, value=0):
        if self.opened and op not in (OPEN, PING, STOP_ALL, CLOSE, RESET) and time.monotonic()-self.last_ping>.03:
            self._logged_exchange(PING,0,0)
            self.last_ping=time.monotonic()
        result=self._logged_exchange(op,axis,value & 0xffffffff)
        if op in (OPEN,PING):
            self.opened=True;self.last_ping=time.monotonic()
        if op in (STOP_ALL,CLOSE,RESET):
            self.opened=False
        return result

    def _logged_exchange(self,op,axis,value):
        token=_rpc.set(str(uuid.uuid4()));started=time.monotonic()
        normal=op in (PING,AXIS,BOARD)
        try:
            if not normal:self.recorder.event('rpc.sent',source='rpc',opcode=op,axis=axis,value=value)
            result=self._exchange(op,axis,value)
            if op==OPEN:self.recorder.control_session_id=str(uuid.uuid4())
            if op==INFO:self.recorder.metadata(fw_info=result)
            if not normal:self.recorder.event('rpc.ack',source='rpc',opcode=op,axis=axis,value=result,elapsed_us=round((time.monotonic()-started)*1e6))
            return result
        except Exception as error:
            self._log_stats['failures']+=1
            self.recorder.event('rpc.failed',source='rpc',opcode=op,axis=axis,error=str(error),code=getattr(error,'code',None))
            self.recorder.trigger('fw_rejection' if isinstance(error,RemoteError) else 'rpc_failure',code=getattr(error,'code',None),axis=axis,error=str(error));raise
        finally:
            self._log_stats['calls']+=1;self._log_stats['elapsed_us']+=round((time.monotonic()-started)*1e6)
            if time.monotonic()-self._stats_at>=1:
                self.recorder.event('rpc.statistics',source='rpc',interval_seconds=time.monotonic()-self._stats_at,**self._log_stats)
                self._log_stats={'calls':0,'failures':0,'elapsed_us':0};self._stats_at=time.monotonic()
            _rpc.reset(token)

    def session(self):
        if self.call(INFO)!=0x01000007:
            raise CommandError('GUI共通RPC対応FWへ更新してください')
        try:self.call(OPEN,value=self.nonce)
        except RemoteError as error:
            if error.code!=2 or not self.call(BOARD,value=1):raise
            self.opened=False # Read-only diagnostic connection while the fault is latched.

    def snapshot(self, service=None):
        values=[self.call(BOARD,value=1),self.call(BOARD,value=5)]
        for index in (0,1):
            for field in range(13):
                if service:service()
                values.append(self.call(AXIS,index,field))
        return values

    def flash_pending(self):
        return False


class RttWire(RpcWire):
    def __init__(self,host='127.0.0.1',port=19021,serial='',managed=True):
        super().__init__()
        self.host,self.port,self.serial,self.managed=host,port,serial,managed
        self.socket=None;self.probe=None;self.buffer=b'';self.sequence=secrets.randbits(30)

    def connect(self):
        if self.managed and self.host in ('127.0.0.1','localhost','::1'):
            from .probe import DebugProbe
            self.probe=DebugProbe(serial=self.serial,port=self.port)
            if not self.probe.start():raise CommandError('ST-LinkはFW書込または別のツールが使用中です')
        end=time.monotonic()+8
        while True:
            try:self.socket=socket.create_connection((self.host,self.port),timeout=.2);break
            except OSError:
                if time.monotonic()>end:raise
                time.sleep(.1)
        self.socket.settimeout(.3)
        self.socket.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        self.session()

    def _exchange(self,op,axis,value):
        return self._request(40,axis,(self.token<<8)|op,f'{value:08x}')['value']

    def snapshot(self, service=None):
        if service:service()
        if self.opened and time.monotonic()-self.last_ping>.03:self.call(PING)
        values=self._request(41,0,self.token)['values']
        if len(values)!=28 or any(type(v) is not int or not 0<=v<=0xffffffff for v in values):
            raise CommandError('RTT状態一括応答が不正です')
        return values

    def _request(self,outer,axis,argument,payload=''):
        self.sequence=(self.sequence+1)&0xffffffff
        packet=f'D4 {self.sequence} {outer} {axis} {argument} {payload}\n'.encode()
        self.recorder.wire('rtt','tx',packet,sequence=self.sequence)
        self.socket.sendall(packet)
        end=time.monotonic()+.3
        while time.monotonic()<end:
            while b'\n' in self.buffer:
                line,self.buffer=self.buffer.split(b'\n',1)
                self.recorder.wire('rtt','parsed_line',line)
                try:row=json.loads(line)
                except ValueError:continue
                if row.get('seq')!=self.sequence:continue
                if row.get('v')!=3:raise CommandError('FWプロトコルが不一致です')
                code=row.get('debug_code')
                if code is None:raise CommandError('GUI共通RPC対応FWへ更新してください')
                if code:raise RemoteError(code)
                return row
            data=self.socket.recv(4096)
            if not data:raise ConnectionError('RTT接続が切断されました')
            self.recorder.wire('rtt','rx',data)
            self.buffer+=data
            if len(self.buffer)>65536:raise CommandError('RTT応答が不正です')
        raise TimeoutError('RTT RPCタイムアウト')

    def emergency_stop(self):
        try:
            with socket.create_connection((self.host,self.port+1),timeout=.1) as stop:
                stop.sendall(b'!');self.recorder.wire('rtt','emergency_tx',b'!')
                self.recorder.event('stop.transport_sent',source='rpc',acknowledged=False)
        except OSError as error:self.recorder.event('stop.transport_failed',source='rpc',error=str(error))

    def flash_pending(self):
        if self.probe:
            from firmware_tools.probe_access import flash_pending
            return flash_pending()
        return False

    def close(self):
        self.opened=False
        if self.socket:self.socket.close();self.socket=None
        if self.probe:self.probe.close();self.probe=None


class CanWire(RpcWire):
    def __init__(self,channel,offset=0,bus_factory=None):
        super().__init__()
        self.channel,self.offset,self.bus_factory=channel,offset,bus_factory
        self.bus=None;self.sequence=0;self.send_lock=threading.Lock()

    def connect(self):
        from .canrush import CanRushBus
        from .shared_can import SharedCanBus
        factory=self.bus_factory or CanRushBus
        self.bus=SharedCanBus(self.channel,self.offset,factory)
        self.session()

    def _exchange(self,op,axis,value):
        import can
        self.sequence=(self.sequence+1)&255
        tag=(self.token<<1)|axis
        frame=struct.pack('<BBBBI',0xd4,op,tag,self.sequence,value)
        request=can.Message(arbitration_id=0x5d0+self.offset,is_extended_id=False,data=frame)
        for attempt in range(getattr(self,'reply_attempts',2)):
            with self.send_lock:self.bus.send(request,timeout=.02)
            self.recorder.wire('can','tx',frame,can_id=request.arbitration_id,sequence=self.sequence,attempt=attempt+1)
            end=time.monotonic()+getattr(self,'reply_timeout',.04)
            while time.monotonic()<end:
                row=self.bus.recv(max(0,end-time.monotonic()))
                if row is None:break
                self.recorder.wire('can','rx',bytes(row.data),can_id=row.arbitration_id,extended=row.is_extended_id,remote=row.is_remote_frame,error_frame=row.is_error_frame)
                if row.arbitration_id!=0x5d1+self.offset or row.is_extended_id or len(row.data)!=8:continue
                magic,code,reply_tag,sequence,answer=struct.unpack('<BBBBI',row.data)
                if magic!=0xd4 or reply_tag!=tag or sequence!=self.sequence:continue
                if code==(op|0x40):raise RemoteError(answer)
                if code==(op|0x80):return answer
        raise TimeoutError('CAN RPC応答なし（ID 0x5D0/0x5D1・FW・バス設定を確認）')

    def emergency_stop(self):
        if not self.bus:return
        import can
        message=can.Message(arbitration_id=0x5d0+self.offset,is_extended_id=False,data=struct.pack('<BBBBI',0xd4,STOP_ALL,self.token<<1,255,0))
        try:
            with self.send_lock:self.bus.send(message,timeout=.02)
            self.recorder.wire('can','emergency_tx',bytes(message.data),can_id=message.arbitration_id)
            self.recorder.event('stop.transport_sent',source='rpc',acknowledged=False)
        except Exception as error:self.recorder.event('stop.transport_failed',source='rpc',error=str(error))

    def close(self):
        self.opened=False
        if self.bus:self.bus.shutdown();self.bus=None
