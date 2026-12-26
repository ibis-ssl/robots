"""Atlas通常CANの固定小数点変換と、制御セッションを持たないCAN保守RPCを定義する。"""
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
import math
import struct
import zlib
from .model import CommandError
from .rpc import CanWire, INFO, BOARD, RemoteError

HARDWARE = 0x34444344
COAST, ANGLE, DUTY, INITIALIZE = range(4)
INIT_CURRENT_LIMIT_A = 1.0
INIT_DUTY_LIMIT_PERCENT = 30
STAGE_STEERING, APPLY_STEERING, READ_STEERING = 37, 38, 39
# ラベル、固定小数点の刻み、設定範囲、既定値。
STEERING_FIELDS = (
    ('Pゲイン', None, .5, 25., 5.),
    ('Iゲイン', None, 0., 0., 0.),
    ('Dゲイン', None, .01, .5, .1),
    ('不感帯 [°]', .1, .1, 5., 1.),
    ('最低Duty [%]', .5, 0., 20., 8.),
)
STEERING_FORMAT = struct.Struct('<fffBBH')
GAIN_FORMAT = struct.Struct('<f')


def format_gain(gain):
    """保存されたfloat32に戻る最短の表示を選ぶ。"""
    encoded = GAIN_FORMAT.pack(gain)
    for digits in range(1, 10):
        label = format(gain, f'.{digits}g')
        try:
            if GAIN_FORMAT.pack(float(label)) == encoded:
                return label
        except OverflowError:
            continue
    return format(gain, '.9g')


def steering_profile(values):
    kp, ki, kd, deadband, minimum = values
    try:
        gains = struct.unpack('<fff', struct.pack('<fff', kp, ki, kd))
    except (OverflowError, struct.error) as error:
        raise CommandError('P/I/Dは有限のfloat32で指定してください') from error
    if not all(math.isfinite(gain) for gain in gains):
        raise CommandError('P/I/Dは有限のfloat32で指定してください')
    for gain, (label, _, low, high, _) in zip(gains, STEERING_FIELDS):
        wire_low, wire_high = struct.unpack('<ff', struct.pack('<ff', low, high))
        if not wire_low <= gain <= wire_high:
            raise CommandError(f'{label}の範囲は{low:g}～{high:g}です')
    _, deadband_step, deadband_low, deadband_high, _ = STEERING_FIELDS[3]
    _, duty_step, duty_low, duty_high, _ = STEERING_FIELDS[4]
    return (*gains, fixed(deadband, deadband_step, deadband_low, deadband_high),
            fixed(minimum, duty_step, duty_low, duty_high), 0)


def fixed(value, scale, low, high, floor=False):
    if not isinstance(value,(int,float)) or isinstance(value,bool) or not math.isfinite(value) or not low<=value<=high:
        raise CommandError(f'値は{low}〜{high}です')
    return int((Decimal(str(value))/Decimal(str(scale))).to_integral_value(rounding=ROUND_FLOOR if floor else ROUND_HALF_UP))


def encode_command(mode, axes):
    if mode not in (ANGLE,DUTY) or len(axes)!=2:raise CommandError('2軸の角度/Duty指令が必要です')
    packet=bytearray()
    for axis in axes:
        target=axis.get('value',0)
        raw=fixed(math.radians(target),.001,-32.767,32.767) if mode==ANGLE else fixed(target,.01,-80,80)
        current=axis.get('current',0);limit=axis.get('duty_limit',0)
        if 0<current<.01 or 0<limit<.5:raise CommandError('上限の最小値は10 mA / 0.5%です')
        packet+=struct.pack('<hBB',raw,fixed(current,.01,0,2,True),fixed(limit,.5,0,100 if mode==ANGLE else 80,True))
    return bytes(packet)


def decode_feedback(data):
    if len(data)!=8:raise CommandError('帰還DLCは8です')
    values=struct.unpack('<hHhH',data)
    return [dict(actual=None if values[2*i]==-32768 else math.degrees(values[2*i]*.001),
                 measured_current=None if values[2*i+1]==65535 else values[2*i+1]*.001) for i in (0,1)]


def decode_calibration(data):
    if len(data)!=8:raise CommandError('校正通知DLCは8です')
    values=struct.unpack('<hBBhBB',data);axes=[]
    for i in (0,1):
        angle,flags,state=values[3*i:3*i+3]
        if flags&~3 or state>6 or bool(flags&1)==(angle==-32768):raise CommandError('校正通知の無効値/flags/状態が不正です')
        axes.append(dict(initialised=bool(flags&1),initial_angle=None if angle==-32768 else angle*.001,
                         other_config=bool(flags&2),state=state))
    return axes


class MaintenanceWire(CanWire):
    reply_timeout=.8
    def session(self):
        if self.call(INFO)!=HARDWARE:raise CommandError('接続FWは旧駆動RPCです。Atlas通常CAN対応FWへ更新してください')
        self.opened=False

    def identity(self):
        identity=dict(board_id=self.call(BOARD,value=20),uid=[self.call(BOARD,value=v) for v in (21,22,23)],
                    error=self.call(BOARD,value=1),fault_axis=self.call(BOARD,value=18),board_mode=self.call(BOARD,value=19),
                    polarities=[self.call(BOARD,value=v) for v in (28,29)])
        try:
            identity['steering_supported']=self.call(BOARD,value=30)==2
        except RemoteError as error:
            if error.code!=1:raise
            identity['steering_supported']=False
        return identity

    def read_steering(self):
        profiles=[]
        for axis in (0,1):
            data=struct.pack('<IIII',*(self.call(READ_STEERING,axis,part) for part in range(4)))
            profiles.append(STEERING_FORMAT.unpack(data))
        return profiles

    def steering_status(self):
        return self.call(READ_STEERING, 0, 4)

    def apply_steering(self, profile):
        data=STEERING_FORMAT.pack(*profile)
        for part,word in enumerate(struct.unpack('<IIII',data)):
            if self.call(STAGE_STEERING,int(part!=0),word)!=word:
                raise CommandError('設定の準備応答が一致しません')
        crc=zlib.crc32(data)
        if self.call(APPLY_STEERING,0,crc)!=crc:
            raise CommandError('設定の反映応答が一致しません')
