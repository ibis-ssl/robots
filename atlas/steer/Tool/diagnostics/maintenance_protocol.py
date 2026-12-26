"""RTT保守プロトコル、設定形式、手動往復校正の計算。外部Python依存なし。"""
import math
import socket
import struct
import time
import zlib

LEGACY_SETTINGS = struct.Struct("<IffiI256hI")
SETTINGS = struct.Struct("<IffiI256hIfffI")
SAMPLE = struct.Struct("<IiHHII")
# Firmware compares against a float32 constant; decoded boundary must remain valid.
END_LIMIT = struct.unpack("<f", struct.pack("<f", 11.344640))[0]
ZERO_TRIM_LIMIT = struct.unpack("<f", struct.pack("<f", math.tau))[0]


def encode(op, sequence, payload=b""):
    if len(payload) > 64:
        raise ValueError("payload too large")
    body = struct.pack("<2sBBHH", b"SM", 1, op, sequence, len(payload)) + payload
    return body + struct.pack("<I", zlib.crc32(body))


class Decoder:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data):
        self.buffer.extend(data)
        frames = []
        while len(self.buffer) >= 8:
            if self.buffer[:2] != b"SM":
                del self.buffer[0]
                continue
            _, version, op, seq, size = struct.unpack_from("<2sBBHH", self.buffer)
            if version != 1 or size > 64:
                del self.buffer[0]
                continue
            if len(self.buffer) < size + 12:
                break
            frame = bytes(self.buffer[:size + 12])
            del self.buffer[:size + 12]
            if zlib.crc32(frame[:-4]) == struct.unpack_from("<I", frame, len(frame)-4)[0]:
                frames.append((op, seq, frame[8:-4]))
        return frames


def unpack_settings(data):
    v = (LEGACY_SETTINGS if len(data) == LEGACY_SETTINGS.size else SETTINGS).unpack(data)
    result = dict(can_offset=v[0], zero_trim_rad=v[1], counts_per_turn=v[2],
                  magnetic_direction=v[3], calibrated=v[4], lut=list(v[5:261]))
    result.update(zip(("mechanical_zero_rad", "left_end_rad", "right_end_rad", "range_measured"),
                      v[262:] if len(v) > 262 else (0.0, 0.0, 0.0, 0)))
    if v[261] != 0:
        raise ValueError("reserved field")
    pack_settings(result)
    return result


def pack_settings(s):
    if s["can_offset"] not in (0, 16) or s["magnetic_direction"] not in (-1, 1):
        raise ValueError("offsetまたは方向が不正")
    if not math.isfinite(s["zero_trim_rad"]) or abs(s["zero_trim_rad"]) > ZERO_TRIM_LIMIT:
        raise ValueError("ゼロ補正範囲は±2π rad")
    if not 300000 <= s["counts_per_turn"] <= 500000 or s["calibrated"] not in (0, 1):
        raise ValueError("エンコーダー比または校正フラグが不正")
    lut = s["lut"]
    if len(lut) != 256 or any(not isinstance(x, int) or abs(x) > 8192 for x in lut):
        raise ValueError("LUTは256個の整数、±8192以内")
    if any(not -256 < lut[(i+1)%256]-lut[i] <= 1024 for i in range(256)):
        raise ValueError("LUTに非単調または過大な勾配")
    mechanical = s.get("mechanical_zero_rad", 0.0)
    left, right = s.get("left_end_rad", 0.0), s.get("right_end_rad", 0.0)
    measured = s.get("range_measured", 0)
    if not math.isfinite(mechanical) or abs(mechanical) > ZERO_TRIM_LIMIT:
        raise ValueError("mechanical zero offset invalid")
    if not all(map(math.isfinite, (left, right))) or measured not in (0, 1):
        raise ValueError("mechanical range invalid")
    if measured and not (-END_LIMIT <= left < 0 < right <= END_LIMIT):
        raise ValueError("mechanical endpoints outside calibration range")
    return SETTINGS.pack(s["can_offset"], s["zero_trim_rad"], s["counts_per_turn"],
                         s["magnetic_direction"], s["calibrated"], *lut, 0, mechanical, left, right, measured)


def corrected_raw(raw, settings):
    if not settings["calibrated"]:
        return raw
    i = raw >> 8
    a, b = settings["lut"][i], settings["lut"][(i+1)%256]
    return (raw + a + math.trunc((b-a)*(raw&255)/256)) & 65535


def zero_at(raw, settings, desired_rad=0.0):
    angle = settings["magnetic_direction"] * corrected_raw(raw, settings) * math.tau / 65536
    return (desired_rad-angle+math.pi) % math.tau-math.pi


def fit_calibration(samples, settings, *, sample_indices=None):
    """モーター無通電で手動往復。各方向1周以上・角度全域の観測を必要とする。"""
    if (len(samples) if sample_indices is None else len(sample_indices)) < 512:
        raise ValueError("512点以上取得してください")
    if len({s[5] for s in samples}) != 1:
        raise ValueError("SPI通信エラーが増加しました")
    points=[]
    raw_unwrapped=float(samples[0][2]); prev=samples[0]
    positive=negative=0.0
    count_unwrapped=0
    for sample_index, sample in enumerate(samples[1:], 1):
        if sample[4] == prev[4]:
            continue
        dt=(sample[0]-prev[0]) & 0xffffffff
        delta=(sample[2]-prev[2]+32768)%65536-32768
        if dt>100 or abs(delta)>8192:
            raise ValueError("測定欠落または手動回転が速すぎます")
        count_unwrapped+=(sample[1]-prev[1]+2147483648)%4294967296-2147483648
        raw_unwrapped+=delta
        prev=sample
        if sample_indices is not None and (sample_index not in sample_indices or sample_index-1 not in sample_indices):
            continue
        positive+=max(0,delta);negative+=max(0,-delta)
        points.append((count_unwrapped,raw_unwrapped,sample[2],1 if delta>=0 else -1))
    if min(positive,negative)<65536:
        raise ValueError("正逆それぞれ360°以上、機械端を避けて手動往復してください")
    if not points:
        raise ValueError("センサー更新なし")
    # Regression estimates the scale and arbitrary mounting phase; LUT removes periodic residuals.
    # Opposite sweep curves are equally weighted to reduce direction-dependent error.
    mx=sum(x[0] for x in points)/len(points);my=sum(x[1] for x in points)/len(points)
    denominator=sum((x[0]-mx)**2 for x in points)
    if denominator==0:
        raise ValueError("モーターエンコーダーが動いていません")
    slope=sum((x[0]-mx)*(x[1]-my) for x in points)/denominator
    if not math.isfinite(slope) or slope == 0:
        raise ValueError("encoder motion has no usable correlation")
    counts_per_turn=65536/abs(slope)
    # Control defines positive steering angle as NEGATIVE motor count.
    direction=-1 if slope>0 else 1
    bins=[[[] for _ in range(256)] for _ in range(2)]
    for count, unwrapped, raw, move in points:
        correction=slope*(count-mx)+my-unwrapped
        bins[move>0][raw>>8].append(correction)
    curves=[]
    for row in bins:
        known={i:sum(v)/len(v) for i,v in enumerate(row) if v}
        if len(known)<192:
            raise ValueError("各方向192/256区間以上の角度範囲を低速で取得してください")
        curve=[]
        for i in range(256):
            left=next((d for d in range(9) if (i-d)%256 in known),None)
            right=next((d for d in range(9) if (i+d)%256 in known),None)
            if left is None or right is None:
                raise ValueError("角度範囲に未観測の隙間があります")
            curve.append(known[i] if i in known else
                         (known[(i-left)%256]*right+known[(i+right)%256]*left)/(left+right))
        curves.append(curve)
    # 現段階では往復の最大角度差を合否判定に使わない。
    mean=[(a+b)/2 for a,b in zip(*curves)]
    lut=[sum(mean[(i+d)%256] for d in range(-2,3))/5 for i in range(256)]
    average=sum(lut)/256
    result=dict(settings,counts_per_turn=counts_per_turn,magnetic_direction=direction,
                calibrated=1,lut=[round(x-average) for x in lut])
    pack_settings(result)
    return result


# ツール側だけで除外する。FWの駆動範囲・停止条件は変更しない。
CALIBRATION_TRIM_DEG = 90.0


def automatic_fit_indices(samples, settings):
    """開始位置への移動を除き、往路・復路の各端90度を捨てる。"""
    if len(samples) < 3:
        raise ValueError('校正往復データが不足しています')
    counts = [0]
    for a, b in zip(samples, samples[1:]):
        counts.append(counts[-1] + (b[1]-a[1]+2147483648)%4294967296-2147483648)
    turn = max(range(len(counts)), key=counts.__getitem__)
    start = min(range(turn+1), key=counts.__getitem__)
    end = min(range(turn, len(counts)), key=counts.__getitem__)
    margin = settings['counts_per_turn'] * CALIBRATION_TRIM_DEG / 360
    selected = set()
    for begin, finish in ((start, turn), (turn, end)):
        low = min(counts[begin], counts[finish]) + margin
        high = max(counts[begin], counts[finish]) - margin
        indices = [i for i in range(begin+1, finish+1)
                   if low <= counts[i] <= high and low <= counts[i-1] <= high]
        if not indices or max(counts[i] for i in indices)-min(counts[i] for i in indices) < settings['counts_per_turn']:
            raise ValueError('両端90°除外後の往路・復路にそれぞれ360°以上必要です')
        selected.update(indices)
    return selected


def fit_automatic_calibration(samples, settings, neutral_raw, left_count, right_count, neutral_count, *, neutral_sample_count=None, sample_indices=None):
    """Fit acquired sweeps and anchor LUT phase at the measured mechanical neutral."""
    result = fit_calibration(samples, settings, sample_indices=automatic_fit_indices(samples, settings) if sample_indices is None else sample_indices)
    def angle(count):
        delta = (count - neutral_count + 2147483648) % 4294967296 - 2147483648
        return -delta * math.tau / result["counts_per_turn"]
    result["mechanical_zero_rad"] = zero_at(neutral_raw, result,
        angle(neutral_count if neutral_sample_count is None else neutral_sample_count))
    result["left_end_rad"], result["right_end_rad"] = sorted((angle(left_count), angle(right_count)))
    result["range_measured"] = 1
    pack_settings(result)
    return result


class Client:
    def __init__(self, host="127.0.0.1", port=19021):
        self.socket=socket.create_connection((host,port),timeout=2)
        self.socket.settimeout(0.05)
        self.decoder=Decoder()
        self.sequence=int(time.monotonic()*1000)&65535

    def close(self):
        self.socket.close()

    def request(self,op,payload=b"", *, retry=True, cancel=None):
        self.sequence=(self.sequence+1)&65535
        frame=encode(op,self.sequence,payload)
        # Only the exact outstanding request is retried; FW caches its response.
        for _ in range(2 if retry else 1):
            if cancel is not None and cancel.is_set():
                raise InterruptedError("request cancelled")
            self.socket.sendall(frame)
            deadline=time.monotonic()+0.8
            while time.monotonic()<deadline:
                if cancel is not None and cancel.is_set():
                    raise InterruptedError("request cancelled")
                try:
                    data=self.socket.recv(4096)
                except socket.timeout:
                    continue
                if not data:
                    raise ConnectionError("RTT接続が閉じました")
                for response_op,seq,p in self.decoder.feed(data):
                    if response_op==(op|128) and seq==self.sequence:
                        if not p or p[0]:
                            raise RuntimeError(f"FWエラー {p[0] if p else 'empty'} (1:値不正 2:保守状態 3:保存失敗)")
                        return p[1:]
        raise TimeoutError("RTT応答なし。再接続してください")

    def read_settings(self):
        return b"".join(self.request(5,struct.pack("<HB",offset,min(60,SETTINGS.size-offset)))
                        for offset in range(0,SETTINGS.size,60))

    def write_settings(self,data):
        unpack_settings(data)
        for offset in range(0,len(data),60):
            self.request(6,struct.pack("<H",offset)+data[offset:offset+60])
        self.request(7)
        if self.read_settings()!=data:
            raise RuntimeError("RAM読み戻しが一致しません")
