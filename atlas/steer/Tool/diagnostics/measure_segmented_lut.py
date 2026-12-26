"""確認済み端位置を照合して分割LUTを測定し、駆動停止後に候補と比較結果を保存する。"""
import argparse
import json
from pathlib import Path
import subprocess
import time
import traceback
from dual_v4 import Client,Recorder,decoded_snapshot,unpack_settings,fit_candidate
import _project_paths
from dual_debug.probe import DebugProbe
from firmware_tools.probe_access import flash_pending
from segmented_calibration import compare_candidate


def verify_reference(axis,cal,row,reference,settings,reanchor=False):
    phase=cal['state']
    expected=next((s for s in reversed(reference['stops']) if s['calibration']['state']==phase and s['calibration']['pause_reason']==3),None)
    if expected is None:raise ValueError('目視確認済みの端記録がありません')
    raw=row['axis'][axis]['raw'];old=expected['snapshot']['axis'][axis]['raw']
    if not reanchor and abs((raw-old+32768)%65536-32768)>65536*(10/360):
        raise ValueError('端位置が目視確認済みのSPI角から10度以上異なります')
    if phase==3:
        old_cal=expected['calibration']
        old_cpr=reference['settings']['axis'][axis]['counts_per_turn']
        expected_width=(old_cal['second']-old_cal['first'])*360/old_cpr
        width=(cal['second']-cal['first'])*360/settings['axis'][axis]['counts_per_turn']
        if abs(width-expected_width)>10:raise ValueError('可動幅が目視確認済みの幅から10度以上異なります')


def measure(axis,serial,output,reference,reanchor=False):
    output.mkdir(parents=True,exist_ok=False)
    record=dict(axis=axis,reanchored_magnetic_reference=reanchor,tool_commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),events=[],samples=[],status='started')
    c=recorder=None;probe=DebugProbe(serial=serial);data=None;result=None
    try:
        deadline=time.monotonic()+10
        while not probe.start():
            if time.monotonic()>deadline:raise TimeoutError('ST-Linkを取得できません')
            time.sleep(.1)
        while True:
            if flash_pending():raise InterruptedError('FW書込を優先して測定を中断しました')
            try:c=Client();break
            except OSError:
                if time.monotonic()>deadline:raise
                time.sleep(.1)
        if c.info.get('segmented_lut')!=1 or c.info.get('no_motor_test',1):raise ValueError('分割LUT対応の駆動可能FWが必要です')
        record['info']=c.info;record['settings']=unpack_settings(c.read_settings())
        c.request(14,argument=0)
        stationary=[]
        for n in range(12):
            row=decoded_snapshot(c.request(1))
            if row['error'] or any(a['duty'] for a in row['axis']):raise ValueError('試験開始前に無出力・error=0を確認できません')
            stationary.append(row);time.sleep(.03)
        for i in (0,1):
            counts=[r['axis'][i]['count'] for r in stationary]
            if max(counts)-min(counts)>16:raise ValueError('試験開始前に軸が動いています')
        record['initial']=stationary[-1]
        start=time.monotonic();deadline=start+900;stage='boot';previous=None;last_sample=last_log=0
        while time.monotonic()<deadline:
            if flash_pending():raise InterruptedError('FW書込を優先して測定を中断しました')
            c.heartbeat()
            row=decoded_snapshot(c.request(1));cal=c.request(17);at=time.monotonic()-start
            if row['error'] or row['can_active'] or row['axis'][axis^1]['duty']:
                raise ValueError('FW fault/CAN能動/未選択軸の出力を検出しました')
            if abs(row['axis'][axis^1]['count']-record['initial']['axis'][axis^1]['count'])>16:
                raise ValueError('未選択軸のAB移動を検出しました')
            if recorder and recorder.error:raise recorder.error
            key=(stage,cal['state'],cal['paused'],cal['pause_reason'])
            if key!=previous:
                event=dict(at=at,stage=stage,snapshot=row,calibration=cal)
                record['events'].append(event);previous=key
                (output/'progress.json').write_text(json.dumps(record,indent=2),encoding='utf8')
                print('STATE',axis,stage,cal['state'],cal['paused'],cal['pause_reason'],flush=True)
                if stage=='range' and cal['paused'] and cal['pause_reason']==3:
                    verify_reference(axis,cal,row,reference,record['settings'],reanchor=reanchor)
            if at-last_sample>=.2:
                record['samples'].append(dict(at=at,snapshot=row,calibration=cal));last_sample=at
            if stage!='boot' and cal['state']==9:raise ValueError('校正中断: '+str(cal['reason']))
            ready=row['axis'][axis]['trial_state']==1
            if stage=='boot' and ready:
                c.begin_range(axis);stage='range';print('EXPLICIT_START range',axis,flush=True)
            elif stage=='range' and cal['state']==4 and ready:
                record['range_result']=cal
                c.heartbeat();recorder=Recorder(c.host,c.port,axis);c.heartbeat();c.begin_lut(axis)
                stage='lut';print('EXPLICIT_START LUT',axis,flush=True)
            elif cal['paused'] and ready:
                c.resume_range(axis);print('EXPLICIT_RESUME',axis,cal['state'],flush=True)
            elif stage=='lut' and cal['state']==8:
                result=cal
                terminal_deadline=time.monotonic()+2
                while not recorder.completed.wait(.05):
                    c.heartbeat()
                    if recorder.error:raise recorder.error
                    if time.monotonic()>terminal_deadline:raise ValueError('LUT完了フレームがありません')
                recorder.close();data=recorder.samples
                if recorder.error:raise recorder.error
                recorder=None
                record['settings_after_measurement']=unpack_settings(c.read_settings())
                if record['settings_after_measurement']!=record['settings']:raise ValueError('測定中に設定が変更されました')
                record['lut_result']=result;record['status']='measured';break
            if at-last_log>=8:
                print('WAIT',axis,stage,cal['state'],row['axis'][axis]['cool_ms'],flush=True);last_log=at
            time.sleep(.03)
        else:raise TimeoutError('測定の全体期限に達しました')
    except BaseException:
        record['exception']=traceback.format_exc();record['status']='aborted';raise
    finally:
        try:
            if c:
                try:
                    c.stop();time.sleep(.15)
                    record['final']=decoded_snapshot(c.request(1))
                    if any(a['duty'] for a in record['final']['axis']):raise ValueError('停止確認失敗')
                except Exception as error:
                    record['stop_error']=str(error);record['status']='aborted'
                finally:c.close()
            if recorder:
                recorder.close();data=recorder.samples
        finally:
            try:probe.close()
            finally:
                if data is not None:(output/'samples.json').write_text(json.dumps(data),encoding='utf8')
                (output/'verification.json').write_text(json.dumps(record,indent=2),encoding='utf8')
    if record.get('stop_error'):raise RuntimeError('停止確認に失敗したため候補を計算しません')
    # Offline fitting cannot delay heartbeat or keep an ST-Link lease while CPU/IO is busy.
    try:
        candidate=fit_candidate(data,record['settings'],result,axis)
        quality=compare_candidate(data,record['settings'],candidate,axis)
        document=dict(hardware=c.info['hw'],version=3,uid=c.info['uid'],axis_id=axis,settings=candidate,quality=quality)
        (output/'candidate.json').write_text(json.dumps(document,indent=2),encoding='utf8')
        record['status']='candidate_ready';record['quality']=quality
        print('QUALITY',json.dumps(quality),flush=True)
    except BaseException:
        record['status']='fit_failed';record['fit_error']=traceback.format_exc();raise
    finally:
        (output/'verification.json').write_text(json.dumps(record,indent=2),encoding='utf8')
    return document


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--axis',type=int,choices=(0,1),required=True)
    p.add_argument('--serial',default='')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--reference',type=Path,required=True,help='目視確認済みの両端を含むverification.json')
    p.add_argument('--reanchor-magnet',action='store_true',help='磁石/センサーを固定し直した後に限り、旧SPI位相の照合を外して新基準を測る。AB幅の照合は維持する')
    a=p.parse_args()
    measure(a.axis,a.serial,a.output,json.loads(a.reference.read_text(encoding='utf8')),reanchor=a.reanchor_magnet)


if __name__=='__main__':main()
