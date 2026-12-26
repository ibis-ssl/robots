"""GUIに依存しないモック状態機械。独立軸、初期化、範囲、時間制限を担当する。"""
from dataclasses import asdict, dataclass
from datetime import datetime
import math
DEFAULT_CURRENT_A = 1.0
MAX_CURRENT_A = 2.0

def angle_duty_limit(value):
    if not finite(value) or not .1<=value<=80:raise CommandError('Duty上限は0.1～80%で指定してください')
    return round(value*10)/10

def initialization_config(args):
    if not isinstance(args,dict):raise CommandError('初期化設定はオブジェクトで指定してください')
    search=args.get('search_duty',15);neutral=args.get('neutral_duty',20);current=args.get('current',DEFAULT_CURRENT_A)
    if not finite(search) or not .1<=search<=20 or not finite(neutral) or not .1<=neutral<=80:
        raise CommandError('探索Dutyは0.1〜20%、角度・中立の上限は0.1〜80%です')
    if not finite(current) or not .001<=current<=MAX_CURRENT_A:
        raise CommandError('初期化電流は0.001〜2 Aです')
    return {'search_duty':round(search*10)/10,'neutral_duty':round(neutral*10)/10,'current':round(current*1000)/1000}
from copy import deepcopy


class CommandError(ValueError):
    """操作条件や値が満たされていない。"""


def finite(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


@dataclass
class AxisState:
    id: int
    low: float
    high: float
    actual: float
    mode: str = 'manual'
    initialised: bool = False
    target: float = 0
    requested_duty: float = 15
    duty: float = 0
    current_limit: float = DEFAULT_CURRENT_A
    init_search_duty: float = 15
    init_neutral_duty: float = 20
    angle_duty_limit: float = 20
    init_current: float = DEFAULT_CURRENT_A
    seconds: float = 3
    phase: str = 'idle'
    elapsed: float = 0
    cool: float = 0
    reason: str = '待機'
    spi_error_degrees: float = 0
    realtime: bool = False
    continuous: bool = False

    @property
    def allowed(self):
        return {'low': self.low + 30, 'high': self.high - 30}


class MockBackend:
    """GUIとCLIが共有する操作API。タイマーもQtも通信ライブラリーも持たない。"""
    transport = 'mock'

    def __init__(self, *, automatic_test=True):
        self.automatic_test = automatic_test
        self.axes = [AxisState(0, -500, 500, -18), AxisState(1, -480, 480, 28)]
        self.error=0;self.fault_axis=255
        self.connected = False
        self.auto = True
        self.route = 'CAN'
        self.adapter_present = True
        self.events = []

    def log(self, message):
        self.events.insert(0, {'time': datetime.now().strftime('%H:%M:%S'), 'message': message})
        del self.events[40:]

    def axis(self, index):
        if type(index) is not int or index not in (0, 1):
            raise CommandError('axisは0または1です')
        return self.axes[index]

    def auto_route(self):
        if self.auto and not self.connected:
            self.route = 'CAN' if self.adapter_present else 'RTT'

    def ready(self, axis):
        return self.connected and not self.error and axis.phase == 'idle' and axis.cool <= 0

    def stop(self, axis, reason='手動停止'):
        active = axis.phase in ('running', 'initialising')
        if axis.phase == 'initialising':
            axis.initialised = False
        axis.duty = axis.elapsed = 0
        axis.realtime = False
        axis.continuous = False
        if active:
            axis.cool = 30 if self.automatic_test else 0
        axis.phase = 'cooling' if axis.cool else 'idle'
        axis.reason = reason
        if active:
            self.log(f'M{axis.id} {reason} · 無出力' + ('・冷却30秒' if self.automatic_test else '・ユーザー操作'))

    def disconnect(self, reason='接続を切断'):
        for axis in self.axes:
            self.stop(axis, reason)
            axis.initialised = False
        self.connected = False
        self.auto_route()
        self.log(reason + ' · 角度基準を解除')

    def command(self, axis, operation, args):
        realtime=bool(args.get('_realtime',False))
        update=realtime and axis.realtime and axis.phase=='running' and axis.mode==('manual' if operation=='duty' else 'angle')
        if not self.ready(axis) and not update:
            raise CommandError('接続・冷却状態を確認してください')
        current = args.get('current', axis.current_limit)
        seconds = args.get('seconds', axis.seconds)
        value = args.get('value')
        if not finite(current) or not 0 < current <= MAX_CURRENT_A:
            raise CommandError('電流上限は0より大きく2 A以下です')
        if not finite(seconds) or not .1 <= seconds <= 3:
            raise CommandError('駆動時間は0.1〜3秒です')
        if operation == 'duty':
            if not finite(value) or not 0 < abs(value) <= 80:
                raise CommandError('Dutyは0以外の−80〜+80%です')
        else:
            if not axis.initialised:
                raise CommandError('角度初期化を完了してください')
            if not finite(value) or not axis.allowed['low'] <= value <= axis.allowed['high']:
                raise CommandError(f"指定可能範囲は {axis.allowed['low']:g}° 〜 +{axis.allowed['high']:g}°です")
        if operation=='angle' and 'duty_limit' in args:
            axis.angle_duty_limit=axis.init_neutral_duty=angle_duty_limit(args['duty_limit'])
        # Validate everything before mutating the axis: rejected commands leave no partial state.
        axis.current_limit, axis.seconds = current, seconds
        axis.mode = 'manual' if operation == 'duty' else 'angle'
        if operation == 'duty':
            axis.requested_duty = axis.duty = value
        else:
            axis.target, axis.duty = value, 0
        axis.phase = 'running'
        if not update:axis.elapsed=0
        axis.realtime=realtime
        axis.continuous=realtime and not self.automatic_test
        axis.reason = 'Duty出力中' if operation == 'duty' else '目標角へ移動'
        self.log(f'M{axis.id} {operation} {value:g} を開始')

    def tick(self, dt):
        for axis in self.axes:
            if axis.phase == 'cooling':
                axis.cool = max(0, axis.cool - dt)
                if axis.cool < 1e-8:
                    axis.cool, axis.phase, axis.reason = 0, 'idle', '冷却完了・開始操作待ち'
                continue
            if axis.phase == 'initialising':
                axis.elapsed += dt
                axis.reason = '端位置を確認' if axis.elapsed < .9 else '中立へ移動'
                if axis.elapsed >= .9:
                    axis.actual += -axis.actual * min(1, dt * 4)
                if axis.elapsed >= 2 - 1e-9:
                    axis.actual = axis.target = 0
                    self.stop(axis, '初期化完了・中立到達')
                    axis.initialised = True
                continue
            if axis.phase != 'running':
                continue
            axis.elapsed += dt
            if axis.mode == 'manual':
                axis.actual = max(axis.low, min(axis.high, axis.actual + axis.duty * 5 * dt))
            else:
                error = axis.target - axis.actual
                axis.duty = max(-axis.angle_duty_limit, min(axis.angle_duty_limit, error * .4))
                axis.actual += max(-600 * dt, min(600 * dt, error))
                if abs(axis.target - axis.actual) < .1:
                    axis.actual = axis.target
                    if not axis.continuous:self.stop(axis, '目標到達')
                    continue
            if not axis.continuous and axis.elapsed >= axis.seconds - 1e-9:
                self.stop(axis, '3秒上限' if axis.seconds == 3 else '設定時間終了')

    def snapshot(self):
        axes = []
        for axis in self.axes:
            value = asdict(axis)
            value['allowed'] = axis.allowed
            value['ab_count'] = round(-axis.actual * 387286 / 360)
            value['spi_degrees'] = (axis.actual + 123 + axis.id * 17) % 360
            value['measured_current'] = min(axis.current_limit, abs(axis.duty) * .006) if abs(axis.duty) > 24 else None
            value['angle_error'] = axis.target - axis.actual if axis.initialised else None
            axes.append(value)
        return {'battery': 24.9 if self.connected else None, 'connected': self.connected, 'route': self.route, 'auto': self.auto,
                'adapter_present': self.adapter_present, 'axes': axes, 'events': list(self.events), 'automatic_test': self.automatic_test,'error':self.error,'fault_axis':self.fault_axis,'board_mode':3 if self.error else 2,'resetting':False}

    def execute(self, operation, args=None):
        args = args or {}
        if operation=='angle_limit':
            axis=self.axis(args.get('axis'))
            if not self.connected or self.error:raise CommandError('Connect without fault before configuration')
            axis.angle_duty_limit=axis.init_neutral_duty=angle_duty_limit(args.get('duty_limit'))
            return self.snapshot()
        if operation=='reset':
            if not self.connected:raise CommandError('接続後にMCUリセットを行ってください')
            for item in self.axes:
                self.stop(item,'MCU reset');item.initialised=False;item.target=0
            self.error=0;self.fault_axis=255
            return self.snapshot()
        if self.error and operation in ('initialize','initialize_both','realtime','realtime_both','duty','angle'):
            raise CommandError('異常状態を保持中です。MCUリセットで復帰してください')
        if operation in ('initialize_both','realtime_both'):
            candidate=deepcopy(self)
            if operation=='initialize_both':
                configs=args.get('configs',[{},{}])
                if not isinstance(configs,list) or len(configs)!=2:raise CommandError('configsはM0/M1の2要素です')
                for index in (0,1):candidate.execute('initialize',{'axis':index,**initialization_config(configs[index])})
            else:
                values=args.get('values');currents=args.get('currents',[DEFAULT_CURRENT_A,DEFAULT_CURRENT_A])
                if not isinstance(values,list) or len(values)!=2 or not isinstance(currents,list) or len(currents)!=2:
                    raise CommandError('values/currentsはM0/M1の2要素です')
                limits=args.get('duty_limits')
                if limits is not None:
                    if not isinstance(limits,list) or len(limits)!=2:raise CommandError('duty_limits requires two values')
                    limits=[angle_duty_limit(v) for v in limits]
                for index in (0,1):candidate.execute('realtime',{'axis':index,'mode':'angle','value':values[index],'current':currents[index],**({'duty_limit':limits[index]} if limits is not None else {})})
            self.__dict__.update(candidate.__dict__)
            return self.snapshot()
        if operation=='realtime_stop':return self.execute('stop',args)
        if operation=='realtime':
            axis=self.axis(args.get('axis'));mode=args.get('mode')
            if mode not in ('manual','angle'):raise CommandError('モードが不正です')
            if mode=='manual' and args.get('value')==0:return self.execute('stop',args)
            self.command(axis,'duty' if mode=='manual' else 'angle',{**args,'_realtime':True})
            return self.snapshot()
        axis = self.axis(args.get('axis')) if operation in ('mode', 'initialize', 'duty', 'angle') or operation == 'stop' and 'axis' in args else None
        if operation == 'info':
            return {'backend': 'mock', 'protocol': 1, 'hardware': 'DualDCMotorDriver_V4', 'axes': 2,
                    'simulation': True, 'capabilities': ['status', 'initialize', 'duty', 'angle', 'stop'], 'margin_degrees': 30}
        if operation == 'connect':
            self.auto_route()
            if self.route == 'CAN' and not self.adapter_present:
                raise CommandError('CANアダプターが見つかりません')
            self.connected = True
            self.log(self.route + ' 接続完了（モック）')
        elif operation == 'disconnect':
            self.disconnect()
        elif operation == 'adapter':
            if type(args.get('present')) is not bool:
                raise CommandError('presentはtrue/falseです')
            self.adapter_present = args['present']
            if not self.adapter_present and self.connected and self.route == 'CAN':
                self.disconnect('CANアダプター切断')
            else:
                self.auto_route()
        elif operation == 'route':
            if self.connected:
                raise CommandError('経路変更は切断後に行ってください')
            route = args.get('route', self.route)
            if route not in ('CAN', 'RTT'):
                raise CommandError('routeはCANまたはRTTです')
            if 'auto' in args and type(args['auto']) is not bool:
                raise CommandError('autoはtrue/falseです')
            self.auto = args.get('auto', False)
            self.route = route
            self.auto_route()
        elif operation == 'mode':
            if axis.phase in ('running', 'initialising'):
                raise CommandError('停止してからモードを変更してください')
            if args.get('mode') not in ('manual', 'angle'):
                raise CommandError('modeはmanualまたはangleです')
            axis.mode = args['mode']
        elif operation == 'initialize':
            config=initialization_config(args)
            if not self.ready(axis):
                raise CommandError('接続・冷却状態を確認してください')
            axis.init_search_duty=config['search_duty'];axis.init_neutral_duty=axis.angle_duty_limit=config['neutral_duty'];axis.init_current=config['current']
            axis.current_limit=axis.init_current
            axis.initialised, axis.mode, axis.phase, axis.elapsed = False, 'angle', 'initialising', 0
            axis.duty, axis.reason = 0, '端位置を確認'
            self.log(f'M{axis.id} 角度初期化を開始')
        elif operation in ('duty', 'angle'):
            self.command(axis, operation, args)
        elif operation == 'stop':
            for item in [axis] if axis else self.axes:
                self.stop(item, '手動停止' if axis else '両軸停止')
        elif operation == 'advance':
            seconds = args.get('seconds')
            if not finite(seconds) or not 0 <= seconds <= 3600:
                raise CommandError('secondsは0〜3600です')
            while seconds > 1e-9:
                step = min(.05, seconds)
                self.tick(step)
                seconds -= step
        elif operation != 'status':
            raise CommandError('未対応の操作: ' + str(operation))
        return self.snapshot()

    def close(self):
        for axis in self.axes:
            self.stop(axis, '終了')
