"""GUI/CLI共通の永続記録。通信側は有界キューへ渡すだけとし、保存・事象化・書出しは別スレッドで行う。"""
import atexit
from collections import deque
from concurrent.futures import Future
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import uuid
import weakref

SCHEMA=1
_operation=ContextVar('debug_log_operation',default=None)
_rpc=ContextVar('debug_log_rpc',default=None)
_instances=weakref.WeakSet()


def utc():return datetime.now(timezone.utc).isoformat(timespec='microseconds').replace('+00:00','Z')


def clean(value):
    if isinstance(value,bytes):return value.hex()
    if isinstance(value,float) and not math.isfinite(value):return None
    if isinstance(value,dict):return {str(k):clean(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)):return [clean(v) for v in value]
    if isinstance(value,Path):return str(value)
    return value


@lru_cache(maxsize=1)
def software_info():
    root=Path(__file__).resolve().parents[2]
    def git(*args):
        try:return subprocess.check_output(['git',*args],cwd=root,stderr=subprocess.DEVNULL,timeout=2,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).decode().strip()
        except Exception:return None
    return {'tool_version':'0.1.0','git_commit':git('rev-parse','HEAD'),'git_dirty':bool(git('status','--porcelain')),
            'python':__import__('sys').version,'os':__import__('platform').platform()}


class NullRecorder:
    enabled=False
    path=None
    connection_id=None
    control_session_id=None
    def now(self):return 0
    def event(self,*args,**kwargs):return None
    wire=event
    sample=event
    trigger=event
    metadata=event
    close=event
    def operation(self,*args,**kwargs):return None
    def enter(self,operation_id):return _operation.set(operation_id)
    def leave(self,token):_operation.reset(token)
    @contextmanager
    def scope(self,operation_id):
        token=self.enter(operation_id)
        try:yield
        finally:self.leave(token)
    def status(self):return {'enabled':False,'state':'disabled','path':None,'lost':0}


class SessionRecorder(NullRecorder):
    enabled=True
    def __init__(self,root=None,metadata=None,*,queue_bytes=16*1024*1024,ring_bytes=8*1024*1024,
                 rotate_bytes=16*1024*1024,pre_seconds=30,post_seconds=10,clock=None):
        self.root=Path(root or os.environ.get('DUAL_DEBUG_LOG_DIR') or Path(os.environ.get('LOCALAPPDATA',Path.home()/'.cache'))/'dual-debug'/'logs')
        self.session_id=str(uuid.uuid4());self.path=self.root/datetime.now(timezone.utc).strftime('%Y%m%d')/self.session_id
        self._clock=clock or time.monotonic_ns;self._origin=self._clock();self._seq=0
        self._lock=threading.Lock();self._queues=[deque(),deque(),deque()];self._queued=0
        self._capacity=queue_bytes;self._reserve=min(1024*1024,queue_bytes//4);self._ring_cap=ring_bytes
        self._rotate=rotate_bytes;self._pre=int(pre_seconds*1e6);self._post=int(post_seconds*1e6)
        self._wake=threading.Event();self._stop=threading.Event();self._closed=False
        self._stats={'enabled':True,'state':'starting','path':str(self.path),'session_id':self.session_id,'lost':0,
                     'error':None,'last_saved_utc':None,'incident_id':None,'last_export':None,'export_error':None,'backlog_bytes':0}
        self._loss=[];self._loss_history=deque(maxlen=64);self._loss_count=0;self._last_fault=None
        self._meta={'schema_version':SCHEMA,'session_id':self.session_id,'started_utc':utc(),'closed':False,
                    'simulation':False,'pid':os.getpid(),'fault_device_time':None,'device_boot_id':None,
                    'device_identity_verified':False,'metadata':metadata or {},'files':[],'incident_count':0}
        self.connection_id=None;self.control_session_id=None
        self._streams={};self._indexes={};self._ring=deque();self._ring_size=0;self._incident=None
        self._pending_exports=[];self._last_flush=0;self._heartbeat=time.monotonic();self._fault_flush=False
        self._thread=threading.Thread(target=self._run,daemon=True,name='dual-log-writer');self._thread.start()
        _instances.add(self);self.event('session.start',source='logger',priority=0,settings={'pre_seconds':pre_seconds,'post_seconds':post_seconds,'ring_bytes':ring_bytes,'queue_bytes':queue_bytes})

    def now(self):return (self._clock()-self._origin)//1000

    def status(self):
        with self._lock:
            result=dict(self._stats);result['backlog_bytes']=self._queued
        if not self._closed and time.monotonic()-self._heartbeat>1 and (result['backlog_bytes'] or result['state']=='starting'):
            result.update(state='error',error='ログwriterが応答していません')
        return result

    def _set_status(self,**values):
        with self._lock:self._stats.update(values)

    def _lost(self,seq,reason):
        self._stats['lost']+=1;self._loss_count+=1
        self._loss_history.append({'seq':seq,'reason':reason})
        if self._loss and self._loss[-1]['last_seq']+1==seq and self._loss[-1]['reason']==reason:self._loss[-1]['last_seq']=seq
        elif len(self._loss)<64:self._loss.append({'first_seq':seq,'last_seq':seq,'reason':reason})

    def _record(self,kind,fields,*,stream='events',source='backend',priority=0,level='info',estimate=2048):
        try:
            with self._lock:
                if self._closed:return None
                self._seq+=1;seq=self._seq
                row={'schema_version':SCHEMA,'session_id':self.session_id,'seq':seq,'type':kind,'level':level,'source':source,
                     'utc':utc(),'t_us':self.now(),'connection_id':self.connection_id,'control_session_id':self.control_session_id,
                     'operation_id':_operation.get(),'rpc_id':_rpc.get(),**fields}
                limit=self._capacity if priority==0 else self._capacity-self._reserve
                while self._queued+estimate>limit and priority<2:
                    victim=next((q for q in reversed(self._queues[priority+1:]) if q),None)
                    if victim is None:break
                    _,old,size=victim.popleft();self._queued-=size;self._lost(old['seq'],'queue_eviction')
                if self._queued+estimate>limit:self._lost(seq,'queue_full');return None
                self._queues[priority].append((stream,row,estimate));self._queued+=estimate
            self._wake.set();return seq
        except Exception as error:
            self._set_status(state='error',error=str(error)[:2000]);return None

    def event(self,kind,*,source='backend',priority=0,level='info',**fields):
        return self._record(kind,fields,source=source,priority=priority,level=level)

    def operation(self,name,args,source='backend'):
        identifier=str(uuid.uuid4())
        self.event('command.requested',source=source,operation_id=identifier,operation=name,
                   arguments={k:v for k,v in args.items() if not k.startswith('_')},axis=args.get('axis'))
        return identifier

    def metadata(self,**fields):self.event('metadata.update',source='logger',values=fields)

    def wire(self,transport,direction,payload,**fields):
        self._record('wire.packet',{'transport':transport,'direction':direction,'payload':bytes(payload),**fields},
                     stream='wire',source='rpc',priority=2,estimate=len(payload)+512)

    def sample(self,state,raw,poll_start_us):
        # Snapshot publication replaces these dictionaries later; copy the small per-axis maps now.
        axes=[{**a,'allowed':dict(a['allowed'])} for a in state['axes']]
        board={k:state.get(k) for k in ('error','fault_axis','board_mode','battery','connected','resetting','transport','automatic_test')}
        self._record('state.sample',{'fw_reported':{'board':board,'axes':axes},'raw':raw,
            'poll_start_us':poll_start_us,'poll_end_us':self.now(),
            'capture_kind':'can_sequential' if state['transport']=='can' else 'rtt_batch_with_extras',
            'sample_period_ms':state.get('sample_period_ms')},stream='state',priority=1,estimate=4096)
        fault=(state.get('error'),state.get('fault_axis')) if state.get('error') else None
        if fault and fault!=self._last_fault:self.trigger('fw_fault',code=fault[0],axis=fault[1],fault_origin='host_observed')
        if not fault and self._last_fault:self.event('fault.cleared',evidence='fresh_fw_error_zero',previous_fault=list(self._last_fault))
        self._last_fault=fault

    def trigger(self,reason,**fields):return self.event('incident.trigger',reason=reason,level='error',**fields)

    def export(self,destination=None):
        future=Future()
        seq=self.event('export.requested',source='logger')
        if seq is None:future.set_exception(RuntimeError('記録器が終了しているか、キューが満杯です'));return future
        with self._lock:self._pending_exports.append((seq,Path(destination) if destination else None,future))
        self._wake.set();return future

    def _atomic_json(self,path,value):
        path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(clean(value),ensure_ascii=False,allow_nan=False,indent=2),encoding='utf-8')
        os.replace(temporary,path)

    def _startup(self):
        self.path.mkdir(parents=True,exist_ok=True);self._meta['software']=software_info()
        self._atomic_json(self.path/'manifest.json',self._meta)
        self._prune()
        self._set_status(state='recording',error=None)

    def _prune(self):
        total=0;candidates=[];now=time.time();root=self.root.resolve()
        for manifest in self.root.glob('*/*/manifest.json'):
            try:
                directory=manifest.parent
                if directory.is_symlink() or directory.resolve()==self.path.resolve():continue
                info=json.loads(manifest.read_text(encoding='utf-8'))
                if not info.get('closed') or str(uuid.UUID(directory.name))!=info.get('session_id'):continue
                size=sum(p.stat().st_size for p in directory.rglob('*') if p.is_file());total+=size
                age=now-manifest.stat().st_mtime;protected=info.get('incident_count',0)>0
                if not protected or age>30*86400:candidates.append((manifest.stat().st_mtime,directory,size,age,protected))
            except (OSError,ValueError,TypeError):continue
        for _,directory,size,age,protected in sorted(candidates):
            if age<=7*86400 and total<=2*1024**3:continue
            target=directory.resolve()
            if target==root or not target.is_relative_to(root) or target.parent.parent!=root:continue
            shutil.rmtree(target);total-=size
        if total>2*1024**3:self._set_status(retention_warning='保護ログが容量目安を超えています。整理してください。')

    def _open_stream(self,key):
        number=self._indexes.get(key,1);path=self.path/f'{key}-{number:04d}.jsonl';path.parent.mkdir(parents=True,exist_ok=True)
        while path.exists():number+=1;path=self.path/f'{key}-{number:04d}.jsonl'
        self._indexes[key]=number
        result={'path':path,'handle':path.open('ab'),'bytes':0,'hash':hashlib.sha256(),'first_seq':None,'last_seq':None}
        self._streams[key]=result;return result

    def _close_stream(self,key):
        stream=self._streams.pop(key,None)
        if stream is None:return
        stream['handle'].flush();os.fsync(stream['handle'].fileno());stream['handle'].close()
        self._meta['files'].append({'path':stream['path'].relative_to(self.path).as_posix(),'bytes':stream['bytes'],
            'sha256':stream['hash'].hexdigest(),'first_seq':stream['first_seq'],'last_seq':stream['last_seq']})
        self._indexes[key]=self._indexes.get(key,1)+1

    def _write(self,key,row):
        data=(json.dumps(clean(row),ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode('utf-8')
        stream=self._streams.get(key) or self._open_stream(key)
        if stream['bytes'] and stream['bytes']+len(data)>self._rotate:
            self._close_stream(key);stream=self._open_stream(key)
        stream['handle'].write(data);stream['hash'].update(data);stream['bytes']+=len(data)
        if stream['first_seq'] is None:stream['first_seq']=row['seq']
        stream['last_seq']=row['seq']

    def _flush(self):
        for stream in self._streams.values():stream['handle'].flush();os.fsync(stream['handle'].fileno())
        self._last_flush=time.monotonic();self._set_status(last_saved_utc=utc());self._fault_flush=False

    def _window(self,start,end):
        incident=self._incident
        if not incident:return
        incident['windows'].append([max(0,start),end]);merged=[]
        for low,high in sorted(incident['windows']):
            if merged and low<=merged[-1][1]:merged[-1][1]=max(high,merged[-1][1])
            else:merged.append([low,high])
        incident['windows']=merged
        for row,_ in self._ring:self._incident_wire(row)

    def _incident_wire(self,row):
        incident=self._incident
        if not incident or row['seq'] in incident['_written']:return
        if not any(lo<=row['t_us']<=hi for lo,hi in incident['windows']):return
        self._write(f'incidents/{incident["incident_id"]}/wire',row);incident['_written'].add(row['seq'])
        incident['wire_first_t_us']=min(incident.get('wire_first_t_us',row['t_us']),row['t_us'])
        incident['wire_last_t_us']=max(incident.get('wire_last_t_us',row['t_us']),row['t_us'])

    def _save_incident(self,finished=False):
        if not self._incident:return
        incident={k:v for k,v in self._incident.items() if not k.startswith('_')}
        incident.update(finished=finished,loss_count=self.status()['lost'])
        first=incident.get('wire_first_t_us');incident['prehistory_us']=None if first is None else max(0,incident['trigger_t_us']-first)
        incident['prehistory_complete']=bool(first is not None and first<=incident['trigger_t_us']-self._pre and not incident['loss_count'])
        self._atomic_json(self.path/'incidents'/incident['incident_id']/'incident.json',incident)
        self._atomic_json(self.path/'incidents'/incident['incident_id']/'summary.json',{
            'incident_id':incident['incident_id'],'first_fault':incident.get('first_fault'),'triggers':incident['triggers'],
            'prehistory_complete':incident['prehistory_complete'],'prehistory_us':incident['prehistory_us'],
            'loss_count':incident['loss_count'],'finished':finished,'fault_origin':'host_observed'})

    def _handle(self,stream,row):
        if stream=='wire':
            size=len(row['payload'])+512;self._ring.append((row,size));self._ring_size+=size
            while self._ring and (self._ring_size>self._ring_cap or row['t_us']-self._ring[0][0]['t_us']>self._pre):
                _,size=self._ring.popleft();self._ring_size-=size
            if self._incident and self._ring:
                first=self._ring[0][0]['seq'];self._incident['_written']={seq for seq in self._incident['_written'] if seq>=first}
            self._incident_wire(row);return
        self._write(stream,row)
        kind=row['type']
        if kind=='metadata.update':
            self._meta['metadata'].update(row['values'])
            if 'simulation' in row['values']:self._meta['simulation']=row['values']['simulation']
        if kind=='incident.trigger':
            if self._incident is None:
                identity=str(uuid.uuid4());self._incident={'incident_id':identity,'trigger_t_us':row['t_us'],'trigger_seq':row['seq'],
                    'triggers':{},'windows':[],'fault_held':False,'close_at_us':row['t_us']+self._post,'_written':set()}
                self._meta['incident_count']+=1;self._set_status(incident_id=identity)
                self._window(row['t_us']-self._pre,row['t_us']+self._post)
            key=f'{row["reason"]}:{row.get("code")}:{row.get("axis")}'
            self._incident['triggers'][key]=self._incident['triggers'].get(key,0)+1
            if row['reason']=='fw_fault':
                self._incident['fault_held']=True;self._incident.setdefault('first_fault',row)
            self._save_incident();self._fault_flush=True
        elif kind=='fault.cleared' and self._incident:
            self._incident['fault_held']=False;self._incident['close_at_us']=row['t_us']+self._post
            self._window(row['t_us']-5_000_000,row['t_us']+self._post);self._save_incident()
        elif kind in ('motion.stop_requested','reset.requested') and self._incident:
            self._window(row['t_us']-5_000_000,row['t_us']+self._post);self._save_incident();self._fault_flush=True
        if kind in ('session.end','motion.stop_requested','reset.requested'):self._fault_flush=True

    def _pop(self):
        with self._lock:
            for queue in self._queues:
                if queue:
                    stream,row,size=queue.popleft();self._queued-=size;return stream,row
        return None

    def _exports(self):
        ready=[]
        with self._lock:
            while self._pending_exports:
                seq,destination,future=self._pending_exports[0]
                if any(q and q[0][1]['seq']<=seq for q in self._queues):break
                ready.append(self._pending_exports.pop(0))
        if not ready:return
        self._flush();self._save_incident();self._atomic_json(self.path/'manifest.json',self._meta)
        for cutoff,destination,future in ready:
            candidates=tuple(self.path.glob('*.jsonl'))+tuple((self.path/'incidents').glob('*/*'))
            paths=tuple((p,p.stat().st_size,p.read_bytes() if p.suffix=='.json' else None) for p in candidates if p.is_file())
            metadata=clean(self._meta)
            def work(cutoff=cutoff,destination=destination,future=future,paths=paths,metadata=metadata):
                try:
                    from .log_analysis import export_bundle
                    result=export_bundle(self.path,destination,cutoff=cutoff,paths=paths,manifest=metadata)
                    self._set_status(last_export=str(result),export_error=None);future.set_result(str(result))
                except Exception as error:self._set_status(export_error=str(error));future.set_exception(error)
            threading.Thread(target=work,daemon=True,name='dual-log-export').start()

    def _run(self):
        ready=False;last_anchor=time.monotonic();last_wall=time.time();last_mono=time.monotonic()
        while not self._stop.is_set() or any(self._queues):
            item=None
            try:
                if not ready:self._startup();ready=True
                self._heartbeat=time.monotonic()
                item=self._pop()
                if item:self._handle(*item)
                else:self._wake.wait(.05);self._wake.clear()
                with self._lock:
                    losses=self._loss;count=self._loss_count;self._loss=[];self._loss_count=0
                if count:self.event('log.loss',source='logger',level='error',count=count,ranges=losses,range_precision='exact' if sum(x['last_seq']-x['first_seq']+1 for x in losses)==count else 'partial')
                now=self.now()
                if self._incident and not self._incident['fault_held'] and now>=self._incident['close_at_us'] and not self._queues[2]:
                    self._save_incident(finished=True);self._incident=None
                if self._fault_flush or time.monotonic()-self._last_flush>=1:self._flush()
                self._exports()
                if time.monotonic()-last_anchor>=60:
                    wall,mono=time.time(),time.monotonic();delta=(wall-last_wall)-(mono-last_mono)
                    self.event('clock.anchor',source='logger',utc_clock_delta_seconds=delta);last_anchor=last_mono=mono;last_wall=wall
            except Exception as error:
                self._set_status(state='error',error=f'{type(error).__name__}: {error}')
                if 'item' in locals() and item:
                    with self._lock:self._lost(item[1]['seq'],'write_failure')
                for key,stream in list(self._streams.items()):
                    try:stream['handle'].close()
                    except Exception:pass
                    self._indexes[key]=self._indexes.get(key,1)+1
                self._streams.clear();ready=False
                if self._stop.wait(1):break
        try:
            if ready:
                self._save_incident(finished=False)
                for key in list(self._streams):self._close_stream(key)
                self._meta.update(closed=True,ended_utc=utc(),loss_count=self.status()['lost'],recent_losses=list(self._loss_history))
                self._atomic_json(self.path/'manifest.json',self._meta)
                self._set_status(state='closed')
        except Exception as error:self._set_status(state='error',error=str(error))
        with self._lock:
            exports=self._pending_exports;self._pending_exports=[]
        for _,_,future in exports:
            if not future.done():future.set_exception(RuntimeError('ログ保存に失敗しました'))

    def close(self,timeout=3):
        if self._closed:return
        self.event('session.end',source='logger',priority=0)
        with self._lock:self._closed=True
        self._stop.set();self._wake.set();self._thread.join(timeout)
        if self._thread.is_alive():self._set_status(state='error',error='ログ終了処理が完了していません')


def make_recorder(recorder=None,root=None,metadata=None):
    if recorder is False:return NullRecorder(),False
    if recorder is not None:return recorder,False
    return SessionRecorder(root,metadata),True


def _shutdown():
    for instance in list(_instances):instance.close(timeout=.5)


atexit.register(_shutdown)
