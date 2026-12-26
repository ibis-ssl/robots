"""テストからFW実行入口・開発ツールを参照するための共通パス設定。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
for folder in ('Script', 'Tool', 'Tool/diagnostics'):
    sys.path.insert(0, str(ROOT / folder))
