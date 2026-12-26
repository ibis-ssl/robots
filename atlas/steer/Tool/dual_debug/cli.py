"""GUIなしでCAN/RTTの独立軸操作とJSON Linesセッションを実行するCLI。"""
import argparse
import json
import sys
from .cooldown import cli_cooldown_path
from .model import CommandError
from .transports import create_backend, detect


def emit(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False), flush=True)


def execute(backend, command):
    try:
        if not isinstance(command, dict) or not isinstance(command.get('op'), str):
            raise CommandError('opを持つJSONオブジェクトが必要です')
        return {'ok': True, 'transport': backend.transport, 'result': backend.execute(command['op'], command)}
    except Exception as error:
        return {'ok': False, 'transport': backend.transport, 'error': str(error)}


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--transport', choices=('mock', 'auto', 'rtt', 'can'), default='mock')
    p.add_argument('--log-dir')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--port', type=int, default=19021)
    p.add_argument('--channel')
    p.add_argument('--serial', default='')
    p.add_argument('--automatic-test', action='store_true', help='AIデバッグ用: CLI側で初回・駆動後の30秒冷却を管理する')
    p.add_argument('--offset', type=int, choices=(0, 16), default=0)
    p.add_argument('--board-id',type=int,choices=(0,1),help='期待するFlash board_id。省略時は読戻した値を使う')
    from .board_connections import add_board_arguments
    add_board_arguments(p)
    p.add_argument('--board',type=int,choices=(0,1),help='2基板モードの操作対象。axisは各基板内の0/1')
    sub = p.add_subparsers(dest='operation', required=True)
    for operation in ('info', 'connect', 'disconnect', 'detect', 'demo', 'shell', 'reset'):
        sub.add_parser(operation)
    for operation in ('status', 'monitor', 'advance'):
        item = sub.add_parser(operation)
        item.add_argument('--seconds', type=float, default=.5 if operation != 'advance' else 0)
    for operation in ('initialize', 'duty', 'angle', 'mode'):
        item = sub.add_parser(operation)
        item.add_argument('--axis', type=int, choices=(0, 1), required=True)
        if operation in ('duty', 'angle'):
            item.add_argument('--value', type=float, required=True)
            item.add_argument('--current', type=float, default=1.0)
            item.add_argument('--seconds', type=float, default=3)
        if operation == 'angle':
            item.add_argument('--duty-limit',type=float,default=100)
        if operation == 'initialize':
            item.add_argument('--timeout', type=float, default=240)
            item.add_argument('--search-duty', type=float)
            item.add_argument('--neutral-duty','--duty-limit', type=float)
            item.add_argument('--current', type=float)
        if operation == 'mode':
            item.add_argument('--mode', choices=('manual', 'angle'), required=True)
    wait = sub.add_parser('wait', help='実機状態を継続取得して指定秒待つ')
    wait.add_argument('--seconds', type=float, default=1)
    sub.add_parser('stop').add_argument('--axis', type=int, choices=(0, 1))
    sub.add_parser('lut').add_argument('--axis',type=int,choices=(0,1),required=True)
    sub.add_parser('read_settings');sub.add_parser('diagnostics')
    item=sub.add_parser('provision',help='停止中に個体設定を保存・再起動。1台ずつUIDを確認して使用')
    item.add_argument('--opcode',type=int,choices=(33,36),default=33)
    item.add_argument('--value',type=int,required=True)
    item.add_argument('--axis',type=int,choices=(0,1),default=0)
    return p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    args = parser().parse_args(argv)
    from .recorder import SessionRecorder
    recorder=SessionRecorder(args.log_dir,{"entrypoint":"cli","simulation":args.transport=="mock"})
    backend = None
    try:
        if args.operation == 'detect':
            emit(detect())
            return 0
        if args.boards==2:
            if args.operation in ('monitor','demo'):
                raise CommandError('2基板モードではmonitor/demoは未対応です。shellまたは基板指定の個別操作を使ってください')
            from .multi_backend import create_multi_backend
            backend=create_multi_backend(args,cli_cooldown_path() if args.automatic_test else None)
        else:
            backend = create_backend(args.transport, host=args.host, port=args.port, channel=args.channel, offset=args.offset, serial=args.serial, board_id=args.board_id,automatic_test=args.automatic_test, cooldown_path=cli_cooldown_path() if args.automatic_test else None,recorder=recorder)
        if args.operation == 'monitor' and backend.transport == 'can':
            from .transports import CanBackend
            backend.close()
            backend = CanBackend(channel=args.channel, offset=args.offset,recorder=recorder)
            result = execute(backend, {'op':'monitor', 'seconds':args.seconds})
            emit(result)
            return int(not result['ok'])
        if backend.transport != 'mock' and args.operation not in ('shell', 'connect', 'disconnect'):
            backend.execute('connect')
        if args.operation == 'wait':
            import time
            if not 0 < args.seconds <= 300:
                raise CommandError('waitは0〜300秒です')
            time.sleep(args.seconds)
            emit({'ok': True, 'result': backend.execute('status')})
            return 0
        if args.operation == 'shell':
            for line in sys.stdin:
                if not line.strip():
                    continue
                try:
                    command = json.loads(line)
                    result = execute(backend, command)
                except ValueError as error:
                    result = {'ok': False, 'error': str(error)}
                emit(result)
            return 0
        if args.operation == 'demo':
            if backend.transport != 'mock':
                raise CommandError('demoはモック専用です')
            commands = [{'op': 'connect'}, {'op': 'initialize', 'axis': 0}, {'op': 'advance', 'seconds': 33},
                        {'op': 'angle', 'axis': 0, 'value': 90}, {'op': 'duty', 'axis': 1, 'value': 15},
                        {'op': 'advance', 'seconds': 1}, {'op': 'stop', 'axis': 1}, {'op': 'status'}]
            results = [{'command': command, **execute(backend, command)} for command in commands]
            emit({'transport': 'mock', 'steps': results})
            return int(not all(row['ok'] for row in results))
        command = {key: value for key, value in vars(args).items() if value is not None}
        command['op'] = args.operation
        result = execute(backend, command)
        if result['ok'] and backend.transport != 'mock' and args.operation in ('duty', 'angle', 'initialize'):
            import time
            end = time.monotonic() + (args.timeout if args.operation == 'initialize' else args.seconds + .2)
            while time.monotonic() < end:
                time.sleep(.1)
                state = backend.execute('status',{'board':args.board} if args.boards==2 else None)
                axis = state['axes'][args.axis]
                if not state['connected']:
                    raise CommandError('試験中に通信が切断されました。駆動は再開しません')
                if args.operation == 'initialize':
                    if axis['initialised']:
                        break
                    if axis['phase'] not in ('initialising', 'running'):
                        raise CommandError('角度初期化が未完了で停止しました: '+axis['reason'])
                elif axis['phase'] != 'running':
                    break
            else:
                if args.operation == 'initialize':
                    raise CommandError('初期化のCLI期限に達しました')
            result['result'] = backend.execute('status',{'board':args.board} if args.boards==2 else None)
        emit(result)
        return int(not result['ok'])
    except KeyboardInterrupt:
        emit({'ok': False, 'error': '操作を中断しました。停止します'})
        return 130
    except Exception as error:
        emit({'ok': False, 'error': str(error)})
        return 1
    finally:
        if backend:
            backend.close()
        recorder.close()


if __name__ == '__main__':
    raise SystemExit(main())
