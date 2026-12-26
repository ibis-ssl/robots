"""Qt非依存の2基板CLI。操作先を明示し、全停止・切断では両基板を必ず処理する。"""
from .model import CommandError
from .transports import create_backend
from .board_connections import board_options


class MultiBackend:
    transport = 'multi'

    def __init__(self, backends):
        self.backends = backends

    def execute(self, operation, args=None):
        args = dict(args or {})
        board = args.pop('board', None)
        if board is not None:
            if type(board) is not int or board not in (0, 1):
                raise CommandError('boardは0または1です')
            if operation=='provision' and args.get('opcode',33)==33 and self.backends[1-board].snapshot().get('connected'):
                raise CommandError('ID保存は他方を切断し、1基板ずつ行ってください')
            return self.backends[board].execute(operation, args)
        if operation not in ('status', 'info', 'connect', 'disconnect', 'stop') or args.get('axis') is not None:
            raise CommandError('2基板モードの個別操作にはboard:0/1を指定してください')
        results = []; errors = []
        for index, backend in enumerate(self.backends):
            try:results.append(backend.execute(operation, args))
            except Exception as error:
                results.append({'error': str(error)}); errors.append(f'基板{index}: {error}')
        if errors:
            raise CommandError('; '.join(errors))
        return {'boards': results}

    def close(self):
        # 応答待ちの終了処理より先に、両方の緊急停止経路へ要求を送る。
        for backend in self.backends:
            try:backend.execute('stop')
            except Exception:pass
        errors = []
        for backend in self.backends:
            try:backend.close()
            except Exception as error:errors.append(error)
        if errors:raise errors[0]


def create_multi_backend(args, cooldown_path=None):
    backends = []
    try:
        for index, options in enumerate(board_options(args)):
            backend = create_backend(**options, log_dir=args.log_dir,
                                     automatic_test=args.automatic_test, cooldown_path=cooldown_path)
            backends.append(backend)
            backend.recorder.metadata(board_slot=index, global_axes=[2*index,2*index+1],
                                      debug_offset=options['offset'], probe_serial=options['serial'])
        return MultiBackend(backends)
    except BaseException:
        for backend in backends:backend.close()
        raise
