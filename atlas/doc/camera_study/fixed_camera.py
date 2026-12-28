"""Fixed camera, optional A7Z service motion."""
from battery_motion import *
from fit import Path,json
def wifi():
    # Reuse the 12 mm USB-A metal plug, estimate the plastic body.
    return box((-3.20,88.475,-13.34+7.85/2),(15.7,7.39,7.85)).val()
def ang(i):return trans(i,0,0,H,AX)
def slide(i):
    from math import tan
    theta=radians(i)
    return ang(i)*trans(0,0,2*(2*tan(theta/2)-theta))
def summary(h):
    return {k:(min(v),max(v),len(v)) for k,v in h.items()}
AX=-58.5
RAD=2
def pitch(i):
    t,y,z=battery(i)
    return .4*t,y,z
def flex(i):
    # Triangulate the bend and both tangent runs on the ribbon neutral axis.
    from math import tan
    q=radians(i)
    start=AX-RAD*tan(q/2)
    rows=[]
    for j in range(-1,18):
        row=[]
        for x,t in [(-W/2,-T/2),(W/2,-T/2),(W/2,T/2),(-W/2,T/2)]:
            if j==-1:y,z=H+t,front-x
            elif j==17:
                p=slide(i)(mr.Vector3f(X-x,H+t,rear))
                y,z=p.y,p.z
            else:
                y=H+RAD-(RAD-t)*cos(q*j/16)
                z=start+(RAD-t)*sin(q*j/16)
            row.append((X-x,y,z))
        if i>0 or j in (-1,0,17):rows.append(row)
    faces=[]
    for j in range(len(rows)-1):
        for k in range(4):
            a=4*j+k
            b=4*j+(k+1)%4
            faces.extend([[a,b,b+4],[a,b+4,a+4]])
    return mn.meshFromFacesVerts(np.array(faces,np.int32),np.array(rows,np.float32).reshape(-1,3))

def simulate():
    ps=ref('sub1').Solids()
    bat=poly(group(ps[:3]))
    a=board.Solids()
    fixed={'camera':poly(cam),'front':poly(group([*parts[:2],*parts[5:21:2],*parts[21:25]]))}
    mob={'TX20U':poly(group(a[744:])),'T3U':poly(wifi()),'stack':poly(group(a[:744])),
         'end':poly(group([*parts[2:5],*parts[6:21:2],*parts[-2:]]))}
    poses=[trans(*pitch(i/4)) for i in range(401)]
    out={}
    def log(k,r):
        out[k]=summary(r)
        print(k,out[k],flush=True)
        Path('fixed_results.json').write_text(json.dumps(out,indent=2)+'\n')
    log('fixed_tilt',scan(bat,dict(mob,**fixed,flat=flex(0)),[trans(i/4) for i in range(81)]))
    log('fixed_lift',scan(bat,dict(mob,**fixed,flat=flex(0)),poses))
    for i in (75,80,85,90):
        log('lift_'+str(i),scan(bat,mob,[slide(i).inverse()*p for p in poses]))
    main={k:poly(s) for k,s in trial().items()}
    main['optics']=poly(group(ps[3:9]+ps[10:19]))
    for k in ['sub0','sub2','sub3','sub5','sub6','sub8','sub12']:main[k]=poly(ref(k))
    panels={'lid':poly(lid),'marker':poly(ref('sub18'))}
    turn=[trans(i/2,0,0,89.5,-70) for i in range(181)]
    arms=[slide(i/2) for i in range(181)]
    for name,p in panels.items():
        log('open_'+name,scan(p,dict(main,**mob,**fixed,flat=flex(0),bat=bat),turn))
    log('out',scan(bat,dict(main,**fixed,flat=flex(90)),poses))
    log('out_lid',scan(bat,panels,[turn[-1].inverse()*p for p in poses]))
    env=dict(main,**fixed,bat=bat,reserve=poly(reserve()))
    for name,s in mob.items():
        log('swing_'+name,scan(s,env,arms))
        log('lid_'+name,scan(s,panels,[turn[-1].inverse()*p for p in arms]))
    collisions={}
    for i in range(181):
        s=flex(i/2)
        keys=scan(s,{k:v for k,v in env.items() if k!='front'},[trans()])|scan(s,{k:v for k,v in mob.items() if k!='end'},[arms[i].inverse()])|scan(s,panels,[turn[-1].inverse()])
        for k in keys:collisions.setdefault(k,[]).append(i)
    log('flex',collisions)
def export_open():
    v=trial()
    a=board.Solids()
    small=wifi()
    cq.exporters.export(group([small,a[745]]),'T3U_fit.step')
    out=cq.Assembly(name='Atlas_T3U_service')
    out.add(camera)
    out.add(lid.rotate((0,89.5,-70),(1,89.5,-70),-90),name='Lid',color=cq.Color(.46,.33,.81,.27))
    def up(s):
        return s.translate((0,0,RAD*(2-pi/2))).rotate((0,H,AX),(1,H,AX),-90)
    out.add(up(group(a[:744])),name='A7Z',color=cq.Color('#289E67'))
    out.add(up(group([small,a[745]])),name='T3U',color=cq.Color('#336890'))
    for j,s in enumerate(parts):
        if j==25:continue
        if j in [2,3,4,*range(6,21,2),26,27]:s=up(s)
        out.add(s,name='USB_'+str(j),color=cq.Color('#CB486A'))
    start=AX-RAD
    def span(u,x,t):
        return X-x,H+t,front-x+u*(start-front+x)
    def curved(u,x,t):
        return X-x,H+RAD-(RAD-t)*cos(pi*u/2),start+(RAD-t)*sin(pi*u/2)
    def rise(u,x,t):
        return X-x,H+RAD+u*(rear-AX+RAD*(2-pi/2)-RAD),AX-t
    for j,fn in enumerate([span,curved,rise]):
        s=cq.Solid.makeLoft([section(lambda x,t:fn(k/16,x,t)) for k in range(17)])
        assert s.isValid()
        out.add(s,name='Flex_'+str(j),color=cq.Color('#CB486A'))
    p,y,z=pitch(50)
    out.add(ref('SUNPADOW_6s_1400mAh').rotate((0,41,-40),(1,41,-40),-p).translate((0,y,z)),name='Battery',color=cq.Color('#377AA2'))
    for key,shape in v.items():
        out.add(shape,name=key,color=cq.Color('#728597' if key not in ('main','sub') else '#2E8762'))
    out.add(ref('sub8'),name='Dribbler',color=cq.Color('#D69844'))
    out.export('research/Atlas_fixed_camera.step')

if __name__=='__main__':
    simulate()
    export_open()
