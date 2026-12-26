"""分割LUTの有効区間を選別し、同一記録で補正前後の残差と往復差を比較する。"""
import math
import statistics
from maintenance_protocol import automatic_fit_indices, corrected_raw


def count_delta(a,b):
    return (a-b+2147483648)%4294967296-2147483648


def fit_indices(samples, settings):
    geometric=automatic_fit_indices(samples,settings)
    selected=set();segment_at=None;previous_phase=None
    for i,s in enumerate(samples):
        phase=s[3]&127
        if phase not in (5,6,7,8):raise ValueError('LUT工程が不正です')
        if s[3]&128 or previous_phase!=phase or (i and samples[i-1][3]&128):
            segment_at=s[0]
        if not s[3]&128 and phase in (6,7) and i and (s[0]-segment_at)&0xffffffff>=100:
            prev=samples[i-1]
            dc=count_delta(s[1],prev[1]);dr=(s[2]-prev[2]+32768)%65536-32768
            if not prev[3]&128 and prev[3]&127==phase and dc*(1 if phase==6 else -1)>0 and dr:
                if i in geometric:selected.add(i)
        previous_phase=phase
    for phase in (6,7):
        travel=sum(abs(count_delta(samples[i][1],samples[i-1][1])) for i in selected if samples[i][3]==phase and i-1 in selected)
        if travel<settings['counts_per_turn']:
            raise ValueError('冷却・初動除外後の往路/復路にそれぞれ360°以上必要です')
    return selected


def compare_candidate(samples, before, after, axis):
    old,new=before['axis'][axis],after['axis'][axis]
    indices=fit_indices(samples,old)
    slope=-new['magnetic_direction']*65536/new['counts_per_turn']
    count=raw=0;points=[]
    for i,s in enumerate(samples):
        if i:
            count+=count_delta(s[1],samples[i-1][1]);raw+=(s[2]-samples[i-1][2]+32768)%65536-32768
        if i not in indices or i-1 not in indices:continue
        corrections=[(corrected_raw(s[2],cfg)-s[2]+32768)%65536-32768 for cfg in (old,new)]
        points.append((raw+corrections[0]-slope*count,raw+corrections[1]-slope*count,s[2]>>8,s[3]))
    def metrics(col):
        offset=statistics.mean(p[col] for p in points)
        residual=[(p[col]-offset)*360/65536 for p in points]
        bins={}
        for p,v in zip(points,residual):bins.setdefault((p[2],p[3]),[]).append(v)
        gaps=[abs(statistics.mean(bins[(i,6)])-statistics.mean(bins[(i,7)])) for i in range(256) if (i,6) in bins and (i,7) in bins]
        absolute=sorted(map(abs,residual))
        return dict(rms_deg=math.sqrt(statistics.mean(v*v for v in residual)),p95_abs_deg=absolute[min(len(absolute)-1,math.ceil(.95*len(absolute))-1)],max_abs_deg=max(absolute),direction_gap_max_deg=max(gaps),direction_gap_median_deg=statistics.median(gaps),common_bins=len(gaps))
    result=dict(axis=axis,sample_count=len(samples),fit_sample_count=len(points),in_sample=True,cpr_before=old['counts_per_turn'],cpr_after=new['counts_per_turn'],before=metrics(0),after=metrics(1))
    result['improved']=result['after']['rms_deg']<result['before']['rms_deg']
    return result
