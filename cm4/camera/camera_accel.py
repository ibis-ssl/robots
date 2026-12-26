"""MJPEGの原寸展開とCM4向けのHSV高速処理を提供する。"""
import ctypes as ct
from pathlib import Path

import cv2
import numpy as np


def _load_turbo():
    try:
        lib = ct.CDLL("libturbojpeg.so.0")
        lib.tjInitDecompress.restype = ct.c_void_p
        lib.tjDestroy.argtypes = [ct.c_void_p]
        packet = [ct.c_void_p, ct.c_void_p, ct.c_ulong]
        lib.tjDecompressHeader3.argtypes = packet + [ct.POINTER(ct.c_int)] * 4
        lib.tjDecompress2.argtypes = packet + [ct.c_void_p] + [ct.c_int] * 5
        return lib
    except (OSError, AttributeError):
        return None


def _load_neon():
    try:
        lib = ct.CDLL(str(Path(__file__).with_name("red_mask.so")))
        lib.red_mask.restype = None
        lib.red_mask.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_size_t, ct.c_void_p, ct.c_void_p]
        return lib.red_mask
    except (OSError, AttributeError):
        return None


TURBO = _load_turbo()
NEON = _load_neon()


class Decoder:
    """各ワーカーが独立したハンドルを所有する。"""

    def __init__(self):
        self.handle = TURBO.tjInitDecompress() if TURBO else None

    def close(self):
        if self.handle:
            TURBO.tjDestroy(self.handle)
            self.handle = None

    def decode(self, packet, width, height):
        if not packet.size:
            return None
        if self.handle:
            args = (self.handle, packet.ctypes.data, packet.nbytes)
            w, h, sub, color = (ct.c_int() for _ in range(4))
            if TURBO.tjDecompressHeader3(*args, w, h, sub, color) != 0:
                return None
            # 解像度切り替え時、別サイズのJPEGを出力バッファに展開しない。
            if (w.value, h.value) != (width, height):
                return None
            image = np.empty((height, width, 3), np.uint8)
            # TJPF_BGR、通常のDCTと色差補間を使う。
            if TURBO.tjDecompress2(*args, image.ctypes.data, width, 0, height, 1, 0) == 0:
                return image
        image = cv2.imdecode(packet, cv2.IMREAD_COLOR)
        if image is None or image.shape[:2] != (height, width):
            return None
        return image


def color_mask(frame, lo, hi):
    wrapped = lo[0] > hi[0]
    if (NEON and hi[0] < 30 and (not wrapped or lo[0] > 150)
            and frame.dtype == np.uint8 and frame.flags.c_contiguous
            and frame.ndim == 3 and frame.shape[2] == 3 and frame.size % 48 == 0):
        mask = np.empty(frame.shape[:2], np.uint8)
        low, high = lo.astype(np.uint8), hi.astype(np.uint8)
        NEON(frame.ctypes.data, mask.ctypes.data, mask.size, low.ctypes.data, high.ctypes.data)
        return mask
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    if not wrapped:
        return cv2.inRange(hsv, lo, hi)
    low, high = lo.copy(), hi.copy()
    low[0], high[0] = 0, 179
    return cv2.bitwise_or(cv2.inRange(hsv, low, hi), cv2.inRange(hsv, lo, high))
