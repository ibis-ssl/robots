"""新CAN wire形式とGUIの単発初期化・期限監視を検証する。"""
import importlib.util
import math
from pathlib import Path
import struct
import sys
import _tool_paths
import unittest
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location('can_check', Path(__file__).resolve().parents[1] / 'Tool/diagnostics/can_check.py')
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


class ProtocolTest(unittest.TestCase):
    def test_usb_can_selection(self):
        ports = [SimpleNamespace(device='COM1', vid=0x0483, pid=0x374B, serial_number='STLINK'),
                 SimpleNamespace(device='COM2', vid=0x0483, pid=0x5740, serial_number='AAA1')]
        self.assertEqual(app.select_usb_can_port(None, ports), 'COM2')
        self.assertEqual(app.select_usb_can_port('COM9', ports), 'COM9')

    def test_exact_wire(self):
        self.assertEqual(app.command_line(0, .2), b't4004CDCC4C3E\r')
        self.assertEqual(app.command_line(1, 0), b't410400000000\r')
        self.assertEqual(app.homing_line(0), b't40850100000000\r')
        self.assertEqual(app.homing_line(1), b't41850100000000\r')
        self.assertEqual(app.current_limit_line(0, 1), b't40640000803F\r')
        self.assertEqual(app.angle_line(1, 1), b't41940000803F\r')

    def test_reset_and_error_display(self):
        self.assertEqual(app.reset_line(0), b't40850200000000\r')
        self.assertEqual(app.reset_line(1), b't41850200000000\r')
        for mode in range(7):
            c = self.controller()
            c.mode = 'angle'
            c.target_angle = 2.0
            c.receive((mode, 2, 0, 128, 1, 0), 1.)
            self.assertEqual(c.request('reset', None, 9.), app.reset_line(0))
            self.assertIsNone(c.tick(9.1, True))
            self.assertFalse(c.homed)
            self.assertEqual(c.target_angle, 0.0)
            self.assertFalse(c.status_fresh(9.1))
        self.assertIn('磁気エンコーダー更新停止', app.error_text(2))
        self.assertIn('未定義', app.error_text(999))
        for code in range(7):
            self.assertNotIn('未定義', app.error_text(code))

    def test_invalid_commands(self):
        for x in (math.nan, math.inf, -math.inf):
            for fn in (app.command_line, app.current_limit_line, app.angle_line):
                with self.assertRaises(ValueError):
                    fn(0, x)
        for fn, value in ((app.command_line, 1.01), (app.current_limit_line, 2.21),
                          (app.current_limit_line, -.1), (app.angle_line, math.radians(371))):
            with self.assertRaises(ValueError):
                fn(0, value)
        with self.assertRaises(ValueError):
            app.homing_line(2)

    def test_telemetry(self):
        for base, fmt, values in ((0x401, '<fi', (1.25, -2147483648)),
                                  (0x402, '<ff', (1., -2.)),
                                  (0x403, '<f', (24.,)),
                                  (0x404, '<f', (math.nan,)),
                                  (0x40B, '<BBBBHH', (3, 1, 1, 128, 0, 4)),
                                  (0x40C, '<HHf', (1, 4, .5))):
            frame = app.slcan_frame(1, base, struct.pack(fmt, *values)).rstrip(b'\r')
            decoded = app.decode(frame + b'1234', 1)
            self.assertEqual(decoded[0], base - 0x400)
            if base == 0x404:
                self.assertTrue(math.isnan(decoded[1][0]))
            else:
                self.assertEqual(decoded[1], values)
            self.assertIsNone(app.decode(frame, 0))
        for frame in (b't4038' + b'00' * 8, b't4034ZZZZZZZZ', b'T00000403400000000',
                      b't40B9' + b'00' * 9, b't403400000000XXXX'):
            self.assertIsNone(app.decode(frame, 0))

    def controller(self, flags=128):
        c = app.Controller(0, .4)
        c.receive((0, 2 if flags else 0, 0, flags, 0, 0), 1.)
        return c

    def test_homing_single_no_heartbeat_or_retry(self):
        c = self.controller(0)
        self.assertEqual(c.request('home', None, 1.), app.homing_line(0))
        for t in (1.002, 1.2, 7.):
            self.assertIsNone(c.tick(t, True))
        with self.assertRaises(ValueError):
            c.request('home', None, 1.01)
        # Reference is valid while autonomous return is still IN_PROGRESS.
        c.receive((3, 1, 1, 128, 0, 4), 1.1)
        self.assertEqual(c.request('angle', 1., 1.1), app.angle_line(0, 1.))
        self.assertEqual(c.tick(1.2, True), app.angle_line(0, 1.))

    def test_angle_explicit_stop_and_watchdog(self):
        c = self.controller()
        c.request('angle', 1., 1.)
        self.assertEqual(c.tick(1.29, True), app.angle_line(0, 1.))
        self.assertEqual(c.tick(1.31, True), app.command_line(0, 0.))
        self.assertEqual(c.mode, 'idle')
        self.assertIsNone(c.tick(1.4, True))
        c = self.controller()
        c.request('duty', -.2, 1.)
        self.assertEqual(c.tick(1.01, False), app.command_line(0, 0.))
        c = self.controller()
        c.request('angle', 1., 1.)
        self.assertEqual(c.receive((6, 3, 0, 0, 1, 4), 1.1), app.command_line(0, 0.))

    def test_sine_three_second_period_and_stop_conditions(self):
        c = self.controller()
        self.assertEqual(c.request('sine', None, 1.), app.angle_line(0, 0.))
        for elapsed, expected in ((.75, math.tau), (1.5, 0.), (2.25, -math.tau), (3., 0.)):
            now = 1. + elapsed
            c.receive((3, 2, 1, 128, 0, 0), now)
            c.tick(now, True)
            self.assertAlmostEqual(c.target_angle, expected)
            self.assertEqual(c.mode, 'sine')
        self.assertEqual(c.tick(4.31, True), app.command_line(0, 0.))
        self.assertIsNone(c.tick(4.32, True))
        for status in ((6, 3, 0, 0, 1, 4), (0, 0, 0, 0, 0, 0)):
            c = self.controller(); c.request('sine', None, 1.)
            self.assertEqual(c.receive(status, 1.1), app.command_line(0, 0.))
        c = self.controller(); c.request('sine', None, 1.)
        self.assertEqual(c.tick(1.1, False), app.command_line(0, 0.))
        c = self.controller(); c.request('sine', None, 1.)
        c.request('angle', 1.2, 1.1)
        self.assertEqual(c.tick(1.2, True), app.angle_line(0, 1.2))
        c = self.controller(); c.request('sine', None, 1.)
        c.request('reset', None, 1.1)
        self.assertEqual(c.target_angle, 0.)
        self.assertIsNone(c.tick(1.2, True))
        with self.assertRaises(ValueError):
            self.controller(0).request('sine', None, 1.)

    def test_step_angles_timing_and_stop(self):
        c=self.controller()
        self.assertEqual(c.request('step',None,1.),app.angle_line(0,0.))
        for elapsed,target in ((.999,0.),(1.,math.pi/2),(1.999,math.pi/2),
                               (2.,-math.pi/2),(3.,0.),(7.1,math.pi/2)):
            now=1.+elapsed
            c.receive((2,2,1,128,0,0),now)
            self.assertEqual(c.tick(now,True),app.angle_line(0,target))
        c.request('stop',None,8.2)
        self.assertIsNone(c.tick(8.21,True))
        for end in ('fault','reset','stale','ui','manual','reference'):
            c=self.controller();c.request('step',None,1.)
            if end=='fault':c.receive((6,3,0,0,3,4),1.1)
            elif end=='reference':c.receive((0,0,0,0,0,0),1.1)
            elif end=='reset':c.request('reset',None,1.1)
            elif end=='stale':c.tick(1.31,True)
            elif end=='ui':c.tick(1.1,False)
            else:c.request('angle',1.,1.1)
            self.assertNotEqual(c.mode,'step')
        with self.assertRaises(ValueError):self.controller(0).request('step',None,1.)

    def test_gui_reset_zeros_angle_without_enqueuing_angle_command(self):
        import queue
        import tkinter as tk
        from unittest.mock import patch, Mock
        root = tk.Tk(); root.withdraw()
        worker = app.Worker('TEST', 0, .4)
        worker.start = Mock(); worker.is_alive = lambda: True
        worker.join = Mock()
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        def check():
            widgets = list(descendants(root))
            button = lambda label: next(w for w in widgets if w.winfo_class() == 'TButton' and w.cget('text') == label)
            button('接続（受信開始）').invoke()
            angle = next(w for w in widgets if isinstance(w, tk.Scale) and float(w.cget('from')) == -370.)
            angle.set(123.)
            root.update_idletasks()
            button('MCUリセット（エラー解除）').invoke()
            root.update_idletasks()
            self.assertEqual(angle.get(), 0.)
            self.assertTrue(worker.reset_requested.is_set())
            # Run refresh once to expose accidental slider callbacks.
            worker.heartbeat = 0.
            root.after(60, root.quit)
            original_mainloop()
            self.assertTrue(worker.requests.empty())
            values = [root.getvar(w.cget('textvariable')) for w in widgets
                      if w.winfo_class() == 'TEntry' and w.cget('textvariable')]
            self.assertIn('0.0', values)
        original_mainloop = root.mainloop
        try:
            with patch.object(app.tk, 'Tk', return_value=root), patch.object(root, 'mainloop', side_effect=check), \
                    patch.object(app, 'Worker', return_value=worker), \
                    patch('serial.tools.list_ports.comports', return_value=[]), \
                    patch('sys.argv', ['can_check.py', '--port', 'TEST']):
                app.main()
        finally:
            root.destroy()

    def test_reject_unreferenced_or_faulted_motion(self):
        c = self.controller(0)
        with self.assertRaises(ValueError):
            c.request('angle', 0., 1.)
        c.receive((6, 0, 0, 0, 1, 0), 1.)
        with self.assertRaises(ValueError):
            c.request('duty', .1, 1.)
        self.assertEqual(c.request('stop', None, 1.), app.command_line(0, 0.))


if __name__ == '__main__':
    unittest.main()
