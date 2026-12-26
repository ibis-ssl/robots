"""Qtをオフスクリーンで生成し、バックエンド結線と操作有効条件を検証する。画面操作はしない。"""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import _tool_paths
@unittest.skipUnless(importlib.util.find_spec('PySide6'), 'uv runでPySide6を用意してください')
class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        from dual_debug.gui import load_offscreen_fonts
        cls.app = QApplication.instance() or QApplication([])
        load_offscreen_fonts()

    def setUp(self):
        from dual_debug.gui import MainWindow
        self.window = MainWindow(animate=False,auto_connect=False)
        self.window.action('connect')

    def tearDown(self):
        self.window.close()

    def flush_changes(self):
        from PySide6.QtTest import QTest
        QTest.qWait(130)
        self.app.processEvents()

    def test_fault_banner_blocks_driving_and_reset_requires_new_initialisation(self):
        backend=self.window.backend
        backend.error=1;backend.fault_axis=1
        self.window.refresh()
        self.assertIn('角度センサー異常',self.window.fault_status.text())
        self.assertIn('M1',self.window.fault_status.text())
        self.assertTrue(self.window.reset_button.isEnabled())
        self.assertFalse(self.window.init_both.isEnabled())
        for card in self.window.cards:
            self.assertEqual(card.status.text(),'異常停止')
            self.assertFalse(card.duty.isEnabled())
            self.assertFalse(card.init_button.isEnabled())
        self.window.action('stop')
        self.assertEqual(backend.error,1)
        self.window.action('disconnect');self.window.action('connect')
        self.assertEqual(backend.error,1)
        self.window.reset_button.click()
        self.assertEqual(backend.error,0)
        self.assertEqual(self.window.fault_status.text(),'異常なし')
        self.assertTrue(all(not a.initialised and a.duty==0 for a in backend.axes))

    def test_startup_autoconnect_never_drives(self):
        from dual_debug.gui import MainWindow
        window=MainWindow(animate=False)
        try:
            self.app.processEvents()
            self.assertTrue(window.backend.snapshot()['connected'])
            self.assertTrue(all(a['duty']==0 for a in window.backend.snapshot()['axes']))
            self.assertEqual(window.cards[1].duty.value(),0)
        finally:window.close()

    def test_two_amp_current_limit_with_one_amp_default(self):
        card=self.window.cards[1]
        self.assertEqual(card.current.maximum(),2.0)
        self.assertEqual(card.current.value(),1.0)
        self.assertEqual(card.init_current.maximum(),2.0)
        self.assertEqual(card.init_current.value(),1.0)
        card.current.setValue(2.0)
        card.duty.setValue(10);self.flush_changes()
        self.assertEqual(self.window.backend.axes[1].current_limit,2.0)

    def test_manual_change_is_immediate_and_continues_until_zero(self):
        self.assertFalse(self.window.cards[0].target.isEnabled())
        card=self.window.cards[1]
        card.duty.setValue(15);self.flush_changes()
        self.assertEqual(self.window.backend.axes[1].duty,15)
        self.assertTrue(card.duty.isEnabled())
        self.window.backend.execute('advance',{'seconds':4})
        self.assertEqual(self.window.backend.axes[1].duty,15)
        card.duty.setValue(-10);self.flush_changes()
        self.assertEqual(self.window.backend.axes[1].duty,-10)
        card.duty.setValue(0)
        self.assertEqual(self.window.backend.axes[1].duty,0)

    def test_initialise_then_realtime_angle_and_out_of_range(self):
        self.window.action('initialize',axis=0)
        self.window.backend.execute('advance',{'seconds':3})
        self.window.refresh();card=self.window.cards[0]
        self.assertEqual(self.window.backend.axes[0].phase,'idle')
        card.target.setValue(90);self.flush_changes()
        self.assertEqual(self.window.backend.axes[0].target,90)
        self.assertTrue(card.target.isEnabled())
        card.target.setValue(470.1);self.flush_changes()
        self.assertEqual(self.window.backend.axes[0].target,90)
        self.assertIn('470',card.validation.text())

    def test_disconnect_discards_pending_edit_and_reconnect_is_idle(self):
        self.window.cards[1].duty.setValue(15)
        self.window.action('disconnect');self.flush_changes()
        self.window.action('connect');self.flush_changes()
        self.assertEqual(self.window.backend.axes[1].duty,0)
        self.assertEqual(self.window.cards[1].duty.value(),0)

    def test_neutral_quick_button_can_start_holding_same_value(self):
        self.window.action('initialize',axis=0)
        self.window.backend.execute('advance',{'seconds':3});self.window.refresh()
        self.window.cards[0].target_buttons[1].click();self.flush_changes()
        axis=self.window.backend.axes[0]
        self.assertEqual(axis.target,0)
        self.assertEqual(axis.phase,'running')
        self.assertTrue(axis.continuous)

    def test_drag_keeps_applying_before_release(self):
        from PySide6.QtTest import QTest
        card=self.window.cards[1]
        for value in range(1,13):
            card.duty.setValue(value);QTest.qWait(20)
            if value==8:self.assertGreater(self.window.backend.axes[1].duty,0)
        self.flush_changes();self.assertEqual(self.window.backend.axes[1].duty,12)

    def test_both_axes_initialise_then_angle(self):
        self.window.init_both.click()
        self.assertTrue(all(a.phase=='initialising' for a in self.window.backend.axes))
        self.window.backend.execute('advance',{'seconds':3});self.window.refresh()
        self.assertTrue(self.window.angle_both.isEnabled())
        from PySide6.QtCore import QSignalBlocker
        for card,value in zip(self.window.cards,[30,-45]):
            with QSignalBlocker(card.target):card.target.setValue(value)
        self.window.angle_both.click()
        self.assertEqual([a.target for a in self.window.backend.axes],[30,-45])
        self.assertTrue(all(a.phase=='running' for a in self.window.backend.axes))

    def test_initialisation_settings_do_not_drive_until_start(self):
        card=self.window.cards[0]
        card.init_duty.setValue(10);card.init_neutral_duty.setValue(5);card.init_current.setValue(.25)
        self.flush_changes()
        self.assertEqual(self.window.backend.axes[0].phase,'idle')
        self.assertEqual(self.window.backend.axes[0].duty,0)
        card.init_button.click()
        axis=self.window.backend.axes[0]
        self.assertEqual((axis.init_search_duty,axis.init_neutral_duty,axis.current_limit),(10,5,.25))
        self.assertFalse(card.init_duty.isEnabled())

    def test_simultaneous_initialisation_uses_each_cards_settings(self):
        for card,values in zip(self.window.cards,[(10,5,.25),(18,12,.75)]):
            card.init_duty.setValue(values[0]);card.init_neutral_duty.setValue(values[1]);card.init_current.setValue(values[2])
        self.window.init_both.click()
        self.assertEqual([(a.init_search_duty,a.init_neutral_duty,a.current_limit) for a in self.window.backend.axes],[(10,5,.25),(18,12,.75)])

    def test_can_removal_falls_back_and_stops(self):
        self.window.cards[1].duty.setValue(15);self.flush_changes()
        self.window.action('adapter',present=False)
        state=self.window.backend.snapshot()
        self.assertEqual(state['route'],'RTT')
        self.assertFalse(state['connected'])
        self.assertEqual(state['axes'][1]['duty'],0)

    def test_stop_affects_only_the_requested_axis(self):
        self.window.action('mode',axis=0,mode='manual')
        for card in self.window.cards:card.duty.setValue(15)
        self.flush_changes();self.window.action('stop',axis=0)
        self.assertEqual(self.window.backend.axes[0].duty,0)
        self.assertEqual(self.window.backend.axes[1].phase,'running')
        self.assertEqual(self.window.cards[0].duty.value(),0)


if __name__ == '__main__':unittest.main()
