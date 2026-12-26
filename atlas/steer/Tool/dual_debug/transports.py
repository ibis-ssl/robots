"""USB検出、受信専用診断とバックエンド選択。実機操作は共通LiveBackendへ委譲する。"""
import itertools
import json
import math
import socket
import struct
import time
from .model import CommandError, MockBackend

_SEQUENCE = itertools.count(time.time_ns() & 0xffffffff)


def adapters(ports):
    return [dict(channel=p.device, interface='slcan', description=p.description or '', serial=p.serial_number or '')
            for p in ports if p.vid == 0x0483 and p.pid == 0x5740 and (p.serial_number or '').startswith('AA')]


def detect():
    from serial.tools.list_ports import comports
    found = adapters(comports())
    return {'adapters': found, 'selected': 'can' if found else 'rtt'}


def decode_snapshot(row):
    def floating(value):
        result = struct.unpack('<f', struct.pack('<I', value & 0xffffffff))[0]
        return result if math.isfinite(result) else None
    row = json.loads(json.dumps(row))
    if 'battery' in row:
        row['battery'] = floating(row['battery'])
    for axis in row.get('axis', []):
        for field in ('magnetic', 'angle', 'duty', 'rpm'):
            if field in axis:
                axis[field] = floating(axis[field])
    return row


class RttBackend:
    """既存RTTサーバーの読出しのみ。OpenOCDは起動/終了しない。"""
    transport = 'rtt'

    def __init__(self, host='127.0.0.1', port=19021, timeout=1.5):
        self.host, self.port, self.timeout = host, port, timeout

    def execute(self, operation, args=None):
        if operation not in ('info', 'status'):
            raise CommandError('実RTTはinfo/statusのみ対応。駆動・初期化・角度指令は未実装です')
        op, sequence = (0 if operation == 'info' else 1), next(_SEQUENCE) & 0xffffffff
        deadline = time.monotonic() + self.timeout
        with socket.create_connection((self.host, self.port), timeout=self.timeout) as connection:
            connection.sendall(f'D4 {sequence} {op} 0 0 \n'.encode('ascii'))
            buffer = b''
            while time.monotonic() < deadline:
                connection.settimeout(max(.001, deadline - time.monotonic()))
                data = connection.recv(4096)
                if not data:
                    raise CommandError('RTT応答前に切断されました')
                buffer += data
                if len(buffer) > 65536:
                    raise CommandError('RTT応答が長すぎます')
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    try:
                        row = json.loads(line)
                    except (ValueError, UnicodeDecodeError):
                        continue
                    if not isinstance(row, dict) or row.get('seq') != sequence:
                        continue
                    if row.get('v') != 3 or not row.get('ok'):
                        raise CommandError(row.get('error_text', 'V4/V3応答が必要です'))
                    return decode_snapshot(row) if op == 1 else row
        raise CommandError('RTT応答タイムアウト')

    def close(self):
        pass


def decode_can(offset, identifier, data):
    from .atlas_protocol import decode_feedback,decode_calibration
    if identifier in (0x230,0x232) and len(data)==8:
        return dict(board_id=(identifier-0x230)//2,kind='feedback',axes=decode_feedback(data))
    if identifier in (0x510,0x512) and len(data)==8:
        try:return dict(board_id=(identifier-0x510)//2,kind='calibration',axes=decode_calibration(data))
        except CommandError:return None
    if identifier in (0x290,0x292) and len(data) in (4,6):
        mv=struct.unpack_from('<H',data,4)[0] if len(data)==6 else 65535
        return dict(board_id=(identifier-0x290)//2,kind='temperature',battery=None if mv==65535 else mv/1000,values=[None if v==-32768 else v*.1 for v in struct.unpack_from('<hh',data)])
    if identifier in (0x350,0x352) and len(data)==2:
        return dict(board_id=(identifier-0x350)//2,kind='control',requests=list(data))
    if identifier in (0x120,0x122,0x130,0x132) and len(data)==8:
        angle=identifier<0x130;raw=struct.unpack('<hBBhBB',data)
        return dict(board_id=(identifier&15)//2,kind='angle' if angle else 'duty',axes=[dict(
            value=math.degrees(raw[3*i]*.001) if angle else raw[3*i]*.01,current=raw[3*i+1]*.01,duty_limit=raw[3*i+2]*.5) for i in (0,1)])
    if identifier==0 and len(data)==8:
        node,error,value=struct.unpack('<HHf',data)
        return dict(kind='error',node=node,error=error,value=value if math.isfinite(value) else None)
    for axis in (0, 1):
        kind = identifier - (0x400 + offset + axis * 0x20)
        formats = {1: '<fi', 2: '<ff', 4: '<f', 11: '<BBBBHBB', 12: '<BBHI'}
        if axis == 0:
            formats[3] = '<f'
        fmt = formats.get(kind)
        if fmt and len(data) == struct.calcsize(fmt):
            values = [v if not isinstance(v, float) or math.isfinite(v) else None for v in struct.unpack(fmt, data)]
            return {'axis': axis, 'kind': kind, 'values': values}
    return None


class CanBackend:
    """CANRush/SLCAN受信専用。アプリ駆動指令は送らない。"""
    transport = 'can'

    def __init__(self, channel=None, offset=0, detection=None,recorder=None,log_dir=None):
        from .recorder import make_recorder
        self.recorder,self._owns_recorder=make_recorder(recorder,log_dir,{'transport':'can','receive_only':True})
        if offset not in (0, 16):
            raise CommandError('offsetは0または16です')
        self.channel, self.offset, self.detection = channel, offset, detection

    def execute(self, operation, args=None):
        if operation not in ('info', 'status', 'monitor'):
            raise CommandError('受信専用monitorです。駆動操作は通常CANバックエンドを使ってください')
        args = args or {}
        if operation == 'info':
            return {**(self.detection or detect()), 'transport': 'can'}
        seconds = args.get('seconds', .5)
        if not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or not 0 < seconds <= 30:
            raise CommandError('受信時間は0より大きく30秒以下です')
        channel = self.channel
        if not channel:
            found = (self.detection or detect())['adapters']
            channel = found[0]['channel'] if found else None
        if not channel:
            raise CommandError('CANRushが見つかりません。--channel COMxで指定できます')
        from .canrush import CanRushBus
        frames, count = [], 0
        with CanRushBus(channel, tty_baudrate=1000000) as bus:
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                frame = bus.recv(min(.1, max(0, end - time.monotonic())))
                if frame is None:
                    continue
                self.recorder.wire('can','rx',bytes(frame.data),can_id=frame.arbitration_id,extended=frame.is_extended_id)
                count += 1
                if len(frames) < 100 and not (frame.is_extended_id or frame.is_remote_frame or frame.is_error_frame or frame.is_fd):
                    frames.append({'id': frame.arbitration_id, 'data': bytes(frame.data).hex(),
                                   'decoded': decode_can(self.offset, frame.arbitration_id, bytes(frame.data))})
        return {'frame_count': count, 'frames': frames, 'duration': seconds,
                'note': 'CANインターフェースを開いて受信。アプリの駆動指令は送信しません。'}

    def close(self):
        if self._owns_recorder:self.recorder.close()


def create_backend(transport='mock', *, host='127.0.0.1', port=19021, channel=None, offset=0, serial='', automatic_test=False, cooldown_path=None,recorder=None,log_dir=None,board_id=None):
    if transport == 'mock':
        from .recording_mock import RecordingMock
        return RecordingMock(MockBackend(automatic_test=automatic_test),recorder=recorder,log_dir=log_dir)
    from .live import LiveBackend
    automatic = transport == 'auto'
    if automatic:
        detection = detect()
        transport = detection['selected']
        if not channel and detection['adapters']:
            channel = detection['adapters'][0]['channel']
    if transport not in ('rtt', 'can'):
        raise CommandError('transportはmock/auto/rtt/canです')
    return LiveBackend(transport, host=host, port=port, channel=channel, offset=offset, serial=serial, auto=automatic, automatic_test=automatic_test, cooldown_path=cooldown_path,recorder=recorder,log_dir=log_dir,board_id=board_id)
