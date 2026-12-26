"""角度表示の10秒履歴、無効値、リセットを合成データで検証する。"""
import gc
import math
from pathlib import Path
import sys
import tkinter as tk
import unittest
import _tool_paths
from angle_plots import AnglePlots


class PlotTest(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.withdraw()
        self.plots=AnglePlots(self.root)
        self.addCleanup(self.close_plot)

    def close_plot(self):
        # 後続試験のワーカーでTkが解放されないよう、生成スレッドで循環参照も回収する。
        self.root.destroy()
        del self.plots, self.root
        gc.collect()

    def view(self,t):
        return dict(values={2: ((0.,math.radians(450)),t),11:((2,2,1,128,0,0),t)},
                    target_angle=math.tau,mode='angle')

    def test_history_keeps_ten_seconds_and_multiturn_angle(self):
        for i in range(241):
            t=i*.05
            self.plots.update_view(t,self.view(t))
        self.assertGreaterEqual(self.plots.history[0][0],2.)
        self.assertAlmostEqual(self.plots.history[-1][1],450.)
        self.assertAlmostEqual(self.plots.history[-1][2],360.)
        labels=[self.plots.dial.itemcget(i,'text') for i in self.plots.dial.find_all()
                if self.plots.dial.type(i)=='text']
        self.assertTrue(any('90.0°' in text and '+450.0°' in text for text in labels))

    def test_fault_keeps_diagnostic_angle_without_reference(self):
        view=self.view(1)
        view['values'][11]=((6,3,0,0,3,4),1)
        view['mode']='idle'
        self.plots.update_view(1,view)
        self.assertAlmostEqual(self.plots.history[-1][1],450.)
        self.assertIsNone(self.plots.history[-1][2])
        labels=[self.plots.dial.itemcget(i,'text') for i in self.plots.dial.find_all()
                if self.plots.dial.type(i)=='text']
        self.assertTrue(any('基準無効' in text for text in labels))

    def test_magnetic_overlay_independent_of_motor_reference(self):
        view=self.view(1)
        view['values'][2]=((math.pi/2,math.nan),1)
        view['values'][11]=((6,3,0,0,3,4),1)
        self.plots.update_view(1,view)
        needle=self.plots.dial.find_withtag('magnetic_needle')
        self.assertEqual(len(needle),1)
        x0,y0,x1,y1=self.plots.dial.coords(needle[0])
        self.assertLess(x1,x0)
        self.assertAlmostEqual(y1,y0)
        self.plots.update_view(2,view)
        self.assertFalse(self.plots.dial.find_withtag('magnetic_needle'))

    def test_magnetic_history_unwrap_and_restart_after_gap(self):
        for i,(raw,expected) in enumerate(((350,350),(5,365),(20,380),(355,355))):
            t=1+i*.05
            view=self.view(t)
            view['values'][11]=((0,0,0,0,0,0),t)
            view['values'][2]=((math.radians(raw),math.radians(100)),t)
            self.plots.update_view(t,view)
            self.assertAlmostEqual(self.plots.history[-1][3],expected)
        self.plots.update_view(2,view)
        self.assertIsNone(self.plots.history[-1][3])
        view=self.view(2.05)
        view['values'][11]=((0,0,0,0,0,0),2.05)
        view['values'][2]=((math.radians(10),0.),2.05)
        self.plots.update_view(2.05,view)
        self.assertAlmostEqual(self.plots.history[-1][3],10.)
        self.plots.clear()
        self.assertIsNone(self.plots.magnetic_previous)

    def test_alignment_once_per_initialization_preserves_later_error(self):
        def feed(t,motor,magnetic,reference):
            view=self.view(t)
            view['values'][2]=((math.radians(magnetic),math.radians(motor)),t)
            view['values'][11]=((2,2,0,128 if reference else 0,0,0),t)
            self.plots.update_view(t,view)
            return self.plots.history[-1][3]
        self.assertAlmostEqual(feed(1,450,80,True),450)
        self.assertAlmostEqual(feed(1.05,470,95,True),465)
        self.assertAlmostEqual(feed(1.10,480,100,False),470)
        self.assertAlmostEqual(feed(1.15,500,105,True),500)
        self.plots.clear()
        self.assertIsNone(self.plots.magnetic_offset)

    def test_stale_disconnected_and_clear(self):
        self.plots.update_view(1,self.view(0))
        self.assertIsNone(self.plots.history[-1][1])
        self.plots.update_view(1,self.view(1),False)
        self.assertEqual(self.plots.history[-1],(1,None,None,None))
        self.plots.clear()
        self.assertFalse(self.plots.history)


if __name__=='__main__':unittest.main()
