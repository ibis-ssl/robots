"""Atlas L180 5° / T2B to T1C. All dimensions in mm, provisional packaging."""
from fit import cq,ref,pose

from math import sin,cos,pi,sqrt,radians

shift=17
X=11.809726
Z=-21.494922+shift
Y=85.62
W=7
T=.18
R=.85
H=93.12
back=25
camera,cam,origin=pose('E',5,87,-72.8)
board=ref('board2').translate((0,0,shift))
lead=cq.Assembly(name='T2B_T1C')
parts=[]
def box(center,size):
    return cq.Workplane('XY').box(*size).translate(center)
def add(name,w,color,local=False):
    s=w.val() if isinstance(w,cq.Workplane) else w
    if local:s=s.rotate((0,0,0),(1,0,0),-5).translate(origin)
    lead.add(s,name=name,color=cq.Color(color))
    parts.append(s)
metal='#BBC6D4'
pcb='#3C3948'
gold='#DCAC51'
def plug():
    outer=box((0,0,0),(8.08,4.6,2.4)).edges('|Y').fillet(1.14)
    return outer.cut(box((0,0,0),(7.72,5,2.04)).edges('|Y').fillet(.96))
add('T2B_shell',plug().translate((0,9.7,-1.65)),metal,True)
add('T2B_pcb',box((0,12.4,.75),(9.4,.8,9.5)),pcb,True)
add('T1C_shell',plug().rotate((0,0,0),(1,0,0),90).translate((X,Y,Z-1.1)),metal)
add('T1C_neck',box((X,Y,Z+2.1),(8.7,2.66,1.8)).edges('|Z').fillet(.85),pcb)
add('T1C_pcb',box((X,Y,Z+6),(9,.8,6)),pcb)
for i in range(8):
    x=(i-3.5)*.81
    add('T2B_pad_'+str(i),box((x,12.84,3.9),(.44,.08,2.4)),gold,True)
    add('T1C_pad_'+str(i),box((X+x,Y+.44,Z+7.5),(.44,.08,2.4)),gold)

# Rectangular cross sections on the neutral surface. Two oblique half turns
# preserve strip width and shift the return path without an in-plane curve.
a=radians(5)
y0=origin[1]+12.4*cos(a)+5.5*sin(a)
z0=origin[2]+5.5*cos(a)-12.4*sin(a)
d=pi*R/sqrt(2)
L=H-4*R
def section(f):
    p=[cq.Vector(*f(x,t)) for x,t in [(-W/2,-T/2),(W/2,-T/2),(W/2,T/2),(-W/2,T/2)]]
    return cq.Wire.makePolygon(p,close=True)
def ribbon(name,f,n):
    s=cq.Solid.makeLoft([section(lambda x,t:f(j/n,x,t)) for j in range(n+1)],ruled=False)
    assert s.isValid(),name
    add(name,s,'#DF9940')
def rise(u,x,t):
    dz=-35-z0
    y=y0+(H-y0)*u*u*(3-2*u)+dz*sin(a)*u*(1-u)**2
    return x,y+t*cos(a*(1-u)),z0+dz*u-t*sin(a*(1-u))
ribbon('Rise',rise,6)
ribbon('Outbound',lambda u,x,t:(x,H+t,-35+u*(back+x+35)),1)
def bend(u,x,t,second=False):
    theta=u*pi
    p=(R*theta-(R+t)*sin(theta))/sqrt(2)
    q=(R*theta+(R+t)*sin(theta))/sqrt(2)
    if second:return X-d-x+q,H-3*R+(R+t)*cos(theta),back+d+x-p
    return x+p,H-R+(R+t)*cos(theta),back+x+q
ribbon('Fold_1',bend,12)
half=W/2
edge=[(d-half,back+d-half),(X-d+half,back+d-half),(X-d-half,back+d+half),(d+half,back+d+half)]
add('Bridge',cq.Workplane('XZ',origin=(0,H-2*R+T/2,0)).polyline(edge).close().extrude(T),'#DF9940')
ribbon('Fold_2',lambda u,x,t:bend(u,x,t,True),12)
ribbon('Return',lambda u,x,t:(X-x,L+t,back+x+u*(20-back-x)),1)
ribbon('Drop',lambda u,x,t:(X-x,L+(Y-L)*u*u*(3-2*u)+t,20+u*(Z+9-20)),8)
if __name__=='__main__':
    lead.export('usb.step')
    assembly=cq.Assembly(name='Atlas_USB_study')
    assembly.add(camera).add(lead)
    for name,obj,color in [('A7Z',board,'#25A474'),('Lid',ref('sub17'),'#9E8AAE'),('Battery',ref('SUNPADOW_6s_1400mAh'),'#327BBC'),('Box',ref('バッテリーボックス'),'#97A6B6'),('Dribbler',ref('sub8').rotate((28,41,-44.5),(29,41,-44.5),10),'#CB8632')]:
        assembly.add(obj,name=name,color=cq.Color(color))
    assembly.export('research/Atlas_USB.step')
