"""Atlas前方への仮配置。extract.pyの出力を使用し、候補別に並行実行できる。"""
from pathlib import Path
from importlib import import_module
import math
import json
import sys
import os
import cadquery as cq

os.chdir(Path(__file__).resolve().parent)
pivot=(28,41,-44.5)
axis=(29,41,-44.5)
def ref(name):
    return cq.Shape.importBrep('research/'+name+'.brep')

def pose(code,angle,ceiling,front,x=0):
    model=import_module(code).build()
    # Atlasは+Y上、-Z前。原点からの配置量を実外形で決める。
    turn=cq.Location((0,0,0),(1,0,0),-angle)
    shape=model.toCompound().moved(turn)
    b=shape.BoundingBox()
    xyz=(x,ceiling-b.ymax,front-b.zmin)
    model.loc=cq.Location(xyz)*turn
    return model,shape.translate(xyz),xyz

def bounds(s):
    b=s.BoundingBox()
    return (b.xmin,b.ymin,b.zmin,b.xmax,b.ymax,b.zmax)

def gap(a,b):
    return math.sqrt(sum(max(a[i]-b[i+3],b[i]-a[i+3],0)**2 for i in range(3)))

def broad(s):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    box=Bnd_Box()
    BRepBndLib.Add_s(s.wrapped,box,False)
    return box.Get()

def check(s, obstacles, limit=12):
    # ソリッドの外接箱で候補を絞り、BRepの実距離と共通部体積を求める。
    parts=[(a,broad(a)) for a in s.Solids()]
    others=[(b,broad(b)) for b in obstacles.Solids()]
    pairs=sorted(((gap(u,v),a,b) for a,u in parts for b,v in others if gap(u,v)<=limit),key=lambda x:x[0])
    best=limit
    vol=0
    for g,a,b in pairs:
        if g>best+0.0001:break
        best=min(best,a.distance(b))
        if g<0.0001 and best<0.0001:
            vol+=sum(abs(v.Volume()) for v in a.intersect(b).Solids())
    return [round(best,3),round(vol,3)]

def run(code,angle=25,ceiling=95,front=-72,x=0,save=True):
    model,c,xyz=pose(code,angle,ceiling,front,x)
    drib=ref('sub8')
    battery=ref('SUNPADOW_6s_1400mAh')
    box=ref('バッテリーボックス')
    r=dict(pitch=angle,xyz=[round(v,4) for v in xyz],bounds=[round(v,3) for v in bounds(c)])
    r['battery']=check(c,battery,50)
    r['case']=check(c,box,50)
    r['dribbler']=[check(c,drib.rotate(pivot,axis,i),30) for i in range(11)]
    print(code,r,flush=True)
    if not save:return r
    for k,f in [('left','sub3'),('right','sub5'),('power','sub1'),('top','sub15'),('lid','sub17'),('marker','sub18'),('sub','board0'),('main','board1'),('a7z','board2'),('tray','board3')]:
        r[k]=check(c,ref(f))
        print(k,r[k],flush=True)
    assy=cq.Assembly(name='Atlas_check_'+code)
    assy.add(model,name='Camera_'+code)
    # 距離と体積の両方を考慮した最悪サンプル
    t=min(range(11),key=lambda i:(r['dribbler'][i][0],-r['dribbler'][i][1]))
    r['shown_angle']=t
    assy.add(drib.rotate(pivot,axis,t),name='Dribbler_'+str(t),color=cq.Color('#B87535'))
    assy.add(battery,name='Battery',color=cq.Color('#47768E'))
    assy.add(box,name='Battery_box',color=cq.Color('#708078'))
    assy.export('research/'+code+'_fit.step')
    placed=cq.Assembly(name='Atlas_pose_'+code).add(model,name='Camera_'+code)
    placed.export(code+'_placed.step')
    Path(code+'.json').write_text(json.dumps(r,indent=2)+'\n')
    return r

if __name__=='__main__':
    run(sys.argv[1],*map(float,sys.argv[2:]))
