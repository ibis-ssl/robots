"""GUI/CLI共通の実機セッション。通信専用スレッドで期限更新・状態取得・初期化区間を管理する。"""
from concurrent.futures import Future
from copy import deepcopy
import math
import queue
import threading
import time
import uuid
from .recorder import make_recorder, _operation
from .model import CommandError, MockBackend, finite, DEFAULT_CURRENT_A, MAX_CURRENT_A, initialization_config, angle_duty_limit
from . import rpc


def signed(value):
    return value-0x100000000 if value&0x80000000 else value


class LegacyLiveBackend:
    def __init__(self,transport='rtt',*,host='127.0.0.1',port=19021,channel=None,offset=0,serial='',auto=False,wire_factory=None,automatic_test=False,cooldown_path=None,recorder=None,log_dir=None):
        self.recorder,self._owns_recorder=make_recorder(recorder,log_dir,{"transport":transport,"automatic_test":automatic_test})
        from .cooldown import AiCooldown
        self._cooldown=AiCooldown(cooldown_path) if automatic_test else None
        self._active_axes=set()
        self._run_until=[0.0,0.0]
        self.automatic_test=automatic_test
        self.transport=transport;self.host=host;self.port=port;self.channel=channel;self.offset=offset;self.serial=serial
        self._wire_factory=wire_factory;self._wire=None;self._thread=None;self._want=False;self._closed=threading.Event()
        self._queue=queue.PriorityQueue();self._number=0;self._lock=threading.RLock();self._init_jobs=set()
        self._realtime={}
        self._epochs=[0,0];self._last_realtime=[0,0];self._pair_seq=0
        self._state=MockBackend(automatic_test=automatic_test).snapshot();self._state.update(auto=auto,route=transport.upper(),adapter_present=bool(channel),battery=None,connecting=False,error=0,transport=transport)
        for axis in self._state['axes']:
            axis.update(actual=0,low=0,high=0,ab_count=0,spi_degrees=0,measured_current=None)
        self._info={'simulation':False,'axes':2,'hardware':'DualDCMotorDriver_V4','capabilities':['status','initialize','duty','angle','stop']}

    def _new_wire(self):
        if self._wire_factory:return self._wire_factory()
        if self.transport=='can':
            if not self.channel:
                from .transports import detect
                found=detect()['adapters']
                if not found:raise CommandError('CANRushが見つかりません')
                self.channel=found[0]['channel']
            return rpc.CanWire(self.channel,self.offset)
        return rpc.RttWire(self.host,self.port,self.serial)

    def snapshot(self):
        with self._lock:state=deepcopy(self._state)
        state["logging"]=self.recorder.status()
        return state

    def _log(self,message):
        self.recorder.event("backend.message",message=message)
        with self._lock:
            self._state['events'].insert(0,{'time':time.strftime('%H:%M:%S'),'message':message})
            del self._state['events'][40:]

    def _open(self):
        self.recorder.connection_id=str(uuid.uuid4());self.recorder.control_session_id=None
        self.recorder.event("connection.attempt",transport=self.transport,channel=self.channel,serial=self.serial,host=self.host,port=self.port)
        wire=self._new_wire();wire.recorder=self.recorder
        try:
            wire.connect()
            if getattr(wire,'opened',True):wire.call(rpc.POLICY,value=int(self.automatic_test))
        except BaseException as error:
            self.recorder.trigger("connection_failure",error=str(error));wire.close();raise
        self._wire=wire;self._init_jobs.clear()
        with self._lock:self._state.update(connecting=True)
        self._poll()
        self._log(self.transport.upper()+' 接続（実機）· 自動駆動なし')

    def _poll(self):
        started=self.recorder.now()
        wire=self._wire
        values=wire.snapshot(self._flush_realtime)
        error,battery=values[0],values[1]/1000
        fault_axis=wire.call(rpc.BOARD,value=18) if error else 255
        board_mode=wire.call(rpc.BOARD,value=19)
        axes=[]
        for index in (0,1):
            fields=values[2+index*13:15+index*13]
            flags=fields[0];mode=flags&15;initialised=bool(flags&16);trial=(flags>>5)&7;stage=(flags>>24)&255
            with self._lock:old=deepcopy(self._state['axes'][index])
            phase='initialising' if mode in (2,4) else 'running' if mode in (1,3) else 'cooling' if fields[6] else 'idle'
            actual=signed(fields[3])/1000
            current=None if fields[9]==0x80000000 else signed(fields[9])/1000
            left,right=signed(fields[7])/1000,signed(fields[8])/1000
            reason={1:'片端を探索',2:'反対端を探索',3:'中立へ移動',4:'初期化完了'}.get(stage,'待機') if phase=='initialising' else '駆動中' if phase=='running' else '冷却中' if phase=='cooling' else '開始操作待ち'
            if (flags>>16)&255:
                reason={5:'センサー異常',6:'範囲異常・摩擦停止の可能性（旧仕様600°以上が必要）'}.get((flags>>16)&255,'停止理由: '+str((flags>>16)&255))
            active=mode in (1,2,3) and trial==3
            if self._cooldown:
                if index in self._active_axes and not active:self._cooldown.hold((index,))
                if active:self._active_axes.add(index)
                else:self._active_axes.discard(index)
                cool=0 if active else self._cooldown.remaining(index)
                if mode==0 and cool:phase='cooling'
            else:cool=0
            if phase=='cooling' and not (flags>>16)&255:reason='AIデバッグの冷却待ち'
            position_limit=wire.call(rpc.AXIS,index,14)/10
            old.update(init_neutral_duty=position_limit,angle_duty_limit=position_limit,continuous=bool(flags&16384),realtime=bool(flags&32768),initialised=initialised,phase=phase,actual=actual,target=signed(fields[4])/1000,duty=signed(fields[5])/10,cool=cool,low=left,high=right,allowed={'low':left+30,'high':right-30},ab_count=signed(fields[1]),spi_degrees=(fields[2]&65535)*360/65536,sensor_age_ms=fields[2]>>16,measured_current=current,current_limit=fields[10]/1000,reason=reason,run_ms=fields[11],initial_stage=stage,fw_mode=mode,fw_trial=trial,angle_error=(signed(fields[4])/1000-actual) if initialised else None,elapsed=max(0,old['seconds']-fields[11]/1000))
            axes.append(old)
        sampled=time.monotonic()
        with self._lock:
            previous=self._state.get('sampled_at',sampled)
            self._state.update(connected=True,connecting=False,resetting=False,battery=battery,error=error,fault_axis=fault_axis,board_mode=board_mode,axes=axes,sampled_at=sampled,sample_period_ms=(sampled-previous)*1000)
        self.recorder.sample(self.snapshot(),{"snapshot":list(values),"board18":fault_axis,"board19":board_mode,"axis14":[round(a["angle_duty_limit"]*10) for a in axes]},started)
        for index in tuple(self._init_jobs):
            a=axes[index]
            if a['initialised']:
                self._init_jobs.discard(index);self._log(f'M{index} 初期化・中立移動完了、範囲 {a["low"]:.1f}°〜{a["high"]:.1f}°')
            elif a['fw_mode']==4 and a['fw_trial']==1 and not a['cool']:
                if self._cooldown:
                    self._cooldown.require_ready((index,));self._begin_ai((index,))
                wire.call(rpc.RESUME,index);self._active_axes.add(index);self._log(f'M{index} 次の初期化区間を明示開始')
            elif a['fw_mode']==0:
                self._init_jobs.discard(index);self._log(f'M{index} 初期化は未完了で停止')

    def _reset_cache(self,message):
        self.recorder.event("host.cache_invalidated",reason=message,last_observed=self.snapshot(),fw_output_confirmed=False)
        if self._cooldown and self._active_axes:self._cooldown.hold(self._active_axes)
        self._active_axes.clear()
        with self._lock:
            self._realtime.clear()
            self._epochs=[e+1 for e in self._epochs];self._last_realtime=[0,0]
            self._state.update(connected=False,connecting=self._want)
            for a in self._state['axes']:
                a.update(initialised=False,duty=0,continuous=False,realtime=False,phase='idle',reason=message)
        self._init_jobs.clear();self._log(message)

    def _work(self):
        next_poll=0;retry=0
        while not self._closed.is_set():
            try:
                if self._wire and self._wire.flash_pending():
                    self._wire.emergency_stop();self._wire.close();self._wire=None
                    self._discard(CommandError('FW更新により未実行の指令を破棄しました'))
                    self._reset_cache('FW書込を優先してST-Link解放。診断のみ自動復帰')
                if not self._want:
                    if self._wire:
                        self._wire.close();self._wire=None;self._reset_cache('接続を切断')
                    time.sleep(.02);continue
                if not self._wire:
                    if time.monotonic()<retry:time.sleep(.02);continue
                    self._open();next_poll=time.monotonic()+.1
                wire=self._wire
                self._flush_realtime()
                if getattr(wire,'opened',True) and time.monotonic()-wire.last_ping>=.035:wire.call(rpc.PING)
                try:_,_,op,args,future=self._queue.get_nowait()
                except queue.Empty:pass
                else:
                    try:
                        with self.recorder.scope(args.get("_operation_id")):future.set_result(self._motion(op,args))
                    except Exception as error:future.set_exception(error)
                if self._wire and time.monotonic()>=next_poll:
                    started=time.monotonic();self._poll()
                    next_poll=max(next_poll+.1,started+.1)
                time.sleep(.005)
            except Exception as error:
                self.recorder.trigger("communication_failure",error=str(error),active_axes=sorted(self._active_axes))
                if self._wire:
                    self._wire.emergency_stop();self._wire.close();self._wire=None
                self._reset_cache(str(error));retry=time.monotonic()+1
                self._discard(error)
        if self._wire:
            self._wire.emergency_stop()
            try:self._wire.call(rpc.CLOSE)
            except Exception:pass
            self._wire.close();self._wire=None
        self._discard(CommandError('接続終了'))

    def _discard(self,error):
        with self._lock:
            self.recorder.event('command.discarded',reason=str(error),operation_ids=[a.get('_operation_id') for a in self._realtime.values()])
            self._realtime.clear();self._epochs=[e+1 for e in self._epochs]
        while True:
            try:_,_,operation,args,future=self._queue.get_nowait()
            except queue.Empty:return
            self.recorder.event('command.discarded',operation_id=args.get('_operation_id'),operation=operation,reason=str(error))
            if not future.done():future.set_exception(error)

    def _current(self,index,args):
        with self._lock:return self._want and not self._closed.is_set() and self._epochs[index]==args['epoch']

    def _defer(self,index,args):
        with self._lock:
            if self._epochs[index]==args['epoch']:self._realtime.setdefault(index,args)

    def _flush_realtime(self):
        with self._lock:
            pending=self._realtime;self._realtime={}
        token=self.recorder.enter(next(iter(pending.values()),{}).get("_operation_id"))
        try:self._send_realtime(pending)
        finally:self.recorder.leave(token)

    def _send_realtime(self,pending):
        paired=all(k in pending for k in (0,1)) and pending[0].get('pair')==pending[1].get('pair') and 'pair' in pending[0]
        if paired:
            if not all(self._current(k,pending[k]) for k in (0,1)):return
            if any(time.monotonic()-self._last_realtime[k]<.1 for k in (0,1)):
                for k in (0,1):self._defer(k,pending[k])
                return
            try:
                sent_at=time.monotonic()
                for k in (0,1):self._live_config(k,pending[k])
                if all(self._current(k,pending[k]) for k in (0,1)):
                    packed=(round(pending[0]['value']*10)&65535)|((round(pending[1]['value']*10)&65535)<<16)
                    if self._cooldown:self._begin_ai((0,1))
                    self._active_axes.update((0,1))
                    self._wire.call(rpc.ANGLE_BOTH,value=packed)
                    self._last_realtime=[sent_at]*2
                    self._log('M0/M1 目標角を同時反映')
            except CommandError as error:self._log(str(error))
            return
        for index,args in pending.items():
            _operation.set(args.get('_operation_id'))
            if not self._want:return
            if 'pair' in args or not self._current(index,args):continue
            if args['mode']!='stop' and time.monotonic()-self._last_realtime[index]<.1:
                self._defer(index,args);continue
            try:
                if args['mode']=='stop':self._wire.call(rpc.STOP_AXIS,index)
                else:
                    sent_at=time.monotonic()
                    self._live_config(index,args)
                    if not self._current(index,args):continue
                    if self._cooldown:self._begin_ai((index,))
                    self._active_axes.add(index)
                    self._wire.call(rpc.LIVE_DUTY if args['mode']=='manual' else rpc.LIVE_ANGLE,index,
                                    round(args['value']*(10 if args['mode']=='manual' else 1000)))
                    self._last_realtime[index]=sent_at
                self._log(f'M{index} リアルタイム {args["mode"]} {args.get("value",0):g}')
            except CommandError as error:self._log(f'M{index} {error}')

    def _begin_ai(self,indices):
        for index in indices:
            if index not in self._active_axes:
                self._cooldown.hold((index,),33) # Retain the full run/stop interval if the process disappears.
                self._run_until[index]=self._cooldown.clock()+3

    def _check_ai_live(self,indices):
        for index in indices:
            if index in self._active_axes:
                if self._cooldown.clock()>=self._run_until[index]:
                    raise CommandError('AI drive interval ended; wait for cooldown')
            else:self._cooldown.require_ready((index,))

    def _set_angle_limit(self,index,value):
        value=angle_duty_limit(value);packed=round(value*10)
        if self._wire.call(rpc.ANGLE_CONFIG,index,packed)!=packed:raise CommandError('Duty上限の応答が一致しません')

    def _live_config(self,index,args):
        if self._cooldown:self._check_ai_live((index,))
        if args.get('mode')=='angle' and 'duty_limit' in args:self._set_angle_limit(index,args['duty_limit'])
        self._wire.call(rpc.LIVE_CONFIG,index,((3000 if self.automatic_test else 0)<<16)|round(args['current']*1000))

    def _submit_pair(self,args):
        values=args.get('values');currents=args.get('currents',[DEFAULT_CURRENT_A,DEFAULT_CURRENT_A])
        limits=args.get('duty_limits')
        if limits is not None:
            if not isinstance(limits,list) or len(limits)!=2:raise CommandError('duty_limits requires two values')
            limits=[angle_duty_limit(v) for v in limits]
        if not isinstance(values,list) or len(values)!=2 or not isinstance(currents,list) or len(currents)!=2:
            raise CommandError('values/currentsはM0/M1の2要素です')
        state=self.snapshot()
        if not state['connected']:raise CommandError('未接続です')
        if state.get('error'):raise CommandError('異常状態を保持中です。MCUリセットで復帰してください')
        for k,a in enumerate(state['axes']):
            if not finite(values[k]) or not finite(currents[k]) or not 0<currents[k]<=MAX_CURRENT_A:raise CommandError('目標・電流上限が不正です')
            if not a['initialised'] or a['cool']>0 or a['phase']=='initialising' or (a['phase']=='running' and a['mode']!='angle'):raise CommandError('両軸の初期化と冷却完了・Duty停止が必要です')
            rounded=round(values[k]*10)/10
            if not a['allowed']['low']<=rounded<=a['allowed']['high']:raise CommandError(f'M{k}の指定可能範囲外です')
        with self._lock:
            self._pair_seq+=1
            for k in (0,1):
                self._epochs[k]+=1
                self._realtime[k]={'mode':'angle','value':values[k],'current':currents[k],'pair':self._pair_seq,'epoch':self._epochs[k],'_operation_id':args.get('_operation_id')}
                if limits is not None:self._realtime[k]['duty_limit']=limits[k]
                self._state['axes'][k]['mode']='angle'
        return self.snapshot()

    def _submit_realtime(self,args,stop=False):
        index=args.get('axis');mode='stop' if stop else args.get('mode')
        if type(index) is not int or index not in (0,1) or mode not in ('manual','angle','stop'):
            raise CommandError('軸・モードが不正です')
        state=self.snapshot();axis=state['axes'][index]
        if not state['connected']:raise CommandError('未接続です')
        value=args.get('value',0);current=args.get('current',DEFAULT_CURRENT_A)
        if mode=='manual' and value==0:mode='stop'
        if mode!='stop':
            if state.get('error'):raise CommandError('異常状態を保持中です。MCUリセットで復帰してください')
            if not finite(value) or not finite(current) or not 0<current<=MAX_CURRENT_A:raise CommandError('値・電流上限を確認してください')
            if axis['cool']>0 or axis['phase']=='initialising':raise CommandError('初期化・冷却中です')
            if mode=='manual' and not -80<=value<=80:raise CommandError('Dutyは±80%以内です')
            if mode=='angle' and (not axis['initialised'] or not axis['allowed']['low']<=value<=axis['allowed']['high']):raise CommandError('角度初期化と指令範囲を確認してください')
        limit=angle_duty_limit(args['duty_limit']) if mode=='angle' and 'duty_limit' in args else None
        with self._lock:
            self._epochs[index]+=1
            if index in self._realtime:self.recorder.event('command.coalesced',operation_id=self._realtime[index].get('_operation_id'),replaced_by=args.get('_operation_id'),axis=index)
            self._realtime[index]={'mode':mode,'value':value,'current':current,'epoch':self._epochs[index],'_operation_id':args.get('_operation_id')}
            if limit is not None:self._realtime[index]['duty_limit']=limit
        if mode=='stop':self._init_jobs.discard(index)
        return self.snapshot()

    def _motion(self,operation,args):
        wire=self._wire;index=args.get('axis')
        if operation=='reset':
            self._discard(CommandError('MCUリセットで保留中の指令を破棄'))
            wire.call(rpc.RESET)
            wire.close();self._wire=None
            self._reset_cache('MCUリセットを要求しました。再接続後は角度の再初期化が必要です')
            with self._lock:self._state.update(resetting=True,connecting=True)
            return self.snapshot()
        if operation!='stop' and self.snapshot().get('error'):
            raise CommandError('異常状態を保持中です。MCUリセットで復帰してください')
        if operation not in ('initialize_both','stop') and (type(index) is not int or index not in (0,1)):
            raise CommandError('axisは0または1です')
        if operation=='angle_limit':
            self._set_angle_limit(index,args.get('duty_limit'));self._poll();return self.snapshot()
        if self._cooldown and operation!='stop':
            self._cooldown.require_ready((0,1) if operation=='initialize_both' else (index,))
        if operation=='initialize_both':
            configs=args.get('configs',[{},{}])
            if not isinstance(configs,list) or len(configs)!=2:raise CommandError('configsはM0/M1の2要素です')
            configs=[initialization_config(config) for config in configs]
            for k,config in enumerate(configs):
                packed=rpc.pack_init_config(config)
                if wire.call(rpc.INIT_CONFIG,k,packed)!=packed:raise CommandError('初期化設定の応答が一致しません')
            if self._cooldown:self._begin_ai((0,1))
            self._active_axes.update((0,1))
            wire.call(rpc.INIT_BOTH);self._init_jobs.update((0,1))
            with self._lock:
                for a in self._state['axes']:a['mode']='angle'
        elif operation=='stop':
            if self._cooldown:self._cooldown.hold(self._active_axes if index is None else ((index,) if index in self._active_axes else ()))
            if index is not None and (type(index) is not int or index not in (0,1)):raise CommandError('axisは0または1です')
            if index is None:
                wire.call(rpc.STOP_ALL);self._init_jobs.clear();wire.call(rpc.OPEN,value=wire.nonce)
            else:wire.call(rpc.STOP_AXIS,index);self._init_jobs.discard(index)
        else:
            if type(index) is not int or index not in (0,1):raise CommandError('axisは0または1です')
            if operation=='initialize':
                config=initialization_config(args)
                packed=rpc.pack_init_config(config)
                if wire.call(rpc.INIT_CONFIG,index,packed)!=packed:raise CommandError('初期化設定の応答が一致しません')
                if self._cooldown:self._begin_ai((index,))
                self._active_axes.add(index)
                wire.call(rpc.INIT,index);self._init_jobs.add(index)
                with self._lock:self._state['axes'][index]['mode']='angle'
            else:
                value=args.get('value');current=args.get('current',DEFAULT_CURRENT_A);seconds=args.get('seconds',3)
                if not finite(value) or not finite(current) or not 0<current<=MAX_CURRENT_A or not finite(seconds) or not .1<=seconds<=3:
                    raise CommandError('値・2 A以下・0.1〜3秒を確認してください')
                if operation=='duty' and not 0<abs(value)<=80:raise CommandError('Dutyは0以外の−80〜+80%です')
                if operation=='angle':
                    axis=self.snapshot()['axes'][index]
                    if not axis['initialised']:raise CommandError('角度初期化を完了してください')
                    if not axis['allowed']['low']<=value<=axis['allowed']['high']:raise CommandError('機械端から30°内側の範囲外です')
                if operation=='angle' and 'duty_limit' in args:self._set_angle_limit(index,args['duty_limit'])
                wire.call(rpc.CONFIG,index,(round(seconds*1000)<<16)|round(current*1000))
                if self._cooldown:self._begin_ai((index,))
                self._active_axes.add(index)
                wire.call(rpc.DUTY if operation=='duty' else rpc.ANGLE,index,round(value*10 if operation=='duty' else value*1000))
                with self._lock:self._state['axes'][index].update(mode='manual' if operation=='duty' else 'angle',seconds=seconds,requested_duty=value if operation=='duty' else self._state['axes'][index]['requested_duty'])
        self._poll();self._log(f'M{index if index is not None else "0/1"} {operation} を実行')
        return self.snapshot()

    def execute(self,operation,args=None):
        if operation in ("status","info","wait"):return self._execute(operation,args)
        args=dict(args or {});identity=self.recorder.operation(operation,args);args["_operation_id"]=identity
        with self.recorder.scope(identity):
            if operation in ("stop","realtime_stop"):self.recorder.event("motion.stop_requested",arguments=args)
            if operation=="reset":self.recorder.event("reset.requested",last_observed=self.snapshot())
            try:
                result=self._execute(operation,args)
                self.recorder.event("command.accepted",operation=operation,completion="host_queued" if operation.startswith("realtime") else "completed")
                return result
            except Exception as error:
                self.recorder.event("command.rejected",operation=operation,error=str(error));self.recorder.trigger("command_rejected",operation=operation,error=str(error));raise

    def _execute(self,operation,args=None):
        args=args or {}
        if operation in ('realtime','realtime_stop'):return self._submit_realtime(args,operation=='realtime_stop')
        if operation=='realtime_both':return self._submit_pair(args)
        if operation=='status':return self.snapshot()
        if operation=='wait':
            seconds=args.get('seconds',1)
            if not finite(seconds) or not 0<=seconds<=300:raise CommandError('waitは0〜300秒です')
            self._closed.wait(seconds)
            return self.snapshot()
        if operation=='info':return {**self._info,'transport':self.transport,'connected':self.snapshot()['connected']}
        if operation=='connect':
            if self._closed.is_set():raise CommandError('終了したセッションです')
            self._want=True
            with self._lock:self._state['connecting']=True
            if not self._thread:
                self._thread=threading.Thread(target=self._work,daemon=True,name='dual-debug-io');self._thread.start()
            end=time.monotonic()+10
            while time.monotonic()<end:
                state=self.snapshot()
                if state['connected']:return state
                if self._closed.wait(.02):break
            raise CommandError(self.snapshot()['events'][0]['message'] if self.snapshot()['events'] else '接続タイムアウト')
        if operation=='disconnect':
            self._want=False
            with self._lock:
                self._realtime.clear();self._epochs=[e+1 for e in self._epochs]
            if self._wire:self._wire.emergency_stop()
            end=time.monotonic()+2
            while self._wire and time.monotonic()<end:time.sleep(.01)
            self._discard(CommandError('切断'));self._reset_cache('接続を切断');return self.snapshot()
        if operation=='mode':
            index=args.get('axis');mode=args.get('mode')
            if type(index) is not int or index not in (0,1) or mode not in ('manual','angle'):raise CommandError('軸・モードが不正です')
            with self._lock:
                if self._state['axes'][index]['phase'] in ('running','initialising'):raise CommandError('停止してからモードを変更してください')
                self._state['axes'][index]['mode']=mode
            return self.snapshot()
        if operation=='route':
            if self._want:raise CommandError('切断してから経路を変更してください')
            from .transports import detect
            auto=bool(args.get('auto',False));route=args.get('route',self.transport.upper())
            if auto:
                result=detect();route=result['selected'].upper()
                if result['adapters']:self.channel=result['adapters'][0]['channel']
            if route not in ('CAN','RTT'):raise CommandError('routeはCAN/RTTです')
            self.transport=route.lower()
            with self._lock:self._state.update(route=route,auto=auto)
            return self.snapshot()
        if operation not in ('duty','angle','initialize','initialize_both','stop','reset','angle_limit'):raise CommandError('実機では未対応の操作: '+operation)
        if operation in ('stop','initialize','initialize_both','reset','angle_limit'):
            if operation=='angle_limit':angle_duty_limit(args.get('duty_limit'))
            with self._lock:
                if args.get('axis') is None:
                    self._realtime.clear();self._epochs=[e+1 for e in self._epochs]
                else:
                    self._realtime.pop(args['axis'],None);self._epochs[args['axis']]+=1
        if not self.snapshot()['connected']:raise CommandError('先にconnectを実行してください')
        if operation=='stop' and args.get('axis') is None and self._wire:
            if self._cooldown:self._cooldown.hold(self._active_axes)
            self._active_axes.clear()
            self._wire.emergency_stop();self._init_jobs.clear();self._discard(CommandError('両軸停止'))
            self._log('両軸停止要求を専用経路へ送信')
            with self._lock:
                for a in self._state['axes']:
                    cool=self._cooldown.remaining(a['id']) if self._cooldown else 0
                    a.update(duty=0,continuous=False,realtime=False,initialised=False,phase='cooling' if cool else 'idle',cool=cool,reason='停止要求送信済み')
            return self.snapshot()
        future=Future();self._number+=1
        self._queue.put((0 if operation in ('stop','reset') else 10,self._number,operation,args,future))
        return future.result(timeout=4)

    def close(self):
        self._want=False;self._closed.set()
        if self._wire:self._wire.emergency_stop()
        if self._thread:self._thread.join(3)
        self._reset_cache('終了・無出力')
        if self._owns_recorder:self.recorder.close()


def LiveBackend(transport='rtt', **kwargs):
    """公開入口は新CAN/限定RTTを使う。旧内部制御の回帰試験だけwire_factoryを注入する。"""
    if kwargs.get('wire_factory') is not None:
        return LegacyLiveBackend(transport,**kwargs)
    if transport=='rtt':
        from .rtt_readonly import ReadOnlyBackend
        return ReadOnlyBackend(transport,**kwargs)
    from .atlas_live import AtlasBackend
    return AtlasBackend(transport,**kwargs)
