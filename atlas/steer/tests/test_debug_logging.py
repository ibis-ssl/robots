"""永続記録の異常窓、通信相関、障害隔離、破損末尾と独立解析を検証する。"""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import _tool_paths
from dual_debug.recorder import SessionRecorder
from dual_debug.log_analysis import load,analyze,export_bundle
from dual_debug import rpc
from test_dual_debug_rpc import FakeBus


def wait_for(predicate):
    end=time.monotonic()+4
    while not predicate():
        if time.monotonic()>end:raise AssertionError('writer timeout')
        time.sleep(.01)


class LoggingTests(unittest.TestCase):
    def test_fault_raw_windows_and_offline_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            ticks=[0];r=SessionRecorder(tmp,clock=lambda:ticks[0])
            r.wire('can','rx',b'pre');ticks[0]=1_000_000_000;r.trigger('fw_fault',code=1,axis=1)
            ticks[0]=2_000_000_000;r.wire('can','rx',b'post')
            ticks[0]=20_000_000_000;r.wire('can','rx',b'outside');ticks[0]=40_000_000_000;r.event('fault.cleared')
            r.close();files=load(r.path);summary,rows=analyze(files)
            self.assertFalse(summary['unclean_shutdown']);self.assertFalse(summary['hash_errors'])
            self.assertEqual([x['payload'] for x in rows if x['type']=='wire.packet'],[b'pre'.hex(),b'post'.hex()])
            archive=export_bundle(r.path,Path(tmp)/'offline.zip');self.assertEqual(analyze(load(archive))[0]['samples'],0)

    def test_rpc_retry_correlation_and_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=SessionRecorder(tmp);w=rpc.CanWire('unused');w.bus=FakeBus(fail=True);w.recorder=r
            operation=r.operation('duty',{'axis':1,'value':15})
            with r.scope(operation):
                with self.assertRaises(rpc.RemoteError):w.call(rpc.DUTY,1,150)
            r.close();_,rows=analyze(load(r.path));raw=[x for x in rows if x['type']=='wire.packet']
            tx=[x for x in raw if x['direction']=='tx'];self.assertEqual(len(tx),2)
            self.assertEqual(tx[0]['payload'],tx[1]['payload']);self.assertEqual(tx[0]['rpc_id'],tx[1]['rpc_id'])
            self.assertTrue(all(x['operation_id']==operation for x in raw));self.assertTrue(any(x['type']=='rpc.failed' for x in rows))

    def test_disk_failure_never_raises_in_caller(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocked=Path(tmp)/'file';blocked.write_text('blocked')
            r=SessionRecorder(blocked);start=time.monotonic()
            for _ in range(50):r.wire('rtt','rx',b'x')
            self.assertLess(time.monotonic()-start,.2)
            wait_for(lambda:r.status()['state']=='error');r.close()
            self.assertIn('Error',r.status()['error'])

    def test_priority_and_loss_are_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(SessionRecorder,'_startup',side_effect=OSError('disk full')):
                r=SessionRecorder(tmp,queue_bytes=12000)
                for _ in range(100):r.wire('can','rx',b'x'*500)
                r.event('critical.test')
                self.assertGreater(r.status()['lost'],0)
                with r._lock:self.assertTrue(any(x[1]['type']=='critical.test' for x in r._queues[0]))
                self.assertLessEqual(r.status()['backlog_bytes'],12000);r.close()

    def test_partial_tail_and_unclean_shutdown(self):
        files={'manifest.json':b'{}','events-0001.jsonl':b'{"seq":1,"type":"session.start"}\n{"seq":'}
        summary,_=analyze(files);self.assertTrue(summary['unclean_shutdown']);self.assertEqual(summary['partial_or_invalid_lines'],1)

    def test_rotation_hashes_and_live_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=SessionRecorder(tmp,rotate_bytes=1000)
            for n in range(20):r.event('test',number=n)
            exported=r.export(Path(tmp)/'live.zip').result(5)
            exported_summary=analyze(load(exported))[0]
            self.assertFalse(exported_summary['hash_errors']);self.assertTrue(exported_summary['live_snapshot']);self.assertFalse(exported_summary['unclean_shutdown'])
            r.close();self.assertGreater(len(list(r.path.glob('events-*.jsonl'))),1)
            self.assertFalse(analyze(load(r.path))[0]['hash_errors'])

    def test_raw_ring_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=SessionRecorder(tmp,ring_bytes=2000)
            for _ in range(20):r.wire('can','rx',b'x'*200)
            wait_for(lambda:r.status()['backlog_bytes']==0)
            self.assertLessEqual(r._ring_size,2000);r.trigger('manual_capture');r.close()
            summary,_=analyze(load(r.path));self.assertEqual(len(summary['incidents']),1)

    def test_zip_detects_tampered_report(self):
        files={'manifest.json':b'{}','report.html':b'changed','checksums.json':b'{"report.html":"incorrect"}'}
        self.assertIn('report.html',analyze(files)[0]['hash_errors'])

    def test_manifest_missing_file_is_not_valid_integrity(self):
        files={'manifest.json':json.dumps({'closed':True,'files':[{'path':'state-0001.jsonl','sha256':'missing'}]}).encode(),
               'events-0001.jsonl':b'{"seq":1,"type":"session.end"}\n'}
        summary,_=analyze(files)
        self.assertIn('state-0001.jsonl',summary['hash_errors'])
        self.assertEqual(summary['missing_files'],['state-0001.jsonl'])

    def test_end_record_before_manifest_close_is_unclean(self):
        files={'manifest.json':b'{"closed":false}','events-0001.jsonl':b'{"seq":1,"type":"session.end"}\n'}
        summary,_=analyze(files)
        self.assertTrue(summary['session_end_recorded']);self.assertTrue(summary['unclean_shutdown'])

    def test_thirty_second_history_is_time_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            ticks=[0];r=SessionRecorder(tmp,clock=lambda:ticks[0])
            for second in range(36):
                ticks[0]=second*1_000_000_000;r.wire('can','rx',bytes([second]))
                wait_for(lambda:r.status()['backlog_bytes']==0)
            r.trigger('manual_capture');r.close();_,rows=analyze(load(r.path))
            packets=[bytes.fromhex(x['payload'])[0] for x in rows if x['type']=='wire.packet']
            self.assertEqual(packets,list(range(5,36)))


if __name__=='__main__':unittest.main()
