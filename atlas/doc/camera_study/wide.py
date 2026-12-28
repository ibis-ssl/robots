"""L180配線スペース案。extract.pyの後に実行。"""
from fit import run, check, ref, cq, pose, Path, pivot, axis, json
from reserve import reserve

def low():
    r=run('E',5,87,-72.8,save=False)
    m,c,_=pose('E',5,87,-72.8)
    r['reserve']=check(c,reserve())
    r['high']=check(c,reserve(True))
    for k,f in [('left','sub3'),('right','sub5'),('sub','board0'),('marker','sub18')]:
        r[k]=check(c,ref(f))
    Path('E_low.json').write_text(json.dumps(r,indent=2)+'\n')
    cq.Assembly(name='Low_L180').add(m).export('E_low.step')
    a=cq.Assembly(name='Atlas_L180').add(m)
    a.add(ref('sub8').rotate(pivot,axis,10),name='Dribbler_10',color=cq.Color('#DE9142'))
    a.add(ref('バッテリーボックス'),name='Box',color=cq.Color('#A0B1BC'))
    a.add(ref('SUNPADOW_6s_1400mAh'),name='Battery',color=cq.Color('#387FA1'))
    a.add(reserve(),name='Keepout',color=cq.Color(1,.22,.10,.35))
    a.export('research/E_low_fit.step')

if __name__=='__main__':
    low()
