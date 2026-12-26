"""AI CLI cooldown deadlines, retained across reconnects and CLI invocations."""
import json
import os
import time
import threading
from pathlib import Path
from .model import CommandError

_FILE_LOCK = threading.RLock()


class AiCooldown:
    def __init__(self, path=None, clock=time.time):
        self.path = Path(path) if path else None
        self.clock = clock
        self.until = [0.0, 0.0]
        self._load()
        if not any(self.until):
            self.hold((0, 1))

    def _load(self):
        if self.path and self.path.exists():
            values = json.loads(self.path.read_text(encoding='utf-8'))
            if len(values) != 2 or any(not isinstance(v, (int, float)) or not 0 <= v < float('inf') for v in values):
                raise CommandError('AI冷却待ち記録が不正です')
            self.until = values

    def remaining(self, axis):
        self._load()
        return max(0, self.until[axis] - self.clock())

    def require_ready(self, axes):
        for axis in axes:
            seconds = self.remaining(axis)
            if seconds:
                raise CommandError(f'M{axis}: AIデバッグの冷却待ち 残り{seconds:.1f}秒')

    def hold(self, axes, seconds=30):
        # 2基板のワーカースレッドで同じ冷却記録・一時ファイルを競合させない。
        with _FILE_LOCK:
            self._hold(axes, seconds)

    def _hold(self, axes, seconds):
        self._load()
        for axis in axes:
            self.until[axis] = self.clock() + seconds
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(f'.{os.getpid()}.tmp')
            temporary.write_text(json.dumps(self.until), encoding='utf-8')
            temporary.replace(self.path)


def cli_cooldown_path():
    return Path(os.environ.get('LOCALAPPDATA', Path.home() / '.cache')) / 'dual-debug' / 'ai-cooldown.json'
