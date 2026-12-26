"""新CANの実機確認。AI試験を必須にし、短時間駆動・期限停止/復帰・初期化の結果をJSON保存する。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'Tool'),str(ROOT/'Script')]
from dual_debug.live import LiveBackend


def brief(state):
    return {key:state.get(key) for key in ('connected','board_id','error','fault_axis','timing')}|{
        'axes':[{key:a.get(key) for key in ('id','phase','initialised','actual','spi_degrees','ab_count','duty','measured_current','current_limit','initial_stage','reason','cool')} for a in state['axes']]}


def main():
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'):stream.reconfigure(encoding='utf-8')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=('observe','duty','pair','initialize','angle','output_timeout','control_timeout'))
    p.add_argument('--channel',default='COM12');p.add_argument('--axis',type=int,choices=(0,1),default=0)
    p.add_argument('--duty',type=float,default=5);p.add_argument('--current',type=float,default=.25)
    p.add_argument('--seconds',type=float,default=.5);p.add_argument('--target',type=float,default=5)
    p.add_argument('--automatic-test',action='store_true',required=True)
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    out=args.output or ROOT/'Tool/log/atlas_validation'/f'{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}_{args.stage}_M{args.axis}.json'
    b=LiveBackend('can',channel=args.channel,automatic_test=True)
    record=dict(stage=args.stage,axis=args.axis,automatic_test=True,started_utc=datetime.now(timezone.utc).isoformat(),samples=[])
    def sample():
        state=b.snapshot();record['samples'].append(dict(monotonic=time.monotonic(),**brief(state)))
        if state.get('error'):raise RuntimeError(f'FW error {state["error"]}')
        if not state['connected']:raise RuntimeError('CAN connection lost')
        return state
    def wait(seconds):
        until=time.monotonic()+seconds
        while time.monotonic()<until:sample();time.sleep(.02)
    try:
        b.execute('connect');record['identity']=b.execute('info')
        assert record['identity']['uid']==[4849698,1412452372,540030030],'実機確認対象UIDが異なります'
        wait(1.2);b.execute('diagnostics');record['before']=brief(b.snapshot())
        if args.stage=='observe':wait(3)
        else:
            axes=(0,1) if args.stage=='pair' else (args.axis,)
            while True:
                state=sample();cool=max(state['axes'][i]['cool'] for i in axes)
                if not cool:break
                if int(cool)%5==0:print(f'cooldown {cool:.1f}s',flush=True)
                time.sleep(min(.5,cool))
            if args.stage=='initialize':
                b.execute('initialize',dict(axis=args.axis,timeout=30));until=time.monotonic()+32
                while time.monotonic()<until:
                    state=sample();a=state['axes'][args.axis]
                    if a['initialised'] and a['phase']!='initialising':break
                    if a['phase'] not in ('initialising','running'):raise RuntimeError('初期化が未完了で停止しました')
                    time.sleep(.02)
                else:raise RuntimeError('初期化完了期限')
            elif args.stage=='angle':
                b.execute('angle',dict(axis=args.axis,value=args.target,current=args.current,seconds=args.seconds,duty_limit=10));wait(args.seconds+.25)
            elif args.stage in ('output_timeout','control_timeout'):
                b.execute('duty',dict(axis=args.axis,value=args.duty,current=args.current,seconds=3));wait(.2)
                b.execute('diagnostics');record['running']=brief(b.snapshot())
                with b._lock:
                    if args.stage=='output_timeout':b._output_due=float('inf');b._last_command_send=None
                    else:b._control_due=float('inf')
                record['silence_at']=time.monotonic();wait(.22 if args.stage=='output_timeout' else .65)
                b.execute('diagnostics');record['timeout']=brief(b.snapshot())
                assert abs(record['timeout']['axes'][args.axis]['duty'])<.1,'FW期限で停止していません'
                with b._lock:b._control_due=0;b._output_due=0
                wait(.15);b.execute('diagnostics');record['resumed']=brief(b.snapshot())
                assert abs(record['resumed']['axes'][args.axis]['duty'])>.1,'通信復帰で再開していません'
                b.execute('stop');wait(.2)
            else:
                for axis in axes:b.execute('duty',dict(axis=axis,value=args.duty if axis==args.axis else -args.duty,current=args.current,seconds=args.seconds))
                wait(args.seconds+.25)
        b.execute('diagnostics');record['after']=brief(b.snapshot());record['ok']=True
        print(json.dumps({k:v for k,v in record.items() if k!='samples'},ensure_ascii=False),flush=True)
        return 0
    except Exception as error:
        record.update(ok=False,error=str(error));print(json.dumps(dict(ok=False,error=str(error)),ensure_ascii=False),flush=True);return 1
    finally:
        try:b.execute('stop')
        finally:
            record['logging']=b.snapshot().get('logging');b.close()
            out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(record,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
            print(f'record={out}',flush=True)


if __name__=='__main__':raise SystemExit(main())
