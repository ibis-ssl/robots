"""GUI/CLI共通の2基板接続設定と個体重複・RTTポート衝突の検証を担当する。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from .transports import detect


def board_options(args, *, can_routes=None):
    route = 'mock' if getattr(args, 'snapshot', None) else args.transport
    if can_routes is not None:
        route = 'can'
    channel = args.channel
    if route == 'auto':
        found = detect()
        route = found['selected']
        if not channel and found['adapters']:
            channel = found['adapters'][0]['channel']
    second_channel = args.channel2 or channel
    if can_routes is None and route == 'can' and args.offset == args.offset2 and str(channel).casefold() == str(second_channel).casefold():
        raise ValueError('同じCANチャネルの2基板には異なるoffsetを指定してください')
    if route == 'rtt':
        if not 1 <= args.port <= 65533 or not 1 <= args.port2 <= 65533:
            raise ValueError('RTTポートは1〜65533で指定してください')
        if abs(args.port-args.port2) < 3:
            raise ValueError('RTTポートは各基板3ポート使うため3以上離してください')
        if args.host in ('127.0.0.1', 'localhost', '::1'):
            if not args.serial or not args.serial2 or args.serial.upper() == args.serial2.upper():
                raise ValueError('RTTの2基板接続には異なる--serialと--serial2が必要です')
    (channel, offset), (second_channel, second_offset) = (
        can_routes if can_routes is not None else ((channel, args.offset), (second_channel, args.offset2))
    )
    return [dict(transport=route, host=args.host, channel=channel, offset=offset,board_id=0,
                 serial=args.serial, port=args.port),
            dict(transport=route, host=args.host, channel=second_channel, offset=second_offset,board_id=1,
                 serial=args.serial2, port=args.port2)]


def _probe_can_channel(channel):
    from can import CanError
    from .atlas_protocol import MaintenanceWire
    from .model import CommandError
    from .rpc import BOARD

    matches = []
    errors = []
    # 2つの保守アドレスを照会する間は同じシリアルポートを共有する。
    with ExitStack() as wires:
        for offset in (0, 16):
            wire = MaintenanceWire(channel, offset)
            wires.callback(wire.close)
            wire.reply_timeout = .2
            try:
                wire.connect()
                board_id = wire.call(BOARD, value=20)
                if board_id in (0, 1):
                    matches.append((board_id, (channel, offset)))
            except TimeoutError:
                continue
            except (CanError, CommandError, OSError) as error:
                errors.append(f'{channel} / offset {offset}: {error}')
    return matches, errors


def discover_can_routes(channels):
    """Read the saved board IDs, overlapping requests on independent ports."""
    channels = tuple(channels)
    found = {0: [], 1: []}
    errors = []
    with ThreadPoolExecutor(max_workers=max(1, min(4, len(channels)))) as pool:
        for matches, channel_errors in pool.map(_probe_can_channel, channels):
            for board_id, route in matches:
                found[board_id].append(route)
            errors.extend(channel_errors)

    routes, unavailable = [], {}
    for board_id, matches in found.items():
        if len(matches) == 1:
            routes.append(matches[0])
            continue
        routes.append((None, 0))
        if matches:
            locations = ' / '.join(f'{port} offset {offset}' for port, offset in matches)
            unavailable[board_id] = f'基板ID {board_id} が重複しています（{locations}）'
        elif not channels:
            unavailable[board_id] = 'USB-CANが見つかりません'
        else:
            unavailable[board_id] = f'基板ID {board_id} が見つかりません'
            if errors:
                unavailable[board_id] += '\n' + '\n'.join(errors)
    return routes, unavailable


def add_board_arguments(parser, *, fixed_pair=False):
    parser.add_argument('--boards', type=int, choices=(2,) if fixed_pair else (1, 2), default=2 if fixed_pair else 1)
    parser.add_argument('--channel2'); parser.add_argument('--serial2', default='')
    parser.add_argument('--port2', type=int, default=19031)
    parser.add_argument('--offset2', type=int, choices=(0, 16), default=0 if fixed_pair else 16)
