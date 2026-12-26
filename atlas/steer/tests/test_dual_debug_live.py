"""実機バックエンドのスレッド・軸独立・初期化再開・書込優先を偽RPCで検証する。"""
from pathlib import Path
import sys,time,unittest
import _tool_paths
from dual_debug.live import LiveBackend
from dual_debug import rpc
from dual_debug.model import CommandError


class FakeWire:
    snapshot=rpc.RpcWire.snapshot
    def __init__(self):
        self.last_ping=time.monotonic();self.calls=[];self.writing=False;self.closed=False
        self.axes=[dict(mode=0,initialised=False,stage=0,value=0,angle_limit=200) for _ in (0,1)]
    def connect(self):
        if self.writing:raise CommandError('FW writing')
        self.closed=False;self.last_ping=time.monotonic()
    def call(self,op,axis=0,value=0):
        self.calls.append((op,axis,value));a=self.axes[axis]
        if op in (rpc.PING,rpc.OPEN):self.last_ping=time.monotonic();return 0
        if op==rpc.BOARD:return {1:0,5:24900}.get(value,0)
        if op==rpc.ANGLE_CONFIG:a['angle_limit']=value;return value
        if op==rpc.INIT_CONFIG:a['angle_limit']=(value>>19)&1023;return value
        if op==rpc.AXIS:
            flags=a['mode']|(int(a['initialised'])<<4)|(1<<5)|(a['stage']<<24)
            return {0:flags,1:1234,2:1000,3:0,4:a['value'] if a['mode']==3 else 0,5:a['value'] if a['mode']==1 else 0,6:0,7:(-500000)&0xffffffff,8:500000,9:0x80000000,10:500,11:3000,12:0,14:a['angle_limit']}[value]
        if op in (rpc.DUTY,rpc.LIVE_DUTY):a['mode']=1;a['value']=value
        if op in (rpc.ANGLE,rpc.LIVE_ANGLE):a['mode']=3;a['value']=value
        if op==rpc.INIT:a.update(mode=4,stage=2,initialised=False)
        if op==rpc.RESUME:a.update(mode=0,stage=4,initialised=True)
        if op==rpc.STOP_AXIS:a['mode']=0
        if op==rpc.INIT_BOTH:
            for a in self.axes:a.update(mode=4,stage=2,initialised=False)
        if op==rpc.ANGLE_BOTH:
            for k,a in enumerate(self.axes):
                v=(value>>(k*16))&65535
                a.update(mode=3,value=(v-65536 if v&32768 else v)*100)
        return 0
    def flash_pending(self):return self.writing
    def emergency_stop(self):
        for a in self.axes:a.update(mode=0,initialised=False,value=0)
    def close(self):self.closed=True


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.wire=FakeWire();self.backend=LiveBackend(wire_factory=lambda:self.wire)
        self.backend.execute('connect')
    def tearDown(self):self.backend.close()
    def test_initialisation_sends_current_and_duties_before_start(self):
        config={'search_duty':10,'neutral_duty':5,'current':2.0}
        self.backend.execute('initialize',{'axis':0,**config})
        packed=rpc.pack_init_config(config)
        self.assertEqual(packed,2000|(100<<11)|(50<<19))
        self.assertLess(self.wire.calls.index((rpc.INIT_CONFIG,0,packed)),self.wire.calls.index((rpc.INIT,0,0)))

    def test_shared_limit_configuration_never_starts_motion(self):
        self.backend.execute('angle_limit',{'axis':0,'duty_limit':5})
        self.assertIn((rpc.ANGLE_CONFIG,0,50),self.wire.calls)
        self.assertEqual(self.backend.snapshot()['axes'][0]['angle_duty_limit'],5)
        self.assertEqual(self.wire.axes[0]['mode'],0)
        for value in (0,80.1,float('nan')):
            with self.assertRaises(CommandError):self.backend.execute('angle_limit',{'axis':0,'duty_limit':value})

    def test_initialisation_does_not_start_on_wrong_configuration_echo(self):
        original=self.wire.call
        self.wire.call=lambda op,axis=0,value=0: 0 if op==rpc.INIT_CONFIG else original(op,axis,value)
        with self.assertRaises(CommandError):self.backend.execute('initialize',{'axis':0})
        self.assertFalse(any(op==rpc.INIT for op,_,_ in self.wire.calls))

    def test_both_initialisation_validates_all_settings_before_sending(self):
        before=list(self.wire.calls)
        with self.assertRaises(CommandError):
            self.backend.execute('initialize_both',{'configs':[{'current':.25},{'search_duty':21}]})
        self.assertFalse(any(op in (rpc.INIT_CONFIG,rpc.INIT_BOTH) for op,_,_ in self.wire.calls[len(before):]))
        configs=[{'search_duty':10,'neutral_duty':5,'current':.25},{'search_duty':18,'neutral_duty':12,'current':.75}]
        self.backend.execute('initialize_both',{'configs':configs})
        start=self.wire.calls.index((rpc.INIT_BOTH,0,0))
        for k,config in enumerate(configs):
            self.assertLess(self.wire.calls.index((rpc.INIT_CONFIG,k,rpc.pack_init_config(config))),start)
    def test_two_axes_commands_and_individual_stop(self):
        self.assertIn((rpc.POLICY,0,0),self.wire.calls)
        self.backend.execute('duty',{'axis':0,'value':15,'seconds':.2})
        self.backend.execute('duty',{'axis':1,'value':-15})
        self.backend.execute('stop',{'axis':0})
        state=self.backend.execute('status')
        self.assertEqual(state['axes'][0]['duty'],0)
        self.assertEqual(state['axes'][1]['phase'],'running')
        self.assertIn((rpc.CONFIG,0,(200<<16)|1000),self.wire.calls)

    def test_two_amp_timed_and_live_limits(self):
        self.backend.execute('duty',{'axis':0,'value':10,'current':2.0,'seconds':.2})
        self.assertIn((rpc.CONFIG,0,(200<<16)|2000),self.wire.calls)
        self.backend.execute('realtime',{'axis':0,'mode':'manual','value':10,'current':2.0})
        end=time.monotonic()+1
        while (rpc.LIVE_CONFIG,0,2000) not in self.wire.calls and time.monotonic()<end:time.sleep(.01)
        self.assertIn((rpc.LIVE_CONFIG,0,2000),self.wire.calls)
        with self.assertRaises(CommandError):
            self.backend.execute('realtime',{'axis':0,'mode':'manual','value':10,'current':2.001})
        with self.assertRaises(CommandError):
            self.backend.execute('duty',{'axis':0,'value':10,'current':2.001,'seconds':.2})
    def test_initialise_issues_explicit_resume_and_enforces_margin(self):
        self.backend.execute('initialize',{'axis':0})
        end=time.monotonic()+1
        while not self.backend.snapshot()['axes'][0]['initialised'] and time.monotonic()<end:time.sleep(.02)
        self.assertTrue(self.backend.snapshot()['axes'][0]['initialised'])
        self.assertTrue(any(x[0]==rpc.RESUME for x in self.wire.calls))
        with self.assertRaises(CommandError):self.backend.execute('angle',{'axis':0,'value':471})
        self.backend.execute('angle',{'axis':0,'value':90})
        self.assertIn((rpc.ANGLE,0,90000),self.wire.calls)
    def test_write_priority_releases_and_reconnects_without_motion(self):
        self.backend.execute('duty',{'axis':0,'value':15})
        self.wire.writing=True;end=time.monotonic()+1
        while not self.wire.closed and time.monotonic()<end:time.sleep(.02)
        self.assertTrue(self.wire.closed)
        self.assertFalse(self.backend.snapshot()['connected'])
        self.wire.writing=False;end=time.monotonic()+2
        while not self.backend.snapshot()['connected'] and time.monotonic()<end:time.sleep(.02)
        self.assertTrue(self.backend.snapshot()['connected'])
        self.assertEqual(self.backend.snapshot()['axes'][0]['duty'],0)
        self.assertEqual(sum(x[0]==rpc.DUTY for x in self.wire.calls),1)
        self.assertGreaterEqual(sum(x==(rpc.POLICY,0,0) for x in self.wire.calls),2)

    def test_automatic_test_policy_is_explicit(self):
        wire=FakeWire();backend=LiveBackend(wire_factory=lambda:wire,automatic_test=True)
        try:
            backend.execute('connect')
            self.assertIn((rpc.POLICY,0,1),wire.calls)
            self.assertTrue(backend.snapshot()['automatic_test'])
        finally:backend.close()

    def test_realtime_coalesces_latest_and_zero_stops(self):
        with self.backend._lock:
            for value in range(1,36):self.backend.execute('realtime',{'axis':0,'mode':'manual','value':value,'current':.5})
        end=time.monotonic()+1
        while not any(op==rpc.LIVE_DUTY for op,_,_ in self.wire.calls) and time.monotonic()<end:time.sleep(.01)
        commands=[value for op,_,value in self.wire.calls if op==rpc.LIVE_DUTY]
        self.assertEqual(commands,[350])
        self.assertIn((rpc.LIVE_CONFIG,0,500),self.wire.calls)
        self.backend.execute('realtime',{'axis':0,'mode':'manual','value':0})
        end=time.monotonic()+1
        while self.wire.axes[0]['mode']!=0 and time.monotonic()<end:time.sleep(.01)
        self.assertEqual(self.wire.axes[0]['mode'],0)

    def test_pending_realtime_is_discarded_for_update(self):
        with self.backend._lock:
            self.backend.execute('realtime',{'axis':0,'mode':'manual','value':15})
            self.backend._discard(CommandError('FW更新'))
        time.sleep(.05)
        self.assertFalse(any(op==rpc.LIVE_DUTY for op,_,_ in self.wire.calls))

    def test_simultaneous_initialise_and_angle(self):
        self.backend.execute('initialize_both')
        end=time.monotonic()+1
        while not all(a['initialised'] for a in self.backend.snapshot()['axes']) and time.monotonic()<end:time.sleep(.01)
        self.assertTrue(all(a['initialised'] for a in self.backend.snapshot()['axes']))
        self.backend.execute('realtime_both',{'values':[15,-30],'currents':[.4,.5]})
        end=time.monotonic()+1
        while not any(op==rpc.ANGLE_BOTH for op,_,_ in self.wire.calls) and time.monotonic()<end:time.sleep(.01)
        self.assertIn((rpc.ANGLE_BOTH,0,150|((-300&65535)<<16)),self.wire.calls)
        self.assertEqual([a['value'] for a in self.wire.axes],[15000,-30000])

    def test_state_poll_runs_at_10_hz(self):
        samples=[];end=time.monotonic()+.65;previous=0
        while time.monotonic()<end:
            stamp=self.backend.snapshot().get('sampled_at',0)
            if stamp!=previous:samples.append(stamp);previous=stamp
            time.sleep(.005)
        periods=[b-a for a,b in zip(samples,samples[1:])]
        self.assertGreaterEqual(len(periods),5)
        self.assertTrue(all(.07<p<.16 for p in periods),periods)

    def test_stop_cancels_pending_paired_targets(self):
        self.backend.execute('initialize_both')
        end=time.monotonic()+1
        while not all(a['initialised'] for a in self.backend.snapshot()['axes']) and time.monotonic()<end:time.sleep(.01)
        with self.backend._lock:
            self.backend.execute('realtime_both',{'values':[15,-30]})
            self.backend.execute('realtime_stop',{'axis':0})
        time.sleep(.08)
        self.assertFalse(any(op==rpc.ANGLE_BOTH for op,_,_ in self.wire.calls))

if __name__=='__main__':unittest.main()
