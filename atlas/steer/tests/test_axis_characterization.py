"""Check survey wrap/quality gates and safe axis-only setup before exercising real motors."""
import json
import math
import queue
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
import _tool_paths
from axis_characterization import AxisSurvey, SurveyLimitReached, validate_setup
import dual_v4 as d


def settings():
    axes = [dict(zip(d.FIELDS, (387286., 0., 0., -6.63, 6.63, 1, 1, 1, 1, 1, 5., 0., .025, .5)), lut=[1]*256) for _ in range(2)]
    return dict(hardware=d.HARDWARE, can_offset=16, enabled_mask=3, commissioned=1, axis=axes)


def row(raw, count, other=0):
    axis = dict(raw=raw % 65536, count=(count+2**31) % 2**32-2**31,
                sensor_age=1, spi_errors=0, current_raw=250, current_valid=0, limit_mA=500, duty=.2)
    return dict(error=0, can_active=False, axis=[axis, dict(axis, count=other, duty=0)])


class SurveyTests(unittest.TestCase):
    def survey(self, direction=1, span=80000, count_sign=-1, raw_sign=1):
        s = AxisSurvey(0, .2*direction, settings()['axis'][0], [1,2,3])
        for i in range(201):
            raw = round(span*i/200)*direction*raw_sign
            count = round(abs(raw)*387286/65536)*direction*count_sign
            s.add(row(65000+raw, 2**31-5000+count), i*.01)
        return s

    def test_wrap_and_reverse_fit_have_same_cpr_and_polarities(self):
        for direction in (-1,1):
            report = self.survey(direction).report()
            result = report['summary']
            self.assertTrue(result['cpr_accepted'])
            self.assertLess(abs(result['cpr_estimate']-387286), 1)
            self.assertEqual(result['suggested_encoder_direction'], 1)
            self.assertEqual(result['suggested_magnetic_direction'], 1)
            self.assertEqual(result['suggested_motor_direction'], 1)
            self.assertIsNone(result['max_current_mA'])

    def test_short_motion_is_a_provisional_estimate_only(self):
        result = self.survey(span=10000).report()['summary']
        self.assertTrue(result['polarity_valid'])
        self.assertFalse(result['cpr_accepted'])
        self.assertEqual(result['reason'], 'short_stroke_estimate')

    def test_opposite_wiring_is_reported_and_abort_never_accepts(self):
        s = self.survey(count_sign=1,raw_sign=-1)
        result = s.report()['summary']
        self.assertEqual(result['suggested_encoder_direction'],1)
        self.assertEqual(result['suggested_magnetic_direction'],1)
        self.assertEqual(result['suggested_motor_direction'],-1)
        self.assertFalse(s.report(False)['summary']['cpr_accepted'])

    def test_same_phase_cpr_cancels_periodic_magnetic_error(self):
        s = AxisSurvey(0,.2,settings()['axis'][0],[1,2,3])
        for i in range(401):
            true_raw = 80000*i/400
            measured_raw = round(true_raw+2000*math.sin(true_raw*2*math.pi/65536))
            s.add(row(measured_raw,round(-true_raw*387286/65536)),i*.005)
        result=s.report()['summary']
        self.assertTrue(result['cpr_accepted'])
        self.assertEqual(result['cpr_method'],'repeated_raw_phase')
        self.assertLess(abs(result['cpr_estimate']-387286),100)

    def test_stall_does_not_create_a_candidate(self):
        s = AxisSurvey(0,.2,settings()['axis'][0],[1,2,3])
        for i in range(10):s.add(row(1000,0),i*.01)
        self.assertFalse(s.report()['summary']['polarity_valid'])

    def test_travel_cap_stops_before_another_long_sweep(self):
        s=AxisSurvey(0,.2,settings()['axis'][0],[1,2,3]);s.add(row(1000,0),0)
        with self.assertRaises(ValueError):s.add(row(2000,500001),.01)

    def test_gap_sensor_error_and_other_axis_motion_abort(self):
        for change in ('gap','sensor','spi','other','output'):
            s = AxisSurvey(0,.2,settings()['axis'][0],[1,2,3]);s.add(row(1000,0),0)
            new=row(1001,-6)
            at=.01
            if change=='gap':at=.061
            if change=='sensor':new['axis'][0]['sensor_age']=20
            if change=='spi':new['axis'][0]['spi_errors']=1
            if change=='other':new['axis'][1]['count']=17
            if change=='output':new['axis'][1]['duty']=.1
            with self.assertRaises(ValueError):s.add(new,at)


class SetupTests(unittest.TestCase):
    def client(self):
        c=object.__new__(d.Client)
        c.info=dict(uid=[1,2,3],trial_guard=1)
        c.read_settings=Mock(return_value=d.pack_settings(settings()))
        c.write_settings=Mock();c.request=Mock();c.stop=Mock()
        return c

    def test_axis_only_update_invalidates_own_calibration(self):
        c=self.client()
        before,values=c.configure_axis(0,dict(counts_per_turn=389000,encoder_direction=-1))
        updated=d.unpack_settings(c.write_settings.call_args.args[0])
        self.assertEqual(updated['axis'][1],before['settings']['axis'][1])
        self.assertEqual(updated['can_offset'],16)
        self.assertEqual(updated['axis'][0]['calibrated'],0)
        self.assertEqual(updated['axis'][0]['range_measured'],0)
        self.assertEqual(updated['axis'][0]['lut'],[0]*256)
        self.assertEqual(values['encoder_direction'],-1)
        self.assertNotIn(13,[x.args[0] for x in c.request.call_args_list])
        c.stop.assert_called_once()

    def test_no_change_retains_calibration_and_explicit_save(self):
        c=self.client();c.configure_axis(1,dict(counts_per_turn=387286),save=True)
        updated=d.unpack_settings(c.write_settings.call_args.args[0])
        self.assertEqual(updated['axis'][1]['calibrated'],1)
        self.assertIn(13,[x.args[0] for x in c.request.call_args_list])

    def test_backup_precedes_failed_upload_and_stop_is_sent(self):
        c=self.client();c.write_settings.side_effect=RuntimeError('upload failed')
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'before.json'
            with self.assertRaises(RuntimeError):c.configure_axis(0,dict(encoder_direction=-1),backup_path=path)
            self.assertEqual(json.loads(path.read_text())['uid'],[1,2,3])
        c.stop.assert_called_once()

    def test_bad_settings_do_not_send(self):
        for values in (dict(counts_per_turn=100),dict(motor_direction=0),dict(magnetic_direction=math.nan),dict(kp=1)):
            with self.assertRaises(ValueError):validate_setup(values)
            c=self.client()
            with self.assertRaises(ValueError):c.configure_axis(0,values)
            c.write_settings.assert_not_called()


class GuiSurveyTests(unittest.TestCase):
    def test_worker_stops_and_finishes_bounded_segment(self):
        from dual_v4_gui import App
        app=object.__new__(App)
        app.quit=threading.Event();app.jobs=queue.Queue();app.events=queue.Queue()
        app.want_connection=False;app.connection_spec=None
        app.drive=(0,.2,.5,time.monotonic()+2)
        app.client=Mock();app.survey=Mock()
        app.survey.add.side_effect=SurveyLimitReached('limit')
        app.finish_survey=Mock(side_effect=lambda *args:app.quit.set())
        app.cleanup=Mock()
        with patch('dual_v4_gui.decoded_snapshot',return_value={}):app.work()
        app.client.stop.assert_called_once()
        app.finish_survey.assert_called_once_with(True,'travel_limit')
        self.assertIsNone(app.drive)
        app.cleanup.assert_called_once()


if __name__=='__main__':unittest.main()
