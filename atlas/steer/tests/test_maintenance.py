"""RTT分割受信、設定検証、手動校正の合成計測テスト。"""
import math
from pathlib import Path
import struct
import sys
import unittest
import _tool_paths
from maintenance_protocol import Decoder, encode, pack_settings, unpack_settings, fit_calibration, corrected_raw, zero_at, fit_automatic_calibration, automatic_fit_indices


def defaults():
    return dict(can_offset=0,zero_trim_rad=0.0,counts_per_turn=387286.0,
                magnetic_direction=1,calibrated=0,lut=[0]*256,mechanical_zero_rad=0.0,
                left_end_rad=0.0,right_end_rad=0.0,range_measured=0)


def samples(direction=1, extent=3.8):
    result=[]
    angles=[-extent+2*extent*i/2499 for i in range(2500)]
    angles+=list(reversed(angles))
    for i,theta in enumerate(angles):
        ideal=theta*65536/math.tau
        raw=round(ideal+600*math.sin(theta))&65535
        count=round(direction*theta*387286/math.tau)
        result.append((i*5,count,raw,raw,i+1,0))
    return result


class MaintenanceTest(unittest.TestCase):
    def test_fragment_resync_crc(self):
        decoder=Decoder();frame=encode(5,123,b"abc")
        corrupt=bytearray(frame);corrupt[-1]^=1
        output=[]
        for byte in b"noiseSM"+bytes(corrupt)+frame:
            output+=decoder.feed(bytes([byte]))
        self.assertEqual(output,[(5,123,b"abc")])

    def test_settings_roundtrip_and_constraints(self):
        s=defaults();self.assertEqual(len(pack_settings(s)),552)
        self.assertEqual(unpack_settings(pack_settings(s)),s)
        for key,value in (("can_offset",1),("counts_per_turn",math.nan),("zero_trim_rad",math.inf),("magnetic_direction",0)):
            with self.assertRaises(ValueError):pack_settings(dict(s,**{key:value}))
        expanded = dict(s, range_measured=1, left_end_rad=-math.radians(600), right_end_rad=math.radians(600))
        pack_settings(expanded)
        with self.assertRaises(ValueError):
            pack_settings(dict(expanded, right_end_rad=math.radians(660)))
        s["lut"][1]=-256
        with self.assertRaises(ValueError):pack_settings(s)

    def test_legacy_and_automatic_neutral(self):
        s=defaults()
        self.assertEqual(unpack_settings(pack_settings(s)[:536]),s)
        s["zero_trim_rad"]=0.12
        result=fit_automatic_calibration(samples(extent=6.4),s,12345,400000,-400000,0)
        angle=result["magnetic_direction"]*corrected_raw(12345,result)*math.tau/65536+result["mechanical_zero_rad"]
        self.assertAlmostEqual((angle+math.pi)%math.tau-math.pi,0)
        shifted=fit_automatic_calibration(samples(extent=6.4),s,12345,400000,-400000,0,neutral_sample_count=1000)
        expected=-1000*math.tau/shifted["counts_per_turn"]
        self.assertAlmostEqual(shifted["mechanical_zero_rad"]-result["mechanical_zero_rad"],expected)
        self.assertEqual(result["zero_trim_rad"],0.12)
        self.assertLess(result["left_end_rad"],0)
        self.assertGreater(result["right_end_rad"],0)
        self.assertEqual(result["range_measured"],1)
        self.assertEqual(pack_settings(unpack_settings(pack_settings(result))),pack_settings(result))

    def test_automatic_trim_excludes_approach_and_endpoint_distortion(self):
        data = samples(extent=8.0)
        # Include an approach from neutral to the first endpoint.
        approach = [(0, round(i*data[0][1]/99), data[0][2], 0, 0, 0) for i in range(100)]
        data = approach + data
        data = [(i*5, *row[1:4], i+1, 0) for i,row in enumerate(data)]
        indices = automatic_fit_indices(data, defaults())
        self.assertGreater(min(indices), 100)
        for i in indices:
            self.assertLess(abs(data[i][1]), (8.0-math.pi/2)*387286/math.tau)
        altered = [tuple(row) for row in data]
        for i,row in enumerate(altered):
            if i not in indices:
                altered[i] = (*row[:2], (row[2]+100)&65535, *row[3:])
        baseline = fit_calibration(data, defaults(), sample_indices=indices)
        result = fit_calibration(altered, defaults(), sample_indices=indices)
        self.assertEqual(baseline['lut'], result['lut'])
        self.assertAlmostEqual(baseline['counts_per_turn'], result['counts_per_turn'])
        wrapped = [(x[0],(x[1]+2147483000+2147483648)%4294967296-2147483648,*x[2:]) for x in data]
        self.assertEqual(automatic_fit_indices(wrapped, defaults()), indices)

    def test_automatic_trim_rejects_less_than_full_turn_remaining(self):
        with self.assertRaisesRegex(ValueError, '360'):
            automatic_fit_indices(samples(), defaults())

    def test_zero_trim_float32_boundary_roundtrip(self):
        for sign in (-1,1):
            s=dict(defaults(),zero_trim_rad=sign*math.tau)
            wire=pack_settings(s)
            self.assertEqual(pack_settings(unpack_settings(wire)),wire)
            with self.assertRaises(ValueError):
                pack_settings(dict(s,zero_trim_rad=sign*(math.tau+0.000001)))

    def test_positive_and_negative_calibration(self):
        for direction in (-1,1):
            s=fit_calibration(samples(direction),defaults())
            self.assertEqual(s["magnetic_direction"],-direction)
            self.assertLess(abs(s["counts_per_turn"]/387286-1),0.02)
            self.assertEqual(s["calibrated"],1)
            # Error reduction on independent full-period angles.
            errors=[]
            for i in range(1000):
                theta=i*math.tau/1000
                true_raw=theta*65536/math.tau
                raw=round(true_raw+600*math.sin(theta))&65535
                err=(corrected_raw(raw,s)-true_raw+32768)%65536-32768
                errors.append(err)
            self.assertLess(math.sqrt(sum(e*e for e in errors)/len(errors)),300)
            raw=12345;trim=zero_at(raw,s)
            angle=s["magnetic_direction"]*corrected_raw(raw,s)*math.tau/65536+trim
            self.assertAlmostEqual((angle+math.pi)%math.tau-math.pi,0,places=5)

    def test_count_wrap_and_control_direction(self):
        for direction in (-1,1):
            data=samples(direction)
            wrapped=[(x[0],(x[1]+2147483000+2147483648)%4294967296-2147483648,*x[2:]) for x in data]
            s=fit_calibration(wrapped,defaults())
            a,b=0.3,0.5
            raws=[round(theta*65536/math.tau+600*math.sin(theta))&65535 for theta in (a,b)]
            measured=s["magnetic_direction"]*(corrected_raw(raws[1],s)-corrected_raw(raws[0],s))*math.tau/65536
            expected=-direction*(b-a)
            self.assertAlmostEqual(measured,expected,delta=0.01)

    def test_reject_insufficient_sweep_and_sensor_errors(self):
        with self.assertRaises(ValueError):fit_calibration(samples()[:2000],defaults())
        bad=samples();bad[-1]=(*bad[-1][:-1],1)
        with self.assertRaises(ValueError):fit_calibration(bad,defaults())
        bad=samples();bad[100]=(bad[100][0]+200,*bad[100][1:])
        with self.assertRaises(ValueError):fit_calibration(bad,defaults())


if __name__=="__main__":unittest.main()
