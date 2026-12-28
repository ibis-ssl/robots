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
for i,code in enumerate('ABCD'):
    name=['ELP  V90','ELP  V100','ELP  V83','TideSense'][i]
    k=i%2
    j=1-i//2
    model=import_module(code).build()
    for detail in (False,True):
        if detail:
            data=json.loads(Path(code+'.json').read_text())
            model.loc=cq.Location(tuple(data['xyz']),(1,0,0),-data['pitch'])
            scene=cq.Assembly().add(model)
            scene.add(ref('sub8').rotate(pivot,axis,data['shown_angle']),name='Drive',color=cq.Color('#DE9142'))
            scene.add(ref('SUNPADOW_6s_1400mAh'),name='Battery',color=cq.Color('#387FA1'))
            scene.add(ref('バッテリーボックス'),name='Case',color=cq.Color('#A0B1BC'))
        else:scene=model
        ren=toVTK(scene,tolerance=.04,angularTolerance=.14)
        win.AddRenderer(ren)
        ren.SetViewport(k*.5+.002,j*.5+(.002 if detail else .255),k*.5+.498,j*.5+(.251 if detail else .498))
        ren.SetBackground(*((.9,.93,.95) if detail else (.966,.973,.98)))
        cam=ren.GetActiveCamera()
        cam.ParallelProjectionOn()
        cam.SetViewUp(0,1,0)
        cam.SetFocalPoint(*((0,57,-21) if detail else (0,3,-6)))
        cam.SetPosition(*((172,148,-190) if detail else (70,75,-210)))
        cam.SetParallelScale(50 if detail else 23)
        ren.ResetCameraClippingRange()
        if not detail:
            txt=vtk.vtkTextActor()
            txt.SetInput(code+'    /    '+name)
            txt.GetTextProperty().SetFontSize(25)
            txt.GetTextProperty().SetBold(1)
            txt.GetTextProperty().SetColor(.07,.16,.24)
            txt.SetPosition(22,251)
            ren.AddActor(txt)
win.Render()
out=vtk.vtkWindowToImageFilter()
out.SetInput(win)
out.Update()
writer=vtk.vtkPNGWriter()
writer.SetFileName('preview.png')
writer.SetInputConnection(out.GetOutputPort())
writer.Write()
