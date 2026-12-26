"""Orion・Atlasのアプリ用32ビットID。ビルド環境とSBCで共用する。"""
import datetime as dt
from pathlib import Path
import re

EPOCH = dt.date(2020, 1, 1)
JST = dt.timezone(dt.timedelta(hours=9))
FLAG = 1 << 31


def build_id(board, day=None):
    value = (Path(board) / "VERSION").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[1-9][0-9]{0,4}", value) or int(value) > 65535:
        raise ValueError(f"{board}/VERSION must be 1..65535")
    days = ((day or dt.datetime.now(JST).date()) - EPOCH).days
    if not 0 <= days < 32768:
        raise ValueError("FW date outside 15-bit range")
    return FLAG | (days << 16) | int(value)


def valid(value):
    return 0 < value <= 0xffffffff and (value < FLAG or (value & 0xffff) != 0)


def describe(value):
    if not value:
        return "-"
    if value & FLAG:
        day = EPOCH + dt.timedelta(days=(value >> 16) & 0x7fff)
        version = value & 0xffff
        return f"{day} v{version}" if version else "INVALID"
    return dt.datetime.fromtimestamp(value, JST).strftime("%Y-%m-%d legacy")


if __name__ == "__main__":
    import sys
    print(build_id(sys.argv[1]))
