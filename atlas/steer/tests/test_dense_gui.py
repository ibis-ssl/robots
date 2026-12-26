"""高密度GUIと実機バックエンドの結線・指令非再生・異常時の操作禁止を検証する。"""
import os
import time
import unittest
os.environ['QT_QPA_PLATFORM']='offscreen'
import _tool_paths
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from dual_debug.dense_gui import DenseWindow,CurrentTrend
from dual_debug.gui import load_offscreen_fonts
from dual_debug.live import LiveBackend
from dual_debug import rpc
from test_dual_debug_live import FakeWire


class DenseGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([]);load_offscreen_fonts()

    def setUp(self):
        self.wire=FakeWire();self.backend=LiveBackend(wire_factory=lambda:self.wire)
        self.backend.execute('connect');self.window=DenseWindow(self.backend,auto_connect=False)
        self.window.show();self.app.processEvents()

    def tearDown(self):self.window.close();self.app.processEvents()

    def wait_for(self,predicate):
        end=time.monotonic()+2
        while not predicate():
            self.assertLess(time.monotonic(),end)
            QTest.qWait(20);self.app.processEvents()

    def test_startup_and_render_do_not_send_motion(self):
        for _ in range(3):self.window.refresh()
        for card in self.window.axes:
            self.assertEqual((card.mode,card.duty.value(),card.target.value()),(1,0,0))
            self.assertIsInstance(card.trend,CurrentTrend)
            self.assertEqual(card.details['ab'].text(),'1,234')
            self.assertEqual(card.details['age'].text(),'0 ms / 現在')
            self.assertEqual(card.metrics['current'].text(),'— A')
        self.assertFalse(any(op in (rpc.DUTY,rpc.LIVE_DUTY,rpc.LIVE_ANGLE,rpc.INIT) for op,_,_ in self.wire.calls))

    def test_edit_reaches_wire_and_mode_switch_stops_without_replay(self):
        card=self.window.axes[0]
        card.limit.setValue(.25);card.duty.setValue(10)
        self.wait_for(lambda:(rpc.LIVE_DUTY,0,100) in self.wire.calls)
        self.assertIn((rpc.LIVE_CONFIG,0,250),self.wire.calls)
        before=len(self.wire.calls);card.mode_group.button(0).click()
        self.wait_for(lambda:not self.window.busy_axes and self.backend.snapshot()['axes'][0]['mode']=='angle')
        self.window.refresh()
        self.assertEqual(card.mode,0)
        self.assertIn((rpc.STOP_AXIS,0,0),self.wire.calls[before:])
        self.assertFalse(any(op==rpc.LIVE_ANGLE for op,_,_ in self.wire.calls[before:]))
        self.assertFalse(card.target.isEnabled()) # No angle command before initialisation.

    def test_initialisation_sends_independent_settings(self):
        card=self.window.axes[1]
        for field,value in zip(card.init_fields,(10,5,.25)):field.setValue(value)
        card.initialise.click()
        self.wait_for(lambda:any(op==rpc.INIT for op,_,_ in self.wire.calls))
        packed=rpc.pack_init_config(dict(search_duty=10,neutral_duty=5,current=.25))
        self.assertIn((rpc.INIT_CONFIG,1,packed),self.wire.calls)
        self.assertFalse(any(op==rpc.INIT and axis==0 for op,axis,_ in self.wire.calls))

    def test_angle_edit_reaches_wire_only_after_initialisation(self):
        self.wire.axes[0]['initialised']=True
        self.wait_for(lambda:self.backend.snapshot()['axes'][0]['initialised'])
        self.window.axes[0].mode_group.button(0).click()
        self.wait_for(lambda:not self.window.busy_axes and self.backend.snapshot()['axes'][0]['mode']=='angle')
        self.window.refresh();card=self.window.axes[0]
        self.assertTrue(card.target.isEnabled())
        card.target.setValue(15)
        self.wait_for(lambda:(rpc.LIVE_ANGLE,0,15000) in self.wire.calls)
        self.assertIn((rpc.LIVE_CONFIG,0,1000),self.wire.calls)

    def test_common_duty_limit_is_editable_before_initialisation_without_starting(self):
        card=self.window.axes[0];card.mode_group.button(0).click()
        self.wait_for(lambda:not self.window.busy_axes and card.mode==0)
        self.assertTrue(card.duty.isEnabled());self.assertEqual(card.duty.value(),20)
        card.duty.setValue(5)
        self.wait_for(lambda:(rpc.ANGLE_CONFIG,0,50) in self.wire.calls)
        self.assertEqual(card.position_limit.value(),5)
        self.assertFalse(any(op in (rpc.INIT,rpc.LIVE_ANGLE,rpc.LIVE_DUTY) for op,_,_ in self.wire.calls))
        card.initialise.click()
        self.wait_for(lambda:any(op==rpc.INIT for op,_,_ in self.wire.calls))
        packed=rpc.pack_init_config(dict(search_duty=15,neutral_duty=5,current=1))
        self.assertIn((rpc.INIT_CONFIG,0,packed),self.wire.calls)

    def test_limit_change_during_angle_hold_does_not_resend_target(self):
        self.wire.axes[0]['initialised']=True
        self.wait_for(lambda:self.backend.snapshot()['axes'][0]['initialised'])
        card=self.window.axes[0];card.mode_group.button(0).click()
        self.wait_for(lambda:not self.window.busy_axes and card.mode==0)
        card.target.setValue(10)
        self.wait_for(lambda:(rpc.LIVE_ANGLE,0,10000) in self.wire.calls)
        count=sum(op==rpc.LIVE_ANGLE for op,_,_ in self.wire.calls)
        card.duty.setValue(3)
        self.wait_for(lambda:(rpc.ANGLE_CONFIG,0,30) in self.wire.calls)
        self.assertEqual(sum(op==rpc.LIVE_ANGLE for op,_,_ in self.wire.calls),count)
        self.assertEqual(card.position_limit.value(),3)
        self.assertEqual(self.wire.axes[1]['angle_limit'],200)

    def test_fault_cancels_queued_edit_and_shows_actual_fault(self):
        card=self.window.axes[0];card.duty.setValue(12)
        with self.backend._lock:
            self.backend._state.update(error=1,fault_axis=1)
        self.window.refresh()
        self.assertFalse(card.pending)
        self.assertIn('M1',self.window.alarm_title.text())
        self.assertIn('センサー異常',self.window.alarm_title.text())
        self.assertIn('未記録',self.window.detail_rows['detected'].text())
        self.assertTrue(self.window.reset.isEnabled())
        self.assertFalse(card.duty.isEnabled())
        QTest.qWait(130)
        self.assertFalse(any(op==rpc.LIVE_DUTY for op,_,_ in self.wire.calls))

    def test_disconnect_discards_edit_and_does_not_replay_on_reconnect(self):
        card=self.window.axes[0];card.duty.setValue(12)
        self.backend.execute('disconnect');self.window.refresh()
        self.assertFalse(card.pending);self.assertEqual(card.duty.value(),0)
        self.backend.execute('connect');QTest.qWait(150);self.window.refresh()
        self.assertFalse(any(op==rpc.LIVE_DUTY for op,_,_ in self.wire.calls))
