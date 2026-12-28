"""Atlas opening and rear-first battery extraction. mm, degrees."""
from usb_fold import *
from fit import json,Path
from reserve import reserve
from meshlib import mrmeshpy as mr, mrmeshnumpy as mn
import numpy as np

def poly(shape):
    v,t=shape.tessellate(.06,.28)
    return mn.meshFromFacesVerts(np.array(t,dtype=np.int32),np.array([p.toTuple() for p in v],np.float32))

def trans(angle=0,y=0,z=0,py=41,pz=-40):
    v=mr.Vector3f
    a=mr.Matrix3f.rotation(v(1,0,0),radians(-angle))
    return mr.AffineXf3f(a,v(0,y+py,z+pz)-a*v(0,py,pz))

def scan(moving,obs,poses):
    result={}
    for name,s in obs.items():
        hits=[i for i,t in enumerate(poses) if len(mr.findCollidingTriangles(s,moving,t,True))]
        if hits:result[name]=hits
    return result

def battery(i):
    # Relative lift, pitch and rear displacement at the front bottom corner.
    keys=[[0,0,0,0],[5,0,3,-1],[25,6,14,-1],[50,10,31,0],
          [72,13,48,10],[100,16,75,55]]
    return [float(np.interp(i,[k[0] for k in keys],[k[j] for k in keys])) for j in range(1,4)]

def group(a):return cq.Compound.makeCompound(a)
def run():
    ps=ref('sub1').Solids()
    bat=poly(group(ps[:3]))
    obs={'case':poly(ps[9]),'base':poly(ps[19]),'opf':poly(group(ps[3:9]+ps[10:19])),
         'tray':poly(ref('board3')),'top':poly(ref('sub15')),'kicker':poly(ref('sub0'))}
    a=board.Solids()
    tx=group(a[744:])
    short=box((-3.2,88.475,Z+3.155+3.6),(15.7,7.4,7.2)).val()
    kit={'wifi':poly(tx),'short':poly(short),'camera':poly(cam),'usb':poly(lead.toCompound()),
         'stack':poly(group(a[:744]))}
    data={}
    def record(k,r):
        data[k]=r
        print(k,{n:(min(h),max(h),len(h)) for n,h in r.items()},flush=True)
        Path('research/motion.json').write_text(json.dumps(data,indent=1))
    record('fixed',scan(bat,kit,[trans(i/4) for i in range(101)]))
    opened=lambda i:trans(i,0,0,74,-70)
    poses=[trans(*battery(i)) for i in range(101)]
    record('removal',scan(bat,obs,poses))
    record('fixed_path',scan(bat,kit,poses))
    record('opened',scan(bat,kit,[opened(90).inverse()*m for m in poses]))
    other={'reserve':poly(reserve()),'battery':bat,'drib0':poly(ref('sub8')),'drib10':poly(ref('sub8').rotate((28,41,-44.5),(29,41,-44.5),10)),**{k:obs[k] for k in ['tray','case','top']},'main':poly(ref('board1')),'sub':poly(ref('board0'))}
    for name in ['wifi','usb','camera','stack']:
        record('swing_'+name,scan(kit[name],other,[opened(i) for i in range(91)]))


# Copies only. Clearance cuts represent volumes to keep free, not production parts.
def trial():
    ps=ref('sub1').Solids()
    clearance=box((0,85,-69),(83,38,46)).val()
    return dict(case=ps[9].cut(box((0,55,41),(25,32,6)).val()),
                base=ps[19].cut(box((0,40,33),(12,3,14)).val()),
                tray=ref('board3').cut(clearance),top=ref('sub15').cut(clearance),
                main=ref('board1').cut(clearance),sub=ref('board0'))

def service():
    ps=ref('sub1').Solids()
    actual=trial()
    env={k:poly(s) for k,s in actual.items()}
    env['opf']=poly(group(ps[3:9]+ps[10:19]))
    for key in ('sub0','sub2','sub3','sub5','sub6','sub8','sub12'):
        env[key]=poly(ref(key))
    env['drib10']=poly(ref('sub8').rotate((28,41,-44.5),(29,41,-44.5),10))
    bat=poly(group(ps[:3]))
    kit={'camera':poly(cam),'usb':poly(lead.toCompound()),'a7z_wifi':poly(board),
         'lid':poly(lid),'marker':poly(ref('sub18'))}
    data={}
    def record(k,r):
        data[k]=r
        print(k,{n:(min(h),max(h),len(h)) for n,h in r.items()},flush=True)
        Path('research/service.json').write_text(json.dumps(data,indent=1))
    sweep=[trans(i/2,0,0,74,-70) for i in range(181)]
    poses=[trans(*battery(i/4)) for i in range(401)]
    record('extraction',scan(bat,env,poses))
    record('open_kit',scan(bat,kit,[sweep[-1].inverse()*m for m in poses]))
    obstacles=dict(env,battery=bat,reserved=poly(reserve()))
    for name,s in kit.items():
        record('move_'+name,scan(s,obstacles,sweep))
    record('main',scan(env['main'],{k:v for k,v in env.items() if k not in ['main','tray']},[trans()]))

def export_layout():
    # Kinematic check bodies only. No production bracket or wiring harness.
    v=trial()
    kit=cq.Assembly(name="Moving_group")
    kit.add(camera).add(lead)
    kit.add(board,name="A7Z_TX20U",color=cq.Color('#289E67'))
    kit.add(lid,name='Lid',color=cq.Color(.46,.33,.81,.27))
    kit.add(ref('sub18'),name='Marker',color=cq.Color(.42,.42,.48,.18))
    out=cq.Assembly(name="Atlas_service_trial").add(kit)
    out.add(ref('SUNPADOW_6s_1400mAh'),name='Battery',color=cq.Color('#377AA2'))
    for key,shape in v.items():
        out.add(shape,name=key,color=cq.Color('#728597' if key not in ('main','sub') else '#2E8762'))
    out.add(ref('sub8'),name='Dribbler',color=cq.Color('#D69844'))
    out.export('research/Atlas_service.step')

if __name__=='__main__':
    run()
    service()
    export_layout()
