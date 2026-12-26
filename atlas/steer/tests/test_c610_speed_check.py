"""C610速度PI試験ツールのwire形式、デコード、制限、PI飽和を実機なしで検証する。"""
from pathlib import Path
import sys
import unittest

import _tool_paths
import c610_speed_check as speed


class C610SpeedCheckTest(unittest.TestCase):
    def test_current_command_group_one_positive(self):
        self.assertEqual(speed.current_command_line(1, 0.1),
                         b't20080064000000000000\r')

    def test_current_command_group_two_negative(self):
        self.assertEqual(speed.current_command_line(6, -0.1),
                         b't1FF80000FF9C00000000\r')

    def test_current_command_rejects_invalid_values(self):
        with self.assertRaises(ValueError):
            speed.current_command_line(0, 0.0)
        with self.assertRaises(ValueError):
            speed.current_command_line(1, 10.001)

    def test_decode_feedback_with_optional_timestamp(self):
        self.assertEqual(speed.decode_feedback(b't2018112AFF9C002800001234'),
                         (1, 0x112A, -100, 40))
        self.assertIsNone(speed.decode_feedback(b't2018FFFF000000000000'))
        self.assertIsNone(speed.decode_feedback(b'T2018112A000000280000'))

    def test_wrapped_angle_delta(self):
        self.assertEqual(speed.wrapped_angle_delta(2, 8190), 4)
        self.assertEqual(speed.wrapped_angle_delta(8190, 2), -4)

    def test_pi_saturates_and_does_not_wind_up_further(self):
        controller = speed.SpeedPI(kp=0.1, ki=1.0, current_limit=0.3)
        for _ in range(100):
            self.assertEqual(controller.step(20.0, 0.0, 0.01), 0.3)
        self.assertEqual(controller.integral, 0.0)
        self.assertLess(controller.step(0.0, 1.0, 0.01), 0.0)

    def test_nonzero_target_requires_arm(self):
        with self.assertRaisesRegex(ValueError, '--arm'):
            speed.validate_settings(target_rps=1.0, gear_ratio=3.3, current_limit=0.3,
                                    integral_limit=0.3, duration=3.0,
                                    kp=0.0005, ki=0.002, ff_static=0.0, ff_speed=0.0,
                                    ramp_rps_s=5.0, overshoot_limit_percent=1.0,
                                    arm=False)

    def test_target_rejects_excess_rotor_speed(self):
        with self.assertRaisesRegex(ValueError, 'モーター速度'):
            speed.validate_settings(target_rps=50.0, gear_ratio=5.0, current_limit=0.3,
                                    integral_limit=0.3, duration=3.0,
                                    kp=0.0005, ki=0.002, ff_static=0.0, ff_speed=0.0,
                                    ramp_rps_s=5.0, overshoot_limit_percent=1.0,
                                    arm=True)

    def test_machine_target_50_rps_is_allowed(self):
        speed.validate_settings(target_rps=50.0, gear_ratio=3.3, current_limit=1.0,
                                integral_limit=0.3, duration=7.0,
                                kp=0.0005, ki=0.002, ff_static=0.0, ff_speed=0.0,
                                ramp_rps_s=10.0, overshoot_limit_percent=1.0,
                                arm=True)

    def test_c610_current_limit_is_allowed(self):
        speed.validate_settings(target_rps=50.0, gear_ratio=3.3, current_limit=10.0,
                                integral_limit=0.05, duration=3.0,
                                kp=0.00105, ki=0.00005,
                                ff_static=0.13, ff_speed=0.0000273,
                                ramp_rps_s=0.0, overshoot_limit_percent=5.0,
                                arm=True)
        with self.assertRaisesRegex(ValueError, '10 A以下'):
            speed.validate_settings(target_rps=50.0, gear_ratio=3.3,
                                    current_limit=10.001, integral_limit=0.05,
                                    duration=3.0, kp=0.00105, ki=0.00005,
                                    ff_static=0.13, ff_speed=0.0000273,
                                    ramp_rps_s=0.0, overshoot_limit_percent=5.0,
                                    arm=True)

    def test_feedforward_and_integral_limit(self):
        controller = speed.SpeedPI(0.0, 1.0, 1.0, integral_limit=0.2,
                                   ff_static=0.1, ff_speed=0.00002)
        self.assertAlmostEqual(controller.step(1000.0, 1000.0, 0.01), 0.12)
        for _ in range(100):
            controller.step(1000.0, 900.0, 0.01)
        self.assertLessEqual(controller.integral, 0.2)
        self.assertEqual(controller.step(0.0, 0.0, 0.01), controller.integral)


if __name__ == '__main__':
    unittest.main()
