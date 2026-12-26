"""診断ツールのリポジトリ位置と共通FW更新部品への参照を解決する。"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = ROOT / 'Tool/log'
sys.path.insert(0, str(ROOT / 'Script'))
sys.path.insert(0, str(ROOT / 'Tool'))
