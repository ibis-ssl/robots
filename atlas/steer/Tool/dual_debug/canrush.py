"""CANRushの実機仕様に合わせたClassic CAN初期化。未対応のH/Yコマンドを送らない。"""
import time
from can import CanInitializationError, CanOperationError
from can.exceptions import error_check
from can.interfaces.slcan import slcanBus


class CanRushBus(slcanBus):
    def __init__(self, channel, **kwargs):
        kwargs.pop('interface', None)
        bitrate = kwargs.pop('bitrate', 1000000)
        if bitrate != 1000000:
            raise ValueError('CANRushはCAN 1 Mbpsで使用します')
        # Native USB CDC usually answers immediately. Allow settling through
        # the bounded C handshake instead of sleeping on every serial open.
        kwargs.setdefault('sleep_after_open', 0)
        super().__init__(channel, bitrate=None, **kwargs)

    def open(self):
        try:
            for command in ('C', 'M0', 'A0', 'S8', 'O'):
                for _ in range(4 if command == 'C' else 1):
                    self._write(command)
                    if self._await_open_ack(command):
                        break
                else:
                    raise CanInitializationError(f'CANRush初期化応答なし: {command}')
        except BaseException:
            self.serialPortOrig.close()
            raise

    def _await_open_ack(self, command):
        end = time.monotonic() + .5
        while (remaining := end-time.monotonic()) > 0:
            line = self._read(remaining)
            if line == '\r':
                return True
            if line is None:
                return False
            if '\x07' in line:
                if command == 'C':
                    return True
                raise CanInitializationError(f'CANRushが拒否: {command}')
        return False

    def _write(self, string):
        if not string.startswith('t'):
            return super()._write(string)
        # serial.writeは設定された送信タイムアウトを使う。pySerialのWindows
        # flushはキュー確認を50 ms刻みで待つため、周期データ送信では呼ばない。
        with error_check('Could not write to serial device'):
            self.serialPortOrig.write(string.encode('ascii') + self.LINE_TERMINATOR)

    def _read(self, timeout):
        # Windowsのシリアルで1 byteずつ呼ぶと周期帰還に保守応答が滞留する。
        # 一度の受信で複数行を保持し、SLCANパーサーには順番に一行ずつ渡す。
        end = None if timeout is None else time.monotonic() + timeout
        received = False
        with error_check('Could not read from serial device'):
            while True:
                delimiters = (self._buffer.find(b'\r'), self._buffer.find(b'\x07'))
                index = min((offset for offset in delimiters if offset >= 0), default=-1)
                if index >= 0:
                    line = bytes(self._buffer[:index + 1]).decode()
                    del self._buffer[:index + 1]
                    if line.endswith('\x07') and getattr(self, '_is_shutdown', True) is False:
                        raise CanOperationError('CANRush送信エラー(BEL)。停止して再接続します')
                    return line
                waiting = self.serialPortOrig.in_waiting
                if (received or not waiting) and end is not None and time.monotonic() >= end:
                    return None
                self._buffer.extend(self.serialPortOrig.read(min(waiting, 4096) or 1))
                received = True
