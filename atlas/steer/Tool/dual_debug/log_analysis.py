"""保存ログだけを読み、欠損診断・CSV/HTML・独立ZIPを生成する。実機通信は行わない。"""
import argparse
import csv
import hashlib
import html
import io
import json
from pathlib import Path
import zipfile


def read_rows(data):
    rows=[];invalid=0
    for line in data.splitlines():
        try:
            row=json.loads(line)
            if not isinstance(row,dict):raise ValueError('object required')
            rows.append(row)
        except (ValueError,UnicodeError):invalid+=1
    return rows,invalid


def load(source):
    source=Path(source)
    if source.is_dir():
        files={p.relative_to(source).as_posix():p.read_bytes() for p in source.rglob('*') if p.is_file() and p.suffix in ('.json','.jsonl','.csv','.html')}
    else:
        with zipfile.ZipFile(source) as archive:files={n:archive.read(n) for n in archive.namelist() if n.endswith(('.json','.jsonl','.csv','.html'))}
    return files


def analyze(files):
    manifest=json.loads(files.get('manifest.json',b'{}'));rows=[];invalid=0;hash_errors=[];missing=[]
    for name,data in files.items():
        if name.endswith('.jsonl'):
            part,bad=read_rows(data);rows.extend(part);invalid+=bad
    # Raw incident windows overlap; count a record only once.
    rows=sorted({row['seq']:row for row in rows if 'seq' in row}.values(),key=lambda r:r['seq'])
    for entry in manifest.get('files',[]):
        name=entry['path']
        if name not in files:missing.append(name);hash_errors.append(name)
        elif hashlib.sha256(files[name]).hexdigest()!=entry['sha256']:hash_errors.append(name)
    if 'checksums.json' in files:
        for name,digest in json.loads(files['checksums.json']).items():
            if name not in files:missing.append(name);hash_errors.append(name)
            elif hashlib.sha256(files[name]).hexdigest()!=digest:hash_errors.append(name)
    ended=any(r.get('type')=='session.end' for r in rows);snapshot='export_cutoff_seq' in manifest
    summary={'session_id':manifest.get('session_id'),'unclean_shutdown':not snapshot and (not ended or manifest.get('closed') is not True),'live_snapshot':snapshot and not ended,'session_end_recorded':ended,
             'partial_or_invalid_lines':invalid,'hash_errors':sorted(set(hash_errors)),'missing_files':sorted(set(missing)),'loss_count':manifest.get('loss_count',0),
             'events':sum(r.get('type')!='wire.packet' and r.get('type')!='state.sample' for r in rows),
             'samples':sum(r.get('type')=='state.sample' for r in rows),'wire_records':sum(r.get('type')=='wire.packet' for r in rows),
             'incidents':[json.loads(v) for k,v in files.items() if k.endswith('/incident.json')]}
    summary['loss_count']=max(summary['loss_count'],sum(r.get('count',0) for r in rows if r.get('type')=='log.loss'))
    return summary,rows


def artifacts(files):
    summary,rows=analyze(files);out=io.StringIO(newline='');writer=csv.writer(out)
    writer.writerow(['seq','utc','t_us','axis','error','fault_axis','angle_deg','target_deg','duty_percent','current_A','current_limit_A','sensor_age_ms','poll_start_us','poll_end_us'])
    points=[[],[]]
    for row in rows:
        if row.get('type')!='state.sample':continue
        board=row['fw_reported']['board']
        for index,axis in enumerate(row['fw_reported']['axes']):
            current=axis.get('measured_current');points[index].append([row['t_us']/1e6,current])
            writer.writerow([row['seq'],row['utc'],row['t_us'],index,board.get('error'),board.get('fault_axis'),axis.get('actual'),axis.get('target'),axis.get('duty'),current,axis.get('current_limit'),axis.get('sensor_age_ms'),row.get('poll_start_us'),row.get('poll_end_us')])
    events=[r for r in rows if r.get('type') not in ('state.sample','wire.packet')]
    table=''.join('<tr>'+''.join('<td>'+html.escape(str(r.get(k,'')))+'</td>' for k in ('seq','utc','type','operation','opcode','error','code'))+'</tr>' for r in events)
    # Standalone SVG includes gaps for unavailable current; no network or motor actions.
    svg=[];end=max((p[0] for a in points for p in a),default=1) or 1
    for axis,data in enumerate(points):
        path=[];pen=False;previous=None
        for t,current in data:
            if current is None:pen=False;continue
            if previous is not None and t-previous>.35:pen=False
            path.append(f'{"L" if pen else "M"}{40+900*t/end:.2f},{260-min(2.5,max(0,current))*90:.2f}')
            pen=True;previous=t
        svg.append(f'<path d="{" ".join(path)}" fill="none" stroke="{["#3269cf","#0c8d82"][axis]}" stroke-width="2"/>')
    report='<!doctype html><meta charset="utf-8"><title>Dual debug log</title><style>body{font:14px sans-serif;margin:24px}td,th{border:1px solid #ddd;padding:4px}table{border-collapse:collapse}pre{white-space:pre-wrap}</style><h1>Dual debug log</h1><p>Host observed / M0 blue / M1 green / current A, time s</p><svg viewBox="0 0 980 290">'+''.join(svg)+f'<text x="40" y="285">0 s</text><text x="850" y="285">{end:.2f} s</text><text x="0" y="36">2.5 A</text><text x="0" y="260">0 A</text></svg><pre>'+html.escape(json.dumps(summary,ensure_ascii=False,indent=2))+'</pre><table><tr><th>seq</th><th>UTC</th><th>event</th><th>operation</th><th>opcode</th><th>error</th><th>code</th></tr>'+table+'</table>'
    return {'summary.json':json.dumps(summary,ensure_ascii=False,indent=2).encode(),'state.csv':out.getvalue().encode('utf-8-sig'),'report.html':report.encode('utf-8')}


def export_bundle(source,destination=None,*,cutoff=None,paths=None,manifest=None):
    source=Path(source);files=load(source) if paths is None else {}
    if paths is not None:
        for p,size,frozen in paths:
            if frozen is not None:data=frozen
            else:
                with p.open('rb') as handle:data=handle.read(size)
            files[p.relative_to(source).as_posix()]=data
    if manifest is not None:files['manifest.json']=json.dumps(manifest,ensure_ascii=False).encode()
    if cutoff is not None:
        for name,data in list(files.items()):
            if name.endswith('.jsonl'):
                rows,_=read_rows(data);files[name]=b''.join((json.dumps(r,ensure_ascii=False)+'\n').encode() for r in rows if r.get('seq',0)<=cutoff)
        # Snapshot exports have their own exact hashes, separate from closed source hashes.
        info=json.loads(files['manifest.json']);info['export_cutoff_seq']=cutoff
        info['files']=[{'path':k,'sha256':hashlib.sha256(v).hexdigest(),'bytes':len(v)} for k,v in files.items() if k.endswith('.jsonl')]
        files['manifest.json']=json.dumps(info,ensure_ascii=False,indent=2).encode()
    files.update(artifacts(files));files['checksums.json']=json.dumps({k:hashlib.sha256(v).hexdigest() for k,v in files.items()},indent=2).encode()
    destination=Path(destination) if destination else source.parent/(source.name+'.zip')
    destination.parent.mkdir(parents=True,exist_ok=True);temporary=destination.with_suffix('.zip.tmp')
    with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,data in files.items():archive.writestr(name,data)
    temporary.replace(destination);return destination


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('operation',choices=('summary','export','report'));parser.add_argument('source',type=Path);parser.add_argument('--output',type=Path)
    args=parser.parse_args(argv)
    if args.operation=='export':print(export_bundle(args.source,args.output));return 0
    files=load(args.source)
    if args.operation=='summary':print(json.dumps(analyze(files)[0],ensure_ascii=False,indent=2));return 0
    directory=args.output or args.source.parent/(args.source.stem+'-report');directory.mkdir(parents=True,exist_ok=True)
    for name,data in artifacts(files).items():(directory/name).write_bytes(data)
    print(directory);return 0


if __name__=='__main__':raise SystemExit(main())
