"""2基板のCAN応答分離、RTT排他共有、GUIの操作分離と全停止をハードなしで検証する。"""
import argparse
import io
import json
import os
import queue
import struct
import threading
import time
import unittest
from unittest.mock import Mock, patch
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import _tool_paths
import can
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from dual_debug import probe, rpc
from dual_debug.board_connections import discover_can_routes
from dual_debug.shared_can import SharedCanBus
from dual_debug.multi_board import MultiBoardWindow, board_options, create_window
from dual_debug.model import MockBackend, CommandError
from dual_debug.multi_backend import MultiBackend
from dual_debug.cli import main as cli_main
from dual_debug.recorder import NullRecorder


class EchoBus:
    def __init__(self, **kwargs):
        self.incoming = queue.Queue(); self.closed = False

    def send(self, message, timeout):
        magic, op, tag, seq, value = struct.unpack('<BBBBI', message.data)
        self.incoming.put(can.Message(arbitration_id=message.arbitration_id+1,
                                     is_extended_id=False,
                                     data=struct.pack('<BBBBI', magic, op|0x80, tag, seq, value)))

    def recv(self, timeout):
        try:return self.incoming.get(timeout=timeout)
        except queue.Empty:return None

    def shutdown(self):self.closed = True


class CanDiscoveryTests(unittest.TestCase):
    def test_routes_follow_flash_ids_and_accept_shared_or_split_channels(self):
        cases = (
            ({('COM12', 0): 1}, [(None, 0), ('COM12', 0)], {0}),
            ({('COM12', 0): 0, ('COM12', 16): 1}, [('COM12', 0), ('COM12', 16)], set()),
            ({('COM12', 0): 1, ('COM46', 0): 0}, [('COM46', 0), ('COM12', 0)], set()),
            ({('COM12', 0): 0, ('COM46', 16): 0, ('COM46', 0): 1}, [(None, 0), ('COM46', 0)], {0}),
        )
        for boards, expected_routes, expected_unavailable in cases:
            with self.subTest(boards=boards):
                channels = sorted({channel for channel, _ in boards})
                wires = []

                def open_wire(channel, offset):
                    wire = Mock()
                    if (channel, offset) in boards:
                        wire.call.return_value = boards[channel, offset]
                    else:
                        wire.connect.side_effect = TimeoutError
                    wires.append(wire)
                    return wire

                with patch('dual_debug.atlas_protocol.MaintenanceWire', side_effect=open_wire):
                    routes, unavailable = discover_can_routes(channels)
                self.assertEqual(routes, expected_routes)
                self.assertEqual(set(unavailable), expected_unavailable)
                self.assertEqual(len(wires), 2 * len(channels))
                for wire in wires:
                    wire.close.assert_called_once_with()
                    if wire.call.called:
                        wire.call.assert_called_once_with(rpc.BOARD, value=20)


class SharedBusTests(unittest.TestCase):
    def test_latest_subscription_keeps_only_the_newest_of_each_id(self):
        physical = EchoBus()
        parent = SharedCanBus('COM99', 0, Mock(return_value=physical), identifiers=(0x230,))
        child = parent.subscribe_latest((0x201, 0x202))
        try:
            for identifier, payload in ((0x201, b'a'), (0x202, b'b'), (0x201, b'c'), (0x230, b'd')):
                physical.incoming.put(can.Message(arbitration_id=identifier, is_extended_id=False, data=payload))
            self.assertEqual(parent.recv(.2).arbitration_id, 0x230)
            latest = {frame.arbitration_id: (bytes(frame.data), count) for _, frame, count in child.read_latest()}
            self.assertEqual(latest, {0x201: (b'c', 2), 0x202: (b'b', 1)})
            self.assertEqual(list(child.read_latest()), [])
        finally:
            child.shutdown()
            parent.shutdown()

    def test_normal_feedback_is_separate_and_error_is_broadcast(self):
        physical=EchoBus();factory=Mock(return_value=physical)
        a=SharedCanBus('COM99',0,factory,identifiers=[0,0x230,0x510])
        b=SharedCanBus('COM99',16,factory,identifiers=[0,0x232,0x512])
        try:
            for identifier in (0x230,0x232,0):
                physical.incoming.put(can.Message(arbitration_id=identifier,is_extended_id=False,data=bytes(8)))
            self.assertEqual([a.recv(.2).arbitration_id for _ in (0,1)],[0x230,0])
            self.assertEqual([b.recv(.2).arbitration_id for _ in (0,1)],[0x232,0])
            self.assertIsNone(a.recv(.01));self.assertIsNone(b.recv(.01))
            a.shutdown();self.assertFalse(physical.closed)
            physical.incoming.put(can.Message(arbitration_id=0x512,is_extended_id=False,data=bytes(8)))
            self.assertEqual(b.recv(.2).arbitration_id,0x512)
        finally:a.shutdown();b.shutdown()

    def test_can_wire_connect_uses_shared_adapter(self):
        physical=EchoBus();factory=Mock(return_value=physical)
        a=rpc.CanWire('COM98',0,factory);b=rpc.CanWire('COM98',16,factory)
        a.session=Mock();b.session=Mock()
        try:
            a.connect();b.connect()
            self.assertEqual(a.call(rpc.DUTY,value=15),15)
            self.assertEqual(b.call(rpc.DUTY,value=25),25)
            a.close();self.assertFalse(physical.closed)
            self.assertEqual(b.call(rpc.DUTY,value=35),35)
            factory.assert_called_once()
        finally:a.close();b.close()

    def test_interleaved_boards_share_one_adapter_and_disconnect_independently(self):
        physical = EchoBus(); factory = Mock(return_value=physical)
        first = SharedCanBus('COM99', 0, factory)
        second = SharedCanBus('com99', 16, factory)
        try:
            a, b = rpc.CanWire('COM99'), rpc.CanWire('COM99',16)
            a.bus, b.bus = first, second
            results = [[], []]
            def run(wire, slot):
                for i in range(40):results[slot].append(wire.call(rpc.DUTY,slot,1000*slot+i))
            threads = [threading.Thread(target=run,args=(a,0)),threading.Thread(target=run,args=(b,1))]
            for t in threads:t.start()
            for t in threads:t.join(3)
            self.assertEqual(results,[list(range(40)),list(range(1000,1040))])
            factory.assert_called_once()
            first.shutdown(); self.assertFalse(physical.closed)
            self.assertEqual(b.call(rpc.INFO,value=9),9)
        finally:first.shutdown(); second.shutdown()
        self.assertTrue(physical.closed)

    def test_duplicate_board_rejected_without_closing_existing(self):
        physical = EchoBus(); factory = Mock(return_value=physical)
        bus = SharedCanBus('COM99',0,factory)
        try:
            with self.assertRaises(CommandError):SharedCanBus('COM99',0,factory)
            self.assertFalse(physical.closed)
        finally:bus.shutdown()

    def test_receiver_failure_reaches_both_boards(self):
        physical = EchoBus(); factory = Mock(return_value=physical)
        a=SharedCanBus('COM99',0,factory);b=SharedCanBus('COM99',16,factory)
        try:
            a.hub.error = OSError('adapter disconnected')
            for bus in (a,b):
                with self.assertRaises(ConnectionError):bus.recv(.001)
        finally:a.shutdown();b.shutdown()


class ProbeSharingTests(unittest.TestCase):
    def test_distinct_serials_share_workspace_lease_until_last_close(self):
        underlying=Mock()
        with patch.object(probe,'debug_lease',return_value=underlying) as acquire:
            a=probe._acquire_probe('ABC');b=probe._acquire_probe('DEF')
            try:
                self.assertIsNotNone(a);self.assertIsNotNone(b)
                self.assertIsNone(probe._acquire_probe('abc'))
                self.assertIsNone(probe._acquire_probe(''))
                acquire.assert_called_once()
                a.close();underlying.close.assert_not_called()
            finally:a.close();b.close()
            underlying.close.assert_called_once()


class MultiBackendTests(unittest.TestCase):
    def test_cli_json_shell_routes_board_and_keeps_global_stop(self):
        boards=[MockBackend(),MockBackend()]
        for b in boards:b.recorder=NullRecorder()
        commands='\n'.join(json.dumps(c) for c in [
            {'op':'connect'},
            {'op':'realtime','board':1,'axis':0,'mode':'manual','value':10,'current':.25},
            {'op':'status'}, {'op':'stop'}, {'op':'status'}])
        output=io.StringIO()
        with patch('dual_debug.multi_backend.create_backend',side_effect=boards), \
             patch('dual_debug.recorder.SessionRecorder',return_value=NullRecorder()), \
             patch('sys.stdin',io.StringIO(commands)), patch('sys.stdout',output):
            self.assertEqual(cli_main(['--boards','2','--transport','mock','shell']),0)
        rows=[json.loads(line) for line in output.getvalue().splitlines()]
        self.assertTrue(all(r['ok'] for r in rows))
        snapshots=rows[2]['result']['boards']
        self.assertEqual(snapshots[0]['axes'][0]['duty'],0)
        self.assertEqual(snapshots[1]['axes'][0]['duty'],10)
        self.assertTrue(all(b['axes'][0]['duty']==0 for b in rows[4]['result']['boards']))

    def test_cli_dispatch_requires_board_for_axis_commands(self):
        boards=[MockBackend(),MockBackend()];backend=MultiBackend(boards)
        try:
            backend.execute('connect')
            with self.assertRaises(CommandError):backend.execute('realtime',dict(axis=0,mode='manual',value=10,current=.25))
            backend.execute('realtime',dict(board=1,axis=0,mode='manual',value=10,current=.25))
            self.assertEqual(boards[0].snapshot()['axes'][0]['duty'],0)
            self.assertEqual(boards[1].snapshot()['axes'][0]['duty'],10)
            self.assertEqual(len(backend.execute('status')['boards']),2)
            backend.execute('stop')
            self.assertEqual(boards[1].snapshot()['axes'][0]['duty'],0)
        finally:backend.close()

    def test_stop_attempts_other_board_after_first_fails(self):
        first=Mock();first.execute.side_effect=CommandError('disconnected')
        second=Mock();backend=MultiBackend([first,second])
        with self.assertRaises(CommandError):backend.execute('stop')
        second.execute.assert_called_once_with('stop',{})


class TwoBoardGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.backends=[MockBackend(automatic_test=False),MockBackend(automatic_test=False)]
        for b in self.backends:b.execute('connect')
        self.window=MultiBoardWindow(self.backends,auto_connect=False)
        self.window.show();self.app.processEvents()

    def tearDown(self):self.window.close();self.app.processEvents()

    def test_startup_connects_only_the_detected_board(self):
        args = argparse.Namespace(snapshot=None, transport='can', channel=None, channel2=None,
                                  offset=16, offset2=0, host='localhost', port=19021, port2=19031,
                                  serial='', serial2='', log_dir=None)
        backends = [MockBackend(), MockBackend()]
        for backend in backends:
            backend.recorder = NullRecorder()
        with patch('dual_debug.multi_board.detect', return_value={'adapters': [{'channel': 'COM46'}]}), \
             patch('dual_debug.multi_board.discover_can_routes',
                   return_value=([(None, 0), ('COM46', 16)], {0: 'not found'})), \
             patch('dual_debug.multi_board.create_backend', side_effect=backends) as create:
            window = create_window(args)
        try:
            window.show()
            end = time.monotonic() + 1
            while time.monotonic() < end and not backends[1].snapshot()['connected']:
                QTest.qWait(20)
            self.assertEqual([(call.kwargs['channel'], call.kwargs['offset'], call.kwargs['board_id'])
                              for call in create.call_args_list], [(None, 0, 0), ('COM46', 16, 1)])
            self.assertFalse(backends[0].snapshot()['connected'])
            self.assertTrue(backends[1].snapshot()['connected'])
            self.assertFalse(window.panes[0].connect_button.isEnabled())
            self.assertFalse(window.common.initialize.isEnabled())
            window.panes[1].refresh()
            self.assertTrue(window.panes[1].init_both.isEnabled())
        finally:
            window.close()
            self.app.processEvents()

    def test_tab_switch_never_drives_and_commands_stay_on_selected_board(self):
        for i in (1,0,1):self.window.tabs.setCurrentIndex(i);self.app.processEvents()
        for b in self.backends:
            self.assertTrue(all(a['duty']==0 for a in b.snapshot()['axes']))
        self.backends[0].execute('realtime',dict(axis=0,mode='manual',value=10,current=.25))
        self.assertEqual(self.backends[1].snapshot()['axes'][0]['duty'],0)
        self.assertFalse(self.window.panes[0].route.isEnabled())

    def test_c610_stops_without_resetting_the_speed_widgets(self):
        pane = self.window.common.driving
        pane.slider.setValue(1345)
        active = dict(active=(0,), feedback={}, target=9., currents={}, message='駆動許可')
        stopped = dict(active=(), feedback={}, target=0., currents={}, message='C610の帰還がありません')
        with patch.object(self.window.drive, 'snapshot', side_effect=(active, stopped)):
            pane.refresh()
            pane.refresh()
        self.assertEqual(pane.target.value(), 13.45)
        self.assertEqual(pane.slider.value(), 1345)
        self.assertIn(stopped['message'], pane.status.text())
        self.assertFalse(pane.stop.isEnabled())

    def test_escape_and_window_close_stop_both_boards(self):
        for b in self.backends:b.execute('realtime',dict(axis=0,mode='manual',value=10,current=.25))
        self.window.activateWindow();self.window.panes[1].axes[0].duty.setFocus();QTest.qWait(30)
        QTest.keyClick(self.window.panes[1].axes[0].duty,Qt.Key.Key_Escape)
        end=time.monotonic()+2
        while any(b.snapshot()['axes'][0]['duty'] for b in self.backends) and time.monotonic()<end:
            QTest.qWait(20)
        self.assertTrue(all(b.snapshot()['axes'][0]['duty']==0 for b in self.backends))
        self.window.close()
        self.assertTrue(all(pane.closing for pane in self.window.panes))
        self.assertTrue(all(b.snapshot()['axes'][0]['duty']==0 for b in self.backends))

    def test_connection_validation(self):
        args=argparse.Namespace(snapshot=None,transport='rtt',channel=None,channel2=None,
            offset=0,offset2=16,host='localhost',port=19021,port2=19031,serial='A',serial2='B')
        self.assertEqual(board_options(args)[1]['serial'],'B')
        args.serial2='A'
        with self.assertRaises(ValueError):board_options(args)
        args.serial2='B';args.port2=19022
        with self.assertRaises(ValueError):board_options(args)

    def test_common_tab_initializes_and_applies_one_angle_to_all_four_axes(self):
        common = self.window.common
        self.window.tabs.setCurrentWidget(common)
        self.assertFalse(common.angle.isEnabled())
        self.assertTrue(common.initialize.isEnabled())
        common.initialize.click()
        self.assertTrue(all(a['phase'] == 'initialising' for b in self.backends for a in b.snapshot()['axes']))
        for b in self.backends:
            b.execute('advance', {'seconds': 2.1})
        common.refresh()
        self.assertIsNone(common.active)
        self.assertTrue(common.slider.isEnabled())
        common.slider.setValue(125)
        self.assertEqual(common.angle.value(), 12.5)
        common.current.setValue(.5)
        self.assertTrue(all(a['phase'] == 'idle' for b in self.backends for a in b.snapshot()['axes']))
        QTest.qWait(170)
        self.assertTrue(all(a['target'] == 12.5 and a['current_limit'] == .5
                            for b in self.backends for a in b.snapshot()['axes']))
        common.current.setValue(.4)
        QTest.qWait(170)
        self.assertTrue(all(a['target'] == 12.5 and a['current_limit'] == .4
                            for b in self.backends for a in b.snapshot()['axes']))
        common.quick_angles[1].click()
        QTest.qWait(170)
        self.assertTrue(all(a['target'] == 0 for b in self.backends for a in b.snapshot()['axes']))
        self.backends[1].execute('disconnect')
        common.refresh()
        QTest.qWait(50)
        self.assertTrue(all(a['phase'] == 'idle' for a in self.backends[0].snapshot()['axes']))

    def test_pending_common_edit_is_cancelled_on_stop_and_tab_change(self):
        common = self.window.common
        common.initialize.click()
        for b in self.backends:
            b.execute('advance', {'seconds': 2.1})
        common.refresh()
        common.angle.setValue(10)
        self.assertTrue(common.edit_timer.isActive())
        self.window.stop_all()
        self.assertFalse(common.edit_timer.isActive())
        QTest.qWait(170)
        self.assertTrue(all(a['phase'] == 'idle' for b in self.backends for a in b.snapshot()['axes']))
        common.refresh()
        common.angle.setValue(20)
        self.assertTrue(common.edit_timer.isActive())
        self.window.tabs.setCurrentIndex(0)
        self.assertFalse(common.edit_timer.isActive())
        self.window.tabs.setCurrentWidget(common)
        QTest.qWait(170)
        self.assertTrue(all(a['phase'] == 'idle' for b in self.backends for a in b.snapshot()['axes']))

    def test_common_tab_prechecks_both_boards_and_stops_after_a_rejection(self):
        common = self.window.common
        self.backends[1].execute('disconnect')
        common.send('initialize_both')
        self.assertTrue(all(a['phase'] == 'idle' for a in self.backends[0].snapshot()['axes']))
        self.backends[1].execute('connect')
        original = self.backends[1].execute

        def reject_initialize(operation, args=None):
            if operation == 'initialize_both':
                raise CommandError('rejected')
            return original(operation, args)

        with patch.object(self.backends[1], 'execute', side_effect=reject_initialize):
            common.send('initialize_both')
            QTest.qWait(50)
        self.assertTrue(all(a['phase'] == 'idle' for b in self.backends for a in b.snapshot()['axes']))
        self.assertIn('ID 1', common.status.text())


if __name__=='__main__':unittest.main()
