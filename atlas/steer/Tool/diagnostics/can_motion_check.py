"""CANで接続・原点初期化・5秒の正弦波運転を行い、全送受信と結果を記録するCLI。"""
import argparse
import json
import math
from pathlib import Path
import threading
import time

from can_check import Worker, error_text, select_usb_can_port


class Log:
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=False)
        self.path = directory
        self.started = time.monotonic()
        self.lock = threading.Lock()
        self.file = (directory / 'traffic.jsonl').open('w', encoding='utf-8')

    def __call__(self, event, **values):
        with self.lock:
            self.file.write(json.dumps(dict(t=time.monotonic()-self.started, event=event, **values), ensure_ascii=False) + '\n')

    def close(self):
        self.file.close()


def snapshot(worker):
    with worker.lock:
        return dict(worker.view)


def wait_for(worker, predicate, timeout, *, allow_fault=False):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        worker.heartbeat = time.monotonic()
        view = snapshot(worker)
        if not worker.is_alive():
            raise RuntimeError(view['link'])
        item = view['values'].get(11)
        if item and time.monotonic()-item[1] < .3:
            status = item[0]
            if not allow_fault and (status[0] in (4, 5, 6) or status[4]):
                raise RuntimeError(f'FW状態={status[0]} {error_text(status[4])} detail={status[5]}')
            if predicate(view, status):
                return view
        time.sleep(.005)
    raise TimeoutError('状態待ちタイムアウト')


def run_sequence(worker, log, *, reset=False, current_limit=.9, duration=5.):
    result = dict(success=False, stage='connect')
    worker.start()
    try:
        wait_for(worker, lambda v,s: True, 5, allow_fault=reset)
        if reset:
            result['stage'] = 'reset'; log('stage', name='reset')
            worker.reset_requested.set()
            # Wait for worker acknowledgement; discard all pre-reset views.
            deadline = time.monotonic()+2
            while worker.reset_requested.is_set():
                worker.heartbeat = time.monotonic()
                if not worker.is_alive() or time.monotonic() > deadline:
                    raise TimeoutError('リセット送信待ちタイムアウト')
                time.sleep(.005)
            time.sleep(.15)
            wait_for(worker, lambda v,s: s[0] == 0 and s[1] == 0 and not (s[3]&128), 5)
        worker.requests.put(('limit', current_limit))
        result['stage'] = 'homing'; log('stage', name='homing', current_limit=current_limit)
        worker.requests.put(('home', None))
        # Require a new initialization to enter progress, then finish at neutral.
        wait_for(worker, lambda v,s: s[1] == 1, 2)
        wait_for(worker, lambda v,s: s[1] == 2 and bool(s[3]&128), 17)
        result['stage'] = 'sine'; log('stage', name='sine', amplitude_deg=360, period_s=3, duration_s=duration)
        worker.requests.put(('sine', None))
        wait_for(worker, lambda v,s: v['mode'] == 'sine' and s[0] == 2, 2)
        # Timestamp is set in the command handler, before the first sine command.
        deadline = worker.control.sine_started + duration
        while time.monotonic() < deadline:
            wait_for(worker, lambda v,s: True, .3)
            view = snapshot(worker)
            if view['mode'] != 'sine':
                raise RuntimeError('正弦波運転が中断されました: '+view['note'])
            time.sleep(.005)
        result['stage'] = 'stop'; log('stage', name='stop')
        worker.emergency.set()
        wait_for(worker, lambda v,s: v['mode'] == 'idle' and s[0] == 0, 2)
        result.update(success=True, stage='complete')
    except (Exception, KeyboardInterrupt) as error:
        result['error'] = str(error) or '操作者による中断'
        log('failure', **result)
    finally:
        # This also interrupts autonomous homing, whose timeout is not the command lease.
        worker.emergency.set()
        end = time.monotonic()+.25
        while worker.is_alive() and time.monotonic() < end:
            worker.heartbeat = time.monotonic()
            time.sleep(.005)
        worker.quit.set()
        worker.join(timeout=3)
        if worker.is_alive():
            result.update(success=False, error='CAN通信スレッドが終了していません')
        result['last_view'] = snapshot(worker)
        log('result', **result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port')
    parser.add_argument('--node', type=int, choices=(0,1), default=0)
    parser.add_argument('--reset', action='store_true', help='接続後にMCUリセットしてから開始')
    parser.add_argument('--current-limit', type=float, default=.9)
    parser.add_argument('--duration', type=float, default=5.)
    parser.add_argument('--log-dir', type=Path)
    args = parser.parse_args()
    if not math.isfinite(args.current_limit) or not 0 < args.current_limit <= 2.2:
        parser.error('電流上限は0より大きく2.2 A以下')
    if not math.isfinite(args.duration) or not 0 < args.duration <= 60:
        parser.error('運転時間は0より大きく60秒以下')
    from serial.tools.list_ports import comports
    port = select_usb_can_port(args.port, list(comports()))
    if not port: parser.error('USB-CANが見つかりません。--portを指定してください')
    directory = args.log_dir or Path(__file__).resolve().parents[1]/'log'/'can_motion'/time.strftime('%Y%m%d_%H%M%S')
    log = Log(directory)
    print('ログ: '+str(directory), flush=True)
    try:
        log('config', port=port, node=args.node, reset=args.reset, current_limit=args.current_limit, duration=args.duration)
        worker = Worker(port, args.node, .4, recorder=log)
        result = run_sequence(worker, log, reset=args.reset, current_limit=args.current_limit, duration=args.duration)
        (directory/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({k:v for k,v in result.items() if k != 'last_view'}, ensure_ascii=False), flush=True)
        return 0 if result['success'] else 1
    finally:
        log.close()


if __name__ == '__main__':
    raise SystemExit(main())
