"""V4専用CAN CLI。基板offset/物理軸を分け、既定は受信のみ。隔離バスでの後日試験用。"""
import argparse
import json
import math
import struct
import time


def axis_base(offset, axis):
    if offset not in (0, 16) or axis not in (0, 1):
        raise ValueError('offsetは0/16、axisは0/1')
    return 0x400 + offset + axis * 0x20


def command(offset, axis, kind, value=0):
    base = axis_base(offset, axis)
    if not math.isfinite(value): raise ValueError('有限値が必要です')
    if kind in ('home', 'reset'):
        return base+8, bytes((1 if kind == 'home' else 2, 0, 0, 0, 0))
    if kind == 'duty' and abs(value) <= 0.8: return base, struct.pack('<f', value)
    if kind == 'angle' and abs(value) <= math.radians(370): return base+9, struct.pack('<f', value)
    if kind == 'current' and 0 <= value <= .5: return base+6, struct.pack('<f', value)
    raise ValueError('指令値が範囲外です')


def decode(offset, identifier, data):
    for axis in range(2):
        kind = identifier - axis_base(offset, axis)
        fmts = {1: '<fi', 2: '<ff', 4: '<f', 11: '<BBBBHBB', 12: '<BBHI'}
        if axis == 0: fmts[3] = '<f'
        fmt = fmts.get(kind)
        if fmt and len(data) == struct.calcsize(fmt):
            result = dict(axis=axis, kind=kind, values=struct.unpack(fmt, data))
            if kind == 11:
                names = ('axis_mode', 'home_result', 'board_mode', 'flags', 'error', 'fault_axis', 'home_phase')
                result.update(zip(names, result['values']))
            return result
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--interface', default='slcan'); p.add_argument('--channel', required=True)
    p.add_argument('--offset', type=lambda v: int(v, 0), choices=(0, 16), default=0)
    p.add_argument('--axis', type=int, choices=(0, 1), default=0)
    p.add_argument('--seconds', type=float, default=3)
    sub = p.add_subparsers(dest='op')
    sub.add_parser('monitor')
    for kind in ('duty', 'angle', 'current'): sub.add_parser(kind).add_argument('value', type=float)
    sub.add_parser('home'); sub.add_parser('reset', help='基板全体のMCUリセット。両軸停止し、起動後CAN監視専用へ戻る')
    a = p.parse_args(); op = a.op or 'monitor'
    if not math.isfinite(a.seconds) or a.seconds <= 0: p.error('--secondsは正の有限値')
    frame = command(a.offset, a.axis, op, getattr(a, 'value', 0)) if op != 'monitor' else None
    import can
    with can.Bus(interface=a.interface, channel=a.channel, bitrate=1000000) as bus:
        def send(f): bus.send(can.Message(arbitration_id=f[0], is_extended_id=False, data=f[1]), timeout=0.05)
        if frame and op not in ('duty', 'angle'):
            send(frame)
            print('単発指令送信済み（個別ACKなし）' if op != 'reset' else '基板全体のMCUリセットを送信。周期指令は再開しません')
            return
        end = time.monotonic()+a.seconds
        try:
            while time.monotonic() < end:
                if frame: send(frame)
                message = bus.recv(0.002 if frame else 0.1)
                if message and not (message.is_extended_id or message.is_remote_frame or message.is_error_frame or message.is_fd):
                    result = decode(a.offset, message.arbitration_id, message.data)
                    if result: print(json.dumps(result))
                if frame: time.sleep(0.002)
        finally:
            if frame:
                for _ in range(10):
                    try: send(command(a.offset, a.axis, 'duty', 0))
                    except can.CanError: pass
                    time.sleep(0.002)


if __name__ == '__main__':
    main()
