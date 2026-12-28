"""電池の前方と上方の設計用予約領域、追加で全幅を配線上端まで延ばした条件。"""
from fit import cq, check, Path, json

def reserve(high=False):
    # SUNPADOW本体 Y=76、後部リード Y=81。前壁の内面 Z=-47。
    if high:
        return cq.Solid.makeBox(48,45,94.71,(-24,39,-47))
    body=cq.Solid.makeBox(48,40,90,(-24,39,-47))
    return body.fuse(cq.Solid.makeBox(48,18,20.35,(-24,66,27.36))).clean()

def evaluate():
    rows={}
    body, high=reserve(),reserve(True)
    cq.exporters.export(body,'battery_reserve.step')
    for code in 'ABCDEF':
        for suffix in ('_placed','_alt'):
            key=code+suffix
            s=cq.importers.importStep(key+'.step').val()
            assert s.isValid()
            rows[key]=dict(reserve=check(s,body),high=check(s,high))
            print(key,rows[key],flush=True)
    Path('clearances.json').write_text(json.dumps(rows,indent=2)+'\n')

if __name__=='__main__':
    evaluate()
