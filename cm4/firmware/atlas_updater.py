"""AtlasのSPI更新で使うイメージ検証、版照会、CAN転送を担当する。"""
import secrets
import struct
import time
from typing import NamedTuple
import zlib


if __package__:
    from . import main_ab_updater as ab, fw_identity
else:
    import main_ab_updater as ab, fw_identity


MAIN, STEER0, STEER1, POWER = range(4)
INFO, BEGIN, DATA, COMMIT, ENTER, CONFIRM, VERSION, ABORT, RESTART = range(9)
VERSION_QUERY, VERSION_READ, BEGIN_V2 = 9, 10, 11
IDLE, STAGING, RUNNING, DONE, FAILED = range(5)


class Reply(NamedTuple):
    rejected: int
    state: int
    step: int
    error: int
    size: int
    staged: int
    written: int
    crc: int
    build: int


class Link:
    def __init__(self, port):
        self.port = port
        self.seq = secrets.randbelow(65536)

    def ready(self, slot, state, image):
        time.sleep(1)
        end = time.monotonic()+10
        while time.monotonic() < end:
            r = self.ask(MAIN)
            if r.step != slot or r.state != state or r.crc != ab.crc32c(image) or r.size != len(image):
                raise RuntimeError(f"起動イメージ不一致 {r}")
            if r.error == 1:
                print("Main", r, flush=True)
                return r
            if r.error == 2:
                break
            time.sleep(.2)
        raise RuntimeError(f"周辺基板起動未完了 {r}")


def validate_main(image, slot):
    ab.validate_image(image, slot)
    if image[0x400:0x408] != b"ATLASJ13":
        raise ValueError("Atlas Main以外のイメージ")


def describe(target, image):
    power = target == POWER
    if target not in (POWER, STEER0, STEER1) or not 0x408 <= len(image) <= (0x1b800 if power else 0x18000):
        raise ValueError("対象またはサイズ不正")
    sp, pc = struct.unpack_from("<II", image)
    if not (0x20000000 < sp <= (0x20008000 if power else 0x20020000) and sp % 8 == 0
            and pc & 1 and 0x08004000 <= pc-1 < 0x08004000+len(image)):
        raise ValueError("ベクター不正")
    if power:
        tag, build = struct.unpack_from("<4sI", image, 0x400)
        if tag != b"FWVR" or not fw_identity.valid(build):
            raise ValueError("電源基板の識別子不正")
        return ab.crc32c(image), build
    if struct.unpack_from("<II", image, 0x200) != (0x34444344, 3):
        raise ValueError("ステア基板の識別子不正")
    return zlib.crc32(image), 0


def read_version(link, target, slot=0):
    """各回の要求でキャッシュを更新し、照会失敗を過去の成功と区別する。"""
    link.ask(target, VERSION_QUERY, slot)
    deadline = time.monotonic() + 1.5
    while True:
        r = link.ask(target, VERSION_READ, slot)
        if r.state != RUNNING or time.monotonic() >= deadline:
            return r
        time.sleep(.05)


def update_can(link, target, image, *, v2=False):
    crc, build = describe(target, image)
    if v2:
        if target not in (STEER0, STEER1):
            raise ValueError("V2はステア専用です")
        tag, build = struct.unpack_from("<4sI", image, 0x400)
        if tag != b"FWVR" or not fw_identity.valid(build):
            raise ValueError("ステアのビルドID不正")
        crc = ab.crc32c(image)
    print(f"target={target} size={len(image)} crc={crc:08X} build={build:08X} {fw_identity.describe(build)}", flush=True)
    link.ask(target, BEGIN_V2 if v2 else BEGIN, len(image), struct.pack("<II", crc, build))
    block = 896 if target == POWER else len(image)
    last = None
    for start in range(0, len(image), block):
        end = min(start+block, len(image))
        for at in range(start, end, 48):
            part = image[at:min(at+48, end)]
            r = link.ask(target, DATA, at, part)
            if r.staged != at+len(part)-start or r.state != STAGING:
                raise RuntimeError(r)
        try:
            r = link.ask(target, COMMIT)
        except TimeoutError:
            r = link.ask(target)
        deadline = time.monotonic()+180
        while r.state == RUNNING:
            if time.monotonic() > deadline:
                raise TimeoutError(r)
            if last != r.written//8192:
                last = r.written//8192
                print("written", r.written, flush=True)
            time.sleep(.04)
            r = link.ask(target)
        if end < len(image) and (r.state != STAGING or r.written != end):
            raise RuntimeError(r)
    if (r.state != DONE or r.crc != crc or r.size != len(image)
            or r.written != len(image) or r.build != build):
        raise RuntimeError(r)
    print("verified", r)


def show_can_status(link):
    # ステアの転送中・中断後はMainが他基板の照会を禁止するため状態だけを読む。
    statuses = {}
    for target in (STEER0, STEER1, POWER):
        statuses[target] = link.ask(target)
        print(target, statuses[target])
    if any(statuses[t].state in (STAGING, RUNNING, FAILED) for t in (STEER0, STEER1)):
        print("ステアの更新状態を確認してください。電源版の再照会を省略しました")
    elif statuses[POWER].state == IDLE:
        link.ask(POWER, VERSION)
        time.sleep(.3)
        version = link.ask(POWER)
        print("power version", version if version.build else "未取得")
