"""各STEPの生成に使った形状を同じ倍率でレンダリングする。"""
from fit import pose, ref, pivot, axis
from importlib import import_module
from cadquery.occ_impl.assembly import toVTK
import vtk
import json
import cadquery as cq
from pathlib import Path

win=vtk.vtkRenderWindow()
win.SetOffScreenRendering(1)
win.SetSize(1600,1180)
win.SetMultiSamples(4)
for i,code in enumerate('EFEF'):
    name=['L180    187 deg','V186    188 deg','L180    5 deg down','L180    Side view'][i]
    k=i%2
    j=1-i//2
    if i>=2:code='E'
    model=import_module(code).build()
    for detail in (False,True):
        if detail or i>=2:
            data=json.loads(Path(code+('_low' if i>=2 else '')+'.json').read_text())
            model.loc=cq.Location(tuple(data['xyz']),(1,0,0),-data['pitch'])
            scene=cq.Assembly().add(model)
            from reserve import reserve
            scene.add(reserve(),name='Reserved',color=cq.Color(.95,.18,.07,.38))
            scene.add(ref('sub8').rotate(pivot,axis,data.get('shown_angle',10)),name='Drive',color=cq.Color('#DE9142'))
            scene.add(ref('SUNPADOW_6s_1400mAh'),name='Battery',color=cq.Color('#387FA1'))
            scene.add(ref('バッテリーボックス'),name='Case',color=cq.Color('#A0B1BC'))
        else:scene=model
        if i>=2 and not detail: continue
        ren=toVTK(scene,tolerance=.04,angularTolerance=.14)
        win.AddRenderer(ren)
        ren.SetViewport(k*.5+.002,j*.5+(.002 if detail else .255),k*.5+.498,j*.5+(.251 if detail and i<2 else .498))
        ren.SetBackground(*((.9,.93,.95) if detail else (.966,.973,.98)))
        cam=ren.GetActiveCamera()
        cam.ParallelProjectionOn()
        cam.SetViewUp(0,1,0)
        cam.SetFocalPoint(*((0,57,-21) if detail else (0,3,-6)))
        cam.SetPosition(*((172,148,-190) if detail else (70,75,-210)))
        cam.SetParallelScale(50 if detail else 23)
        if i>=2:
            cam.SetParallelScale(70 if i==2 else 51)
            cam.SetFocalPoint(0,64 if i==2 else 59,-19 if i==2 else -39)
            cam.SetPosition(*((135,125,-194) if i==2 else (-200,59,-39)))
        ren.ResetCameraClippingRange()
        if not detail or i>=2:
            txt=vtk.vtkTextActor()
            txt.SetInput(code+'    /    '+name)
            txt.GetTextProperty().SetFontSize(25)
            txt.GetTextProperty().SetBold(1)
            txt.GetTextProperty().SetColor(.07,.16,.24)
            txt.SetPosition(22,251 if i<2 else 539)
            ren.AddActor(txt)
win.Render()
out=vtk.vtkWindowToImageFilter()
out.SetInput(win)
out.Update()
writer=vtk.vtkPNGWriter()
writer.SetFileName('wide.png')
writer.SetInputConnection(out.GetOutputPort())
writer.Write()
