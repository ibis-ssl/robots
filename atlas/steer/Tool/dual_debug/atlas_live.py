"""新CANの500 Hz送信・帰還・保守とPC側期限を管理する。表示スレッドから独立して動く。"""
from copy import deepcopy
import math
import struct
import threading
import time
from .model import CommandError, MockBackend, finite
from .recorder import make_recorder
from .cooldown import AiCooldown, cli_cooldown_path
from .atlas_protocol import MaintenanceWire, COAST, ANGLE, DUTY, INITIALIZE, INIT_CURRENT_LIMIT_A, INIT_DUTY_LIMIT_PERCENT, encode_command, decode_feedback, decode_calibration
from .transports import decode_can
from .rpc import BOARD, AXIS, RESET
from firmware_tools.probe_access import flash_pending


class AtlasBackend:
    transport='can'

    def __init__(self, transport='can', *, channel=None, offset=0, board_id=None, automatic_test=False,
                 cooldown_path=None, recorder=None, log_dir=None, host='127.0.0.1',port=19021,serial='',auto=False,link_factory=None):
        if transport!='can':raise CommandError('駆動経路はCANです。RTTは読出し専用です')
        self.channel,self.offset,self.expected_board_id=channel,offset,board_id
        self._preferred_offset=offset
        self._find_board_offset=False
        self.board_id=None;self.host,self.port,self.serial=host,port,serial
        self.automatic_test=automatic_test
        self.recorder,self._owns_recorder=make_recorder(recorder,log_dir,{'transport':'can','protocol':'atlas','automatic_test':automatic_test})
        self._cooldown=AiCooldown(cooldown_path or cli_cooldown_path()) if automatic_test else None
        self._lock=threading.RLock();self._maintenance_lock=threading.RLock()
        self._session_lock=threading.RLock()
        self._steering_apply_waiting=threading.Event()
        self._want=False;self._closed=threading.Event();self._ready=threading.Event();self._wake=threading.Event()
        self._thread=None;self._diag_thread=None;self._wire=None;self._bus=None;self._link_factory=link_factory
        self._requests=[0,0];self._commands=[dict(value=0,current=0,duty_limit=0) for _ in (0,1)]
        self._deadlines=[None,None];self._control_due=0;self._output_due=0;self._last_feedback=None
        self._diag_due=0;self._diag_running=False;self._last_sample=0;self._calibration_at=None;self._temperature_at=None
        self._identity={};self._calibration=[None,None]
        self._initializing_seen=[False,False]
        self._stats={'command_count':0,'control_count':0,'feedback_count':0,'max_command_gap_ms':0.,'deadline_misses':0}
        self._last_command_send=None
        self._flash_check_due=0;self._flash_wait=False
        self._state=MockBackend(automatic_test=automatic_test).snapshot()
        self._state.update(connected=False,connecting=False,route='CAN',transport='can',auto=auto,resetting=False,
                           error=0,battery=None,read_only=False,drive_ready=False,protocol='atlas',adapter_present=bool(channel))
        for axis in self._state['axes']:
            axis.update(ab_count=None,spi_degrees=None,actual=0,duty=None,measured_current=None,
                        low=0,high=0,allowed={'low':0,'high':0},sensor_age_ms=None,initialised=False,phase='idle',
                        initial_stage=0,current_limit=1,angle_duty_limit=100,init_neutral_duty=INIT_DUTY_LIMIT_PERCENT,init_search_duty=INIT_DUTY_LIMIT_PERCENT)

    def _log(self, message):
        self.recorder.event('backend.message',message=message)
        with self._lock:
            self._state['events'].insert(0,dict(time=time.strftime('%H:%M:%S'),message=message))
            del self._state['events'][40:]

    def snapshot(self):
        with self._lock:
            state=deepcopy(self._state);state['timing']=dict(self._stats)
            if self._temperature_at is None or time.monotonic()-self._temperature_at>=2.5:
                state['battery']=None
                for axis in state['axes']:axis['temperature']=None
            if self._cooldown:
                for i,axis in enumerate(state['axes']):
                    axis['cool']=0 if self._requests[i] else self._cooldown.remaining(i)
                    if axis['cool'] and axis['phase']=='idle':axis['phase']='cooling'
        state['logging']=self.recorder.status()
        return state

    def c610_context(self):
        """Report the live bus and steering interlocks without copying telemetry."""
        with self._lock:
            axes = self._state['axes']
            ready = self._state['connected'] and not self._state['resetting'] and not self._flash_wait
            bus = self._bus if ready else None
            return (bus, self._state['error'], all(axis['initialised'] for axis in axes),
                    any(axis['phase'] == 'initialising' for axis in axes))

    def _new_link(self):
        if self._link_factory:return self._link_factory()
        if not self.channel:
            from .transports import detect
            found=detect()['adapters']
            if not found:raise CommandError('CANRushが見つかりません')
            self.channel=found[0]['channel']
        return MaintenanceWire(self.channel,self.offset)

    def _open(self):
        offsets=(self._preferred_offset,16-self._preferred_offset) if self._find_board_offset else (self.offset,)
        errors=[]
        for offset in offsets:
            self.offset=offset
            try:
                self._open_at_offset()
                return
            except (CommandError,TimeoutError) as error:
                errors.append(f'offset {offset}: {error}')
        raise CommandError(' / '.join(errors))

    def _open_at_offset(self):
        from .shared_can import SharedCanBus
        from .canrush import CanRushBus
        wire=self._new_link();wire.recorder=self.recorder
        try:
            wire.connect();identity=wire.identity()
            board=identity['board_id']
            if board not in (0,1,0xffffffff):raise CommandError('FWのboard_idが不正です')
            if self.expected_board_id is not None and board!=self.expected_board_id and (board in (0,1) or self._find_board_offset):
                raise CommandError(f'指定board_id={self.expected_board_id}と実機ID={board}が異なります')
            steering=wire.read_steering() if identity.get('steering_supported') else None
            steering_status=wire.steering_status() if steering is not None else None
            ids=[0] if board==0xffffffff else [0,0x230+board*2,0x290+board*2,0x510+board*2]
            if hasattr(wire,'normal_bus'):bus=wire.normal_bus(ids)
            else:bus=SharedCanBus(self.channel,self.offset,CanRushBus,identifiers=ids)
        except BaseException:
            wire.close();raise
        with self._maintenance_lock:self._wire=wire;self._bus=bus
        with self._lock:
            self._identity=identity;self.board_id=None if board==0xffffffff else board
            self._clear_motion('接続：指令の再生なし')
            self._state.update(connected=True,connecting=False,board_id=self.board_id,uid=identity['uid'],
                               steering=steering,steering_status=steering_status,
                               error=identity['error'],fault_axis=identity['fault_axis'],board_mode=identity['board_mode'],
                               drive_ready=self.board_id is not None,sampled_at=time.monotonic())
            self._last_feedback=time.monotonic();self._calibration_at=None;self._calibration=[None,None]
            for axis in self._state['axes']:
                axis.update(current_limit=1,init_current=INIT_CURRENT_LIMIT_A)
            self._control_due=0;self._diag_due=0
        self.recorder.metadata(fw_identity=identity,board_id=self.board_id)
        self._ready.set();self._log(f'Atlas CAN接続 / ID {self.board_id} / 駆動は明示操作待ち')

    def _send(self, identifier, data):
        import can
        self._bus.send(can.Message(arbitration_id=identifier,is_extended_id=False,data=data),timeout=.02)
        self.recorder.wire('can','tx',bytes(data),can_id=identifier)

    def _clear_motion(self, reason, indices=(0,1)):
        for i in indices:
            if self._requests[i] and self._cooldown:self._cooldown.hold((i,))
            self._requests[i]=COAST;self._commands[i]=dict(value=0,current=0,duty_limit=0);self._deadlines[i]=None
            self._state['axes'][i].update(duty=0,continuous=False,realtime=False,phase='idle',reason=reason)
        self._control_due=0
        if not any(self._requests):self._last_command_send=None

    def _stop(self, indices=(0,1)):
        with self._lock:
            self._clear_motion('coast停止要求',indices)
            if self._bus and self.board_id is not None:
                self._send(0x350+2*self.board_id,bytes(self._requests))
                self._stats['control_count']+=1
        self._wake.set()

    def _disconnect_link(self):
        with self._maintenance_lock:
            if self._bus:
                try:self._stop()
                except Exception:pass
                self._bus.shutdown();self._bus=None
            if self._wire:self._wire.close();self._wire=None
        with self._lock:
            self._clear_motion('切断：保留指令を破棄')
            self._temperature_at=None
            self._state.update(connected=False,drive_ready=False,connecting=self._want,steering=None)
            for axis in self._state['axes']:axis.update(initialised=False,ab_count=None,spi_degrees=None,duty=None)
        self._ready.clear()

    def _receive(self, frame):
        data=bytes(frame.data);now=time.monotonic();identifier=frame.arbitration_id
        self.recorder.wire('can','rx',data,can_id=identifier)
        first=2*self.board_id if self.board_id is not None else -1
        with self._lock:
            if identifier==0 and len(data)==8:
                node,error,_=struct.unpack('<HHf',data)
                self._state.update(error=error or 6,fault_axis=node-first if node-first in (0,1) else 255)
                self._clear_motion('0x000エラー：両軸停止');self._diag_due=0;return
            if identifier==0x230+first:
                axes=decode_feedback(data)
                elapsed=(now-self._last_feedback)*1000 if self._last_feedback else 0
                self._last_feedback=now;self._stats['feedback_count']+=1
                self._state.update(sampled_at=now,sample_period_ms=elapsed)
                for i,value in enumerate(axes):
                    target=self._state['axes'][i]
                    target['actual']=value['actual'] if value['actual'] is not None else 0
                    target['measured_current']=value['measured_current']
                    target['initialised']=bool(self._calibration[i] and self._calibration[i]['initialised'] and value['actual'] is not None)
                    if target['initialised']:target['angle_error']=target['target']-target['actual']
            elif identifier==0x510+first:
                self._calibration=decode_calibration(data);self._calibration_at=now
                for i,cal in enumerate(self._calibration):
                    axis=self._state['axes'][i];state=cal['state']
                    axis.update(initialised=cal['initialised'],initial_angle=cal['initial_angle'],other_config=cal['other_config'],atlas_state=state)
                    if state==6:
                        self._state['error']=self._state['error'] or 65535;self._clear_motion('基板FAULT');self._diag_due=0
                    if self._requests[i]==INITIALIZE:
                        if state==2:axis['phase']='initialising';self._initializing_seen[i]=True
                        elif cal['initialised'] and self._initializing_seen[i]:
                            self._clear_motion('初期校正完了',(i,));axis['initialised']=True;self._diag_due=0
            elif identifier==0x290+first and len(data) in (4,6):
                self._temperature_at=now
                sample=decode_can(0,identifier,data)
                self._state['battery']=sample['battery']
                for i,t in enumerate(sample['values']):self._state['axes'][i]['temperature']=t

    def _diagnostics(self):
        try:
            with self._maintenance_lock:
                wire=self._wire
                if wire is None or self._steering_apply_waiting.is_set():return
                timeout=getattr(wire,'reply_timeout',.8)
                wire.reply_timeout=.25
                try:
                    board=[]
                    for field in (1,18,19):
                        if self._steering_apply_waiting.is_set():return
                        board.append(wire.call(BOARD,value=field))
                    error,fault,mode=board
                    rows=[]
                    for i in (0,1):
                        row={}
                        for field in (0,1,2,5,7,8):
                            if self._steering_apply_waiting.is_set():return
                            row[field]=wire.call(AXIS,i,field)
                        rows.append(row)
                    steering_status=wire.steering_status() if self._state.get('steering') is not None else None
                finally:
                    wire.reply_timeout=timeout
            now=time.monotonic()
            with self._lock:
                if self._wire is not wire:return
                error=error or self._state.get('error',0)
                self._state.update(error=error,fault_axis=fault,board_mode=mode,diagnostic_at=now,steering_status=steering_status)
                if error:self._clear_motion('FWエラー：両軸停止')
                for i,row in enumerate(rows):
                    axis=self._state['axes'][i]
                    signed=lambda v:v-0x100000000 if v&0x80000000 else v
                    low,high=signed(row[7])/1000,signed(row[8])/1000
                    axis.update(ab_count=signed(row[1]),spi_degrees=(row[2]&65535)*360/65536,
                                sensor_age_ms=row[2]>>16,duty=signed(row[5])/10,low=low,high=high,
                                allowed={'low':low+30,'high':high-30},initial_stage=(row[0]>>24)&255)
                    if self._requests[i]==INITIALIZE and (row[0]&15) in (2,4):self._initializing_seen[i]=True
        except Exception as error:self._log('診断読出し: '+str(error))
        finally:self._diag_running=False

    def _tick(self, now):
        with self._lock:
            if self._last_command_send is not None and now-self._last_command_send>=.1:
                self._clear_motion('PC送信が100 ms以上停止：指令を破棄')
            for i,deadline in enumerate(self._deadlines):
                if deadline is not None and now>=deadline:self._clear_motion('PC駆動期限で停止',(i,))
            if self.board_id is None:return
            if self._last_feedback and now-self._last_feedback>.15:
                self._stop();raise ConnectionError('500 Hz帰還が150 ms以上停止しました。指令を破棄します')
            if now>=self._control_due:
                self._send(0x350+2*self.board_id,bytes(self._requests));self._control_due=now+.1;self._stats['control_count']+=1
            active=[v for v in self._requests if v in (ANGLE,DUTY)]
            if active and now>=self._output_due:
                if self._last_command_send is not None:
                    gap=(now-self._last_command_send)*1000
                    self._stats['max_command_gap_ms']=max(self._stats['max_command_gap_ms'],gap)
                    if gap>10:self._stats['deadline_misses']+=1
                self._send((0x120 if active[0]==ANGLE else 0x130)+2*self.board_id,encode_command(active[0],self._commands))
                self._last_command_send=now;self._stats['command_count']+=1
                self._output_due=now+.002 if now-self._output_due>.01 else self._output_due+.002

    def _work(self):
        retry=0
        while not self._closed.is_set():
            try:
                with self._session_lock:
                    now=time.monotonic()
                    if now>=self._flash_check_due:
                        self._flash_check_due=now+.05;self._flash_wait=flash_pending()
                    if self._flash_wait:
                        if self._wire:
                            self._disconnect_link();self._log('FW書込み待ち：coast・指令破棄・接続解放')
                    elif not self._want:
                        if self._wire:self._disconnect_link()
                    elif self._wire is None and time.monotonic()>=retry:self._open()
                    if self._want and self._bus is not None:
                        for _ in range(128):
                            frame=self._bus.recv(0)
                            if frame is None:break
                            self._receive(frame)
                        now=time.monotonic();self._tick(now)
                        if now>=self._diag_due and not self._diag_running:
                            self._diag_due=now+.5;self._diag_running=True
                            self._diag_thread=threading.Thread(target=self._diagnostics,daemon=True,name='Atlas diagnostics');self._diag_thread.start()
                        if now-self._last_sample>=.02:
                            self._last_sample=now;self.recorder.sample(self.snapshot(),{'protocol':'atlas'},self.recorder.now())
                # WindowsのEvent.waitは標準タイマー周期（約16ms）へ丸まる。
                # Pythonの高分解能sleepを使い、指令の2ms期限を位相で管理する。
                if self._want and self._bus:time.sleep(.0003)
                else:self._wake.wait(.02)
                self._wake.clear()
            except Exception as error:
                with self._session_lock:self._log(str(error));self._disconnect_link();retry=time.monotonic()+1
        self._disconnect_link()

    def _validate_axis(self, index):
        if type(index) is not int or index not in (0,1):raise CommandError('axisは0/1です')

    def _drive(self, operation, args):
        if operation=='realtime' and args.get('mode') not in ('manual','angle'):raise CommandError('modeはmanual/angleです')
        if operation in ('duty','realtime') and args.get('mode','manual')=='manual' and args.get('value')==0:
            self._validate_axis(args.get('axis'));self._stop((args['axis'],));return self.snapshot()
        indices=(0,1) if operation in ('initialize_both','realtime_both') else (args.get('axis'),)
        for i in indices:self._validate_axis(i)
        with self._lock:
            if not self._state['connected'] or not self._state['drive_ready']:raise CommandError('board_idを設定してから駆動してください')
            if self._state['error']:raise CommandError('基板エラー保持中です。MCUリセットが必要です')
            mode=INITIALIZE if operation.startswith('initialize') else ANGLE if operation in ('angle','realtime_both') or args.get('mode')=='angle' else DUTY
            if any(r not in (COAST,mode) for i,r in enumerate(self._requests) if i not in indices):
                raise CommandError('同基板の同時動作は同じモードにしてください。先に他軸を停止してください')
            proposed=deepcopy(self._commands);deadlines={};now=time.monotonic()
            for i in indices:
                if self._requests[i] not in (COAST,mode):raise CommandError('モードを変える前に軸を停止してください')
                if self._cooldown and self._requests[i]==COAST:self._cooldown.require_ready((i,))
                if mode==INITIALIZE:
                    duration=min(float(args.get('timeout',30)),30)
                    if not .1<=duration<=30:raise CommandError('初期化期限は0.1〜30秒です')
                    for key,expected in (('search_duty',INIT_DUTY_LIMIT_PERCENT),('neutral_duty',INIT_DUTY_LIMIT_PERCENT),('current',INIT_CURRENT_LIMIT_A)):
                        if args.get(key) is not None and args[key]!=expected:raise CommandError(f'初期化はFW固定の探索{INIT_DUTY_LIMIT_PERCENT:g}%・中立{INIT_DUTY_LIMIT_PERCENT:g}%・電流{INIT_CURRENT_LIMIT_A:g} Aを使用します')
                else:
                    value=args.get('values',[0,0])[i] if operation=='realtime_both' else args.get('value')
                    current=args.get('currents',[1,1])[i] if operation=='realtime_both' else args.get('current',1)
                    limit=args.get('duty_limits',[100,100])[i] if operation=='realtime_both' else args.get('duty_limit',self._state['axes'][i]['angle_duty_limit'] if mode==ANGLE else 80)
                    if mode==ANGLE and (not self._state['axes'][i]['initialised'] or not self._state['axes'][i]['allowed']['low']<=value<=self._state['axes'][i]['allowed']['high']):
                        raise CommandError('初期化済みの機械可動範囲内の角度を指定してください')
                    proposed[i]=dict(value=value,current=current,duty_limit=limit)
                    encoded=encode_command(mode,[proposed[i],dict(value=0,current=0,duty_limit=0)])
                    raw,raw_current,raw_limit=struct.unpack('<hBB',encoded[:4])
                    proposed[i]=dict(value=math.degrees(raw*.001) if mode==ANGLE else raw*.01,current=raw_current*.01,duty_limit=raw_limit*.5)
                    continuous=operation in ('realtime','realtime_both') and not self.automatic_test
                    duration=None if continuous else float(args.get('seconds',3))
                    if duration is not None and not .1<=duration<=3:raise CommandError('駆動期限は0.1〜3秒です')
                deadlines[i]=None if duration is None else now+duration
            for i in indices:
                first=self._requests[i]==COAST
                if first and self._cooldown:self._cooldown.hold((i,),30+(30 if mode==INITIALIZE else 3))
                self._requests[i]=mode;self._commands[i]=proposed[i]
                if first or not self.automatic_test:self._deadlines[i]=deadlines[i]
                axis=self._state['axes'][i];axis.update(mode='manual' if mode==DUTY else 'angle',phase='initialising' if mode==INITIALIZE else 'running',
                    reason='初期化要求送信' if mode==INITIALIZE else '通常CAN指令',realtime=operation.startswith('realtime'),continuous=deadlines[i] is None,
                    seconds=30 if mode==INITIALIZE else args.get('seconds',3),target=proposed[i]['value'] if mode==ANGLE else axis['target'],
                    current_limit=proposed[i]['current'] if mode!=INITIALIZE else INIT_CURRENT_LIMIT_A)
                if mode==INITIALIZE:axis['initialised']=False;self._initializing_seen[i]=False
            self._control_due=0;self._output_due=0
        self._wake.set();return self.snapshot()

    def execute(self, operation, args=None):
        args=args or {}
        self.recorder.event('command.request',operation=operation,args=args)
        if operation in ('status','info'):return self.snapshot() if operation=='status' else dict(self._identity,protocol='atlas',transport='can')
        if operation=='route':
            if args.get('route','CAN')!='CAN':raise CommandError('駆動GUIはCANを使ってください。RTTは読出し専用です')
            return self.snapshot()
        if operation=='connect':
            if 'board_id' in args:
                board=args['board_id']
                if board is not None and (type(board) is not int or board not in (0,1)):
                    raise CommandError('接続するboard_idは0/1です')
                with self._session_lock:
                    if self._want or self._wire is not None:
                        raise CommandError('接続先を変える前に切断してください')
                    self.expected_board_id=board
                    self._find_board_offset=board is not None
                    self.offset=self._preferred_offset
            self._want=True;self._state['connecting']=True
            if self._thread is None:self._thread=threading.Thread(target=self._work,daemon=True,name='Atlas 500 Hz');self._thread.start()
            self._wake.set()
            if not self._ready.wait(5):raise CommandError('Atlas接続に失敗しました。イベント履歴を確認してください')
            return self.snapshot()
        if operation=='disconnect':
            self._want=False
            with self._session_lock:self._disconnect_link()
            self._wake.set()
            return self.snapshot()
        if operation in ('stop','realtime_stop'):
            index=args.get('axis')
            if index is not None:self._validate_axis(index)
            self._stop((0,1) if index is None else (index,));return self.snapshot()
        if operation=='mode':
            self._validate_axis(args.get('axis'));self._stop((args['axis'],))
            self._state['axes'][args['axis']]['mode']=args.get('mode','manual');return self.snapshot()
        if operation=='angle_limit':
            i=args.get('axis');self._validate_axis(i);value=args.get('duty_limit')
            encode_command(ANGLE,[dict(value=0,current=.01,duty_limit=value),dict(value=0,current=0,duty_limit=0)])
            with self._lock:
                self._state['axes'][i]['angle_duty_limit']=value;self._state['axes'][i]['init_neutral_duty']=20
                if self._requests[i]==ANGLE:self._commands[i]['duty_limit']=value
            self._wake.set();return self.snapshot()
        if operation in ('duty','angle','initialize','initialize_both','realtime','realtime_both'):return self._drive(operation,args)
        if operation=='apply_steering':return self._apply_steering(args['values'])
        if operation in ('reset','provision'):
            with self._session_lock:
                self._stop();self._closed.wait(.02)
                with self._maintenance_lock:
                    if self._wire is None:raise CommandError('先に接続してください')
                    op=RESET if operation=='reset' else args.get('opcode',33)
                    if op not in (RESET,33,36):raise CommandError('保守操作が不正です')
                    value=0 if op==RESET else args.get('value',args.get('board_id'))
                    if type(value) is not int:raise CommandError('設定値を整数で指定してください')
                    self._wire.call(op,args.get('axis',0),value)
                    if op==33:self.expected_board_id=value
                    with self._lock:self._state['resetting']=True
                self._disconnect_link();self._ready.clear();self._closed.wait(.3)
            self._wake.set()
            if not self._ready.wait(5):raise CommandError('保存/リセット後の再接続を確認してください')
            self._state['resetting']=False;return self.snapshot()
        if operation=='diagnostics':self._diagnostics();return self.snapshot()
        if operation in ('lut','read_settings'):
            from .rtt_readonly import ReadOnlyBackend
            reader=ReadOnlyBackend(host=self.host,port=self.port,serial=self.serial)
            try:
                reader.execute('connect')
                if reader.execute('info').get('uid')!=self._identity.get('uid'):
                    raise CommandError('RTTのUIDがCAN接続先と異なります。対応するST-Link serialを指定してください')
                result=reader.execute(operation,args)
                self._log(f'RTT {operation} 読出し完了: {result.get("path", "取得済み")}');return result
            finally:reader.close()
        raise CommandError('Atlasで未対応の操作: '+operation)

    def _apply_steering(self, values):
        from .atlas_protocol import steering_profile
        profile=steering_profile(values)
        self._steering_apply_waiting.set()
        try:
            return self._apply_steering_profile(profile)
        finally:
            self._steering_apply_waiting.clear()

    def _apply_steering_profile(self, profile):
        with self._maintenance_lock:
            wire=self._wire
            with self._lock:
                if wire is None or self._state.get('steering') is None:
                    raise CommandError('制御設定に対応するFWへ接続してください')
                if self._state['error'] or any(mode not in (COAST,ANGLE) for mode in self._requests):
                    raise CommandError('異常のない停止中か角度制御中に変更してください')
                if self._state['steering_status']!=2 and all(current==profile for current in self._state['steering']):
                    return self._state['steering']
            timeout, attempts=wire.reply_timeout,getattr(wire,'reply_attempts',2)
            wire.reply_timeout,wire.reply_attempts=.25,3
            try:
                wire.apply_steering(profile)
                actual=wire.read_steering()
                status=wire.steering_status()
                with self._lock:self._state.update(steering=actual,steering_status=status)
                if actual!=[profile,profile]:raise CommandError('反映した設定の読戻しが一致しません')
                return actual
            except Exception:
                # 応答を失った場合も、次の編集前に実際の保存値を読み直す。
                try:
                    actual=wire.read_steering()
                    status=wire.steering_status()
                    with self._lock:self._state.update(steering=actual,steering_status=status)
                except Exception as error:self._log('制御設定の読戻し: '+str(error))
                raise
            finally:
                wire.reply_timeout,wire.reply_attempts=timeout,attempts

    def close(self):
        self._want=False
        try:self._stop()
        finally:
            self._closed.set();self._wake.set()
            if self._thread:self._thread.join(4)
            if self._owns_recorder:self.recorder.close()
