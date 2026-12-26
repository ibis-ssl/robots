"""冷却を挟む往復の合成データでLUT、機械中立、区間除外と比較を検証する。"""
import sys,math,unittest,threading
from unittest.mock import Mock,patch
import tempfile,json
from pathlib import Path
import _tool_paths
from dual_v4 import fit_candidate,Recorder,SAMPLE,Client,pack_settings,unpack_settings,HARDWARE
from segmented_calibration import fit_indices,compare_candidate
from test_dual_v4 import settings


def samples():
    rows=[];at=0;cpr=387286
    for phase,positions in ((6,range(2501)),(7,range(2500,-1,-1))):
        for i in positions:
            count=round(i*cpr/1000)
            angle=-count*math.tau/cpr
            raw=round(angle*65536/math.tau+600*math.sin(angle))&65535
            if i==1500:
                for j in range(3000):
                    rows.append((at,count,raw,phase|128,at,0));at+=10
            rows.append((at,count,raw,phase,at,0));at+=1
    rows.append((at,rows[-1][1],rows[-1][2],8,at,0))
    return rows

class SegmentedTests(unittest.TestCase):
    def test_cooling_and_startup_excluded_but_angle_continuity_retained(self):
        data=samples();s=settings();indices=fit_indices(data,s['axis'][0])
        self.assertTrue(indices)
        self.assertTrue(all(data[i][3] in (6,7) for i in indices))
        for i in indices:
            self.assertFalse(any(data[j][3]&128 for j in range(max(0,i-99),i)))
        result=dict(state=8,axis=0,segmented=1,first=0,second=round(2.5*387286),neutral_raw=20000,neutral_count=round(1.25*387286)-5000)
        fitted=fit_candidate(data,s,result,0)
        quality=compare_candidate(data,s,fitted,0)
        self.assertEqual(fitted['axis'][1],s['axis'][1])
        self.assertTrue(quality['improved'])
        self.assertLess(quality['after']['rms_deg'],quality['before']['rms_deg']*.2)
        self.assertGreaterEqual(quality['after']['common_bins'],192)
        self.assertLess(abs(fitted['axis'][0]['counts_per_turn']-387286),1000)
        self.assertTrue(fitted['axis'][0]['range_measured'])

    def test_gap_or_spi_error_rejects_fit(self):
        for kind in ('gap','spi'):
            data=samples();row=list(data[300]);row[0]+=101 if kind=='gap' else 0;row[5]=int(kind=='spi');data[300]=tuple(row)
            result=dict(state=8,axis=0,segmented=1,first=0,second=900000,neutral_raw=0,neutral_count=450000)
            with self.assertRaises(ValueError):fit_candidate(data,settings(),result,0)

    def test_cooling_alone_cannot_supply_angle_coverage(self):
        data=[(x[0],x[1],x[2],x[3]|128,x[4],x[5]) for x in samples()]
        with self.assertRaises(ValueError):fit_indices(data,settings()['axis'][0])

class RecorderTests(unittest.TestCase):
    def run_stream(self,frames):
        r=object.__new__(Recorder);r.axis=1;r.stopped=threading.Event();r.completed=threading.Event();r.samples=[];r.error=None
        queued=[b''.join(frames)]
        def receive(n):
            if queued:return queued.pop()
            r.stopped.set();return b''
        r.socket=Mock();r.socket.recv.side_effect=receive;r._run();return r

    def frame(self,phase,seq):
        return SAMPLE.pack(b'D4S3',1,phase,0,seq,seq+10,100,123,0,0,0)

    def test_pause_flag_and_terminal_frame(self):
        r=self.run_stream([self.frame(0x86,0),self.frame(8,1)])
        self.assertIsNone(r.error);self.assertTrue(r.completed.is_set());self.assertEqual(r.samples[0][3],0x86)

    def test_missing_frame_rejected_before_completion(self):
        r=self.run_stream([self.frame(6,0),self.frame(8,2)])
        self.assertIsInstance(r.error,ValueError);self.assertFalse(r.completed.is_set())

class MeasurementTests(unittest.TestCase):
    def test_stop_failure_still_closes_client_and_probe(self):
        import measure_segmented_lut as m
        c=Mock();c.info={};c.stop.side_effect=OSError('disconnect');probe=Mock();probe.start.return_value=True
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/'capture'
            with patch.object(m,'Client',return_value=c),patch.object(m,'DebugProbe',return_value=probe),patch.object(m,'flash_pending',return_value=False),patch.object(m.time,'sleep'),patch.object(m.subprocess,'check_output',return_value='test'):
                with self.assertRaises(ValueError):m.measure(0,'test',output,{})
            saved=json.loads((output/'verification.json').read_text())
            self.assertEqual(saved['status'],'aborted');self.assertEqual(saved['stop_error'],'disconnect')
        c.close.assert_called_once();probe.close.assert_called_once()

    def test_reference_checks_wrapped_raw_and_width(self):
        from measure_segmented_lut import verify_reference
        s=settings();cal=dict(state=3,first=0,second=1000000,pause_reason=3)
        row=dict(axis=[dict(raw=65530),dict(raw=0)])
        reference=dict(settings=s,stops=[dict(calibration=cal,snapshot=dict(axis=[dict(raw=10),dict(raw=0)]))])
        verify_reference(0,cal,row,reference,s)
        with self.assertRaises(ValueError):verify_reference(0,dict(cal,state=3,second=900000),row,reference,s)
        row['axis'][0]['raw']=10000
        with self.assertRaises(ValueError):verify_reference(0,cal,row,reference,s)
        verify_reference(0,cal,row,reference,s,reanchor=True)
        with self.assertRaises(ValueError):verify_reference(0,dict(cal,second=900000),row,reference,s,reanchor=True)

class ApplyTests(unittest.TestCase):
    def client(self):
        c=object.__new__(Client);c.info=dict(uid=[1,2,3]);c.request=Mock();c.stop=Mock()
        saved=[pack_settings(settings())]
        c.read_settings=lambda:saved[0]
        c.write_settings=lambda raw,axis:saved.__setitem__(0,raw)
        return c

    def candidate(self):
        s=settings();s['axis'][0].update(calibrated=1,range_measured=1,counts_per_turn=389000.)
        s['axis'][1]['current_limit']=.5;s['can_offset']=0
        return dict(uid=[1,2,3],hardware=HARDWARE,version=3,axis_id=0,settings=s)

    def test_apply_backs_up_and_preserves_other_axis_board(self):
        c=self.client();original=c.backup(0)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'backup.json'
            write=c.write_settings
            def checked(raw,axis):
                self.assertEqual(json.loads(path.read_text())['settings'],original['settings']);write(raw,axis)
            c.write_settings=checked
            before,after=c.apply_calibration(self.candidate(),0,path)
        self.assertEqual(after['axis'][1],before['settings']['axis'][1])
        self.assertEqual(after['can_offset'],16);self.assertEqual(after['axis'][0]['counts_per_turn'],389000)
        c.stop.assert_called_once();self.assertIn(13,[x.args[0] for x in c.request.call_args_list])

    def test_failed_upload_stops_without_flash_save(self):
        c=self.client();c.write_settings=Mock(side_effect=RuntimeError('upload'))
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(RuntimeError):c.apply_calibration(self.candidate(),0,Path(folder)/'before.json')
        c.stop.assert_called_once();c.request.assert_not_called()

if __name__=='__main__'   :unittest.main()
