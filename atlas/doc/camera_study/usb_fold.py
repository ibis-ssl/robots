"""Atlas L180 5° / T2B to T1C. All dimensions in mm, provisional packaging."""
from fit import cq,ref,pose

from math import sin,cos,pi,sqrt,radians

# Optional mount tuple supplied by a study via runpy.run_path.
tilt,ceiling,nose,shift=globals().get("mount",(5,87,-72.8,5))
X=11.809726
Z=-21.494922+shift
Y=85.62
W=7
T=.18
R=.95
H=93.85
front=globals().get("fold_front",-64.65)
camera,cam,origin=pose('E',tilt,ceiling,nose)
board=ref('board2').translate((0,0,shift))
lead=cq.Assembly(name='T2B_T1C')
parts=[]
def box(center,size):
    return cq.Workplane('XY').box(*size).translate(center)
def add(name,w,color,local=False):
    s=w.val() if isinstance(w,cq.Workplane) else w
    if local:s=s.rotate((0,0,0),(1,0,0),-tilt).translate(origin)
    lead.add(s,name=name,color=cq.Color(color))
    parts.append(s)
metal='#BBC6D4'
pcb='#3C3948'
gold='#DCAC51'
def plug():
    outer=box((0,0,0),(8.08,4.6,2.4)).edges('|Y').fillet(1.14)
    return outer.cut(box((0,0,0),(7.72,5,2.04)).edges('|Y').fillet(.96))
add('T2B_shell',plug().translate((0,9.7,-1.65)),metal,True)
add('T2B_pcb',box((0,12.4,-4.05),(9.4,.8,9.5)),pcb,True)
add('T1C_shell',plug().rotate((0,0,0),(1,0,0),90).translate((X,Y,Z-1.1)),metal)
add('T1C_neck',box((X,Y,Z+2.1),(8.7,2.66,1.8)).edges('|Z').fillet(.85),pcb)
add('T1C_pcb',box((X,Y,Z+6),(9,.8,6)),pcb)
for i in range(8):
    x=(i-3.5)*.81
    add('T2B_pad_'+str(i),box((x,12.84,-7.2),(.44,.08,2.4)),gold,True)
    add('T1C_pad_'+str(i),box((X+x,Y+.44,Z+7.5),(.44,.08,2.4)),gold)

# Rectangular cross sections on the neutral surface. Two oblique half turns
# preserve strip width and shift the return path without an in-plane curve.
a=radians(tilt)
y0=origin[1]+12.4*cos(a)-8.8*sin(a)
z0=origin[2]-8.8*cos(a)-12.4*sin(a)
d=pi*R/sqrt(2)
L=H-4*R
def section(f):
    p=[cq.Vector(*f(x,t)) for x,t in [(-W/2,-T/2),(W/2,-T/2),(W/2,T/2),(-W/2,T/2)]]
    return cq.Wire.makePolygon(p,close=True)
def ribbon(name,f,n):
    s=cq.Solid.makeLoft([section(lambda x,t:f(j/n,x,t)) for j in range(n+1)],ruled=False)
    assert s.isValid(),name
    add(name,s,'#DF9940')
# Mirror both 45-degree folds to the camera end. Flat run on top,
# one cylindrical return bend aligned with the USB-C socket at the back.
def exit_plug(u,x,t):
    dz=front-x-z0
    return x,y0+(L-y0)*u*u*(3-2*u)+dz*sin(a)*u*(1-u)**2+t*cos(a*(1-u)),z0+u*dz-t*sin(a*(1-u))
ribbon('Exit',exit_plug,7)
def bend(u,x,t,second=False):
    theta=u*pi
    p=(R*theta-(R+t)*sin(theta))/sqrt(2)
    q=(R*theta+(R+t)*sin(theta))/sqrt(2)
    if second:return X-d-x+q,L+3*R-(R+t)*cos(theta),front-d-x+p
    return x+p,L+R-(R+t)*cos(theta),front-x-q
ribbon('Front_fold_1',bend,14)
half=W/2
edge=[(d-half,front-d+half),(X-d+half,front-d+half),(X-d-half,front-d-half),(d+half,front-d-half)]
add('Bridge',cq.Workplane('XZ',origin=(0,L+2*R+T/2,0)).polyline(edge).close().extrude(T),'#DF9940')
ribbon('Front_fold_2',lambda u,x,t:bend(u,x,t,True),14)
rear=Z+10
radius=(H-Y)/2
ribbon('Run',lambda u,x,t:(X-x,H+t,front-x+u*(rear-front+x)),1)
ribbon('Rear_turn',lambda u,x,t:(X-x,H-radius+(radius+t)*cos(pi*u),rear+(radius+t)*sin(pi*u)),16)
ribbon('Tail',lambda u,x,t:(X-x,Y+t,rear-u),1)
lid=ref('sub17').cut(box((6,92,-63),(23,12,16)).val())
if __name__=='__main__':
    cq.exporters.export(lid,'lid_fold.step')
    lead.export('usb_fold.step')
    assembly=cq.Assembly(name='Atlas_USB_study')
    assembly.add(camera).add(lead)
    for name,obj,color in [('A7Z',board,'#25A474'),('Lid',lid,'#9E8AAE'),('Battery',ref('SUNPADOW_6s_1400mAh'),'#327BBC'),('Box',ref('バッテリーボックス'),'#97A6B6'),('Dribbler',ref('sub8').rotate((28,41,-44.5),(29,41,-44.5),10),'#CB8632')]:
        assembly.add(obj,name=name,color=cq.Color(color))
    assembly.export('research/Atlas_USB_fold.step')
