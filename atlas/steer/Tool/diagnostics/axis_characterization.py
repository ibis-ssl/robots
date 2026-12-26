"""Record bounded axis trials, unwrap AB/SPI values and assess direction/CPR without auto-applying fits."""
import math
import statistics

SETUP_FIELDS = ('counts_per_turn', 'motor_direction', 'encoder_direction', 'magnetic_direction')


class SurveyLimitReached(ValueError):
    """A planned bounded stop; only the preceding complete samples are eligible for fitting."""


def validate_setup(values):
    if set(values) - set(SETUP_FIELDS):
        raise ValueError('Unknown axis setup field')
    for key, value in values.items():
        if not math.isfinite(value):
            raise ValueError('Axis settings must be finite')
        if key == 'counts_per_turn':
            if not 300000 <= value <= 500000:
                raise ValueError('CPR must be between 300000 and 500000')
        elif value not in (-1, 1):
            raise ValueError('Directions must be +1 or -1')


def signed_delta(value, previous, bits):
    half = 1 << (bits-1)
    return (value-previous+half) % (1 << bits)-half


class AxisSurvey:
    def __init__(self, axis, duty, settings, uid):
        if axis not in (0, 1) or not math.isfinite(duty) or not 0 < abs(duty) <= .2:
            raise ValueError('段階2の記録試験は非ゼロDuty、絶対値20%以下です')
        self.axis, self.duty, self.settings, self.uid = axis, duty, dict(settings), list(uid)
        self.samples = []

    def add(self, snapshot, at):
        a, other = snapshot['axis'][self.axis], snapshot['axis'][self.axis ^ 1]
        if snapshot['error'] or snapshot['can_active'] or a['sensor_age'] >= 20:
            raise ValueError('試験状態・CAN監視専用・SPI鮮度が不正です')
        if not 0 <= a['raw'] < 65536:
            raise ValueError('SPI raw is out of range')
        if self.samples:
            prev = self.samples[-1]
            if not 0 < at-prev['at'] <= .06:
                raise ValueError('記録間隔が60 msを超えました。SPI周回を確定できないため中止します')
            if a['spi_errors'] != prev['spi_errors']:
                raise ValueError('SPI error counter changed')
            raw = prev['raw_unwrapped'] + signed_delta(a['raw'], prev['raw'], 16)
            count = prev['count_unwrapped'] + signed_delta(a['count'], prev['count'], 32)
            if abs(signed_delta(other['count'], self.samples[0]['other_count'], 32)) > 16:
                raise ValueError('未選択軸のABカウントが変化したため停止します')
        else:
            raw, count = 0, 0
        travel = (self.samples[-1]['count_travel'] + abs(count-self.samples[-1]['count_unwrapped'])) if self.samples else 0
        raw_travel = (self.samples[-1]['raw_travel'] + abs(raw-self.samples[-1]['raw_unwrapped'])) if self.samples else 0
        if travel > 500000 or raw_travel > 65536*(600/360):
            raise SurveyLimitReached('記録試験の移動上限（AB 500000 count / SPI 600度）に達したため停止します')
        self.samples.append(dict(at=at, count=a['count'], raw=a['raw'], raw_unwrapped=raw,
                                 count_unwrapped=count, count_travel=travel, raw_travel=raw_travel, spi_errors=a['spi_errors'],
                                 current_mA=a['current_raw']*(3300/(4095*1.5)) if a['current_valid'] else None,
                                 current_valid=bool(a['current_valid']), limit_mA=a['limit_mA'],
                                 duty=a['duty'], sensor_age=a['sensor_age'],
                                 other_count=other['count'], other_raw=other['raw'], other_duty=other['duty']))
        if other['duty'] != 0:
            raise ValueError('未選択軸に出力があるため停止します')

    def report(self, completed=True, reason='duration'):
        result = dict(axis=self.axis, uid=self.uid, settings=self.settings, duty=self.duty,
                      completed=completed, stop_reason=reason, samples=self.samples)
        summary = dict(cpr_accepted=False, polarity_valid=False, reason='insufficient_motion')
        currents = [s['current_mA'] for s in self.samples if s['current_valid']]
        summary.update(valid_current_samples=len(currents), max_current_mA=max(currents) if currents else None)
        result['summary'] = summary
        if len(self.samples) < 5:
            return result
        # Keep startup in the raw log and in the travel/time budget, but exclude wake
        # and initial gear take-up from the ratio fit. Require a full turn afterwards.
        analysis = [s for s in self.samples if s['at']-self.samples[0]['at'] >= .05]
        summary.update(total_sample_count=len(self.samples), excluded_start_ms=50)
        if len(analysis) < 5:
            return result
        xs = [s['raw_unwrapped'] for s in analysis]
        ys = [s['count_unwrapped'] for s in analysis]
        xbar, ybar = sum(xs)/len(xs), sum(ys)/len(ys)
        xx = sum((x-xbar)**2 for x in xs)
        yy = sum((y-ybar)**2 for y in ys)
        xy = sum((x-xbar)*(y-ybar) for x, y in zip(xs, ys))
        span = max(xs)-min(xs)
        summary.update(raw_span=span, angular_span_deg=span*360/65536,
                       delta_raw=xs[-1]-xs[0], delta_count=ys[-1]-ys[0], sample_count=len(xs))
        if not xx or not yy or span < 65536*(2/360) or max(ys)-min(ys) < 1024:
            return result
        slope, r2 = xy/xx, xy*xy/(xx*yy)
        cpr = abs(slope*65536)
        summary.update(cpr_estimate=cpr, cpr_fit_estimate=cpr, r2=r2)
        if abs(summary['delta_raw']) < .8*span or abs(summary['delta_count']) < .8*(max(ys)-min(ys)):
            summary['reason'] = 'non_monotonic_motion'
            return result
        if not completed or r2 < .99:
            summary['reason'] = 'aborted_or_inconsistent_ratio'
            return result
        # Matching raw phase one revolution apart cancels periodic magnetic angle error.
        raw_direction = 1 if summary['delta_raw'] > 0 else -1
        cycles = []
        for i, (x, y) in enumerate(zip(xs, ys)):
            target = x + raw_direction*65536
            for j in range(i+1, len(xs)):
                if xs[j] != xs[j-1] and (xs[j-1]-target)*raw_direction <= 0 <= (xs[j]-target)*raw_direction:
                    count = ys[j-1] + (ys[j]-ys[j-1])*(target-xs[j-1])/(xs[j]-xs[j-1])
                    cycles.append(abs(count-y))
                    break
        if cycles:
            cpr = statistics.median(cycles)
            summary.update(cpr_estimate=cpr, cpr_method='repeated_raw_phase', cycle_estimates=cycles,
                           cycle_spread_fraction=(max(cycles)-min(cycles))/cpr)
        else:
            summary['cpr_method'] = 'short_stroke_regression'
        # Preserve the existing AB coordinate convention and correct drive direction first.
        # Canonical controller convention: positive duty -> negative AB and positive magnetic angle.
        direction = 1 if self.duty > 0 else -1
        count_sign = 1 if summary['delta_count']*direction > 0 else -1
        raw_sign = 1 if summary['delta_raw']*direction > 0 else -1
        in_range = 300000 <= cpr <= 500000
        summary.update(polarity_valid=True,
                       reason=('full_turn' if span >= 65536 else 'short_stroke_estimate') if in_range else 'ratio_out_of_config_range',
                       suggested_motor_direction=self.settings['motor_direction']*(-count_sign),
                       suggested_encoder_direction=self.settings['encoder_direction'],
                       suggested_magnetic_direction=raw_sign*(-count_sign),
                       cpr_in_range=in_range, cpr_accepted=in_range and bool(cycles) and summary.get('cycle_spread_fraction', 0) <= .02)
        return result
