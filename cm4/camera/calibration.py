"""CM4とPCで認識設定の検証、マスク処理、単一候補の選択を共有する。"""
from functools import lru_cache
import math

import cv2
import numpy as np

LIMITS = {
    "opening": (0, 7), "min_area": (0, 76800), "max_area": (0, 76800),
    "min_radius": (0, 200), "circularity": (0, 1),
    "exposure": (1, 5000), "gain": (0, 100), "frequency": (0, 2),
}
DEFAULT = dict(hsv_min=[0, 100, 100], hsv_max=[15, 255, 255],
               opening=5, min_area=0, max_area=0, min_radius=0, circularity=0)
COLOR_KEYS = ("ball_bins", "exclude_bins")
BIN_COUNT = 60 * 16 * 16
UVC = ("exposure", "gain", "frequency")
KERNELS = {n: np.ones((n, n), np.uint8) for n in (3, 5, 7)}


def check(p):
    for key in COLOR_KEYS:
        bins = p.get(key, [])
        if (not isinstance(bins, list) or len(bins) > BIN_COUNT
                or any(type(i) is not int or not 0 <= i < BIN_COUNT for i in bins)):
            raise ValueError(key)
    if set(p.get("ball_bins", [])).intersection(p.get("exclude_bins", [])):
        raise ValueError("球の保護色が除外色に含まれています")
    for key in ("hsv_min", "hsv_max"):
        v = p.get(key)
        if not isinstance(v, list) or len(v) != 3 or any(
                type(x) is not int or not 0 <= x <= m for x, m in zip(v, (180, 255, 255))):
            raise ValueError(key)
    if any(p["hsv_min"][i] > p["hsv_max"][i] for i in (1, 2)):
        raise ValueError("S・Vの下限が上限を超えています")
    for key, (lo, hi) in LIMITS.items():
        if key in UVC and not any(k in p for k in UVC):
            continue
        x = p.get(key)
        types = (int,) if key in (*UVC, "opening") else (float, int)
        if type(x) not in types or not lo <= x <= hi:
            raise ValueError(key)
    if p["opening"] not in (0, 3, 5, 7):
        raise ValueError("opening")
    if p["max_area"] and p["max_area"] < p["min_area"]:
        raise ValueError("最大面積が最小面積より小さいです")


def normalize(data, defaults=DEFAULT):
    if not isinstance(data, dict) or not {"hsv_min", "hsv_max"} <= data.keys():
        raise ValueError("HSV設定がありません")
    modes = data.get("modes", {})
    if not isinstance(modes, dict) or modes.keys() - {"fast", "wide"}:
        raise ValueError("modes")
    base = {**defaults, **data}
    base.pop("modes", None)
    allowed = set(DEFAULT) | set(UVC) | set(COLOR_KEYS)
    if base.keys() - allowed:
        raise ValueError("未対応の設定項目があります")
    check(base)
    for mode, patch in modes.items():
        if not isinstance(patch, dict) or patch.keys() - allowed:
            raise ValueError(mode)
        if any(k in patch for k in UVC) and "exposure" not in base:
            raise ValueError("共通の手動露出を先に設定してください")
        check({**base, **patch})
    return dict(base, modes=modes)


def effective(config, mode):
    return {**{k: v for k, v in config.items() if k != "modes"},
            **config.get("modes", {}).get(mode, {})}


def select(mask, p=DEFAULT, overlay=None):
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    scale = mask.shape[1] / 320
    best = None
    result = (0, 0, 0, 0)
    largest = -1
    for c in contours:
        area = cv2.contourArea(c)
        if area < 1 or area <= largest or area < p["min_area"] * scale**2 or (
                p["max_area"] and area > p["max_area"] * scale**2):
            continue
        if p["circularity"]:
            length = cv2.arcLength(c, True)
            if not length or 4 * math.pi * area < p["circularity"] * length**2:
                continue
        (x, y), radius = cv2.minEnclosingCircle(c)
        if radius < p["min_radius"] * scale:
            continue
        result = x, y, int(area), radius
        best, largest = c, area
    if overlay is not None:
        cv2.drawContours(overlay, contours, -1, (0, 0, 255), 2)
        if best is not None:
            cv2.drawContours(overlay, [best], -1, (0, 255, 0), 2)
    return result


def color_bins(bgr):
    """Hを3刻み、S・Vを16刻みに分け、各画素を1個の整数にする。"""
    hsv = cv2.cvtColor(bgr.reshape(-1, 1, 3), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    h, s, v = hsv.T
    return (h.astype(np.uint16) // 3) * 256 + (s & 240) + (v >> 4)


@lru_cache(maxsize=4)
def exclusion_table(bins):
    table = np.zeros(BIN_COUNT, np.uint8)
    table[list(bins)] = 255
    return table


def remove_colors(frame, mask, excluded):
    # 候補だけHSVに変換し、通常のNEON経路で全画面の色変換を避ける。
    points = cv2.findNonZero(mask)
    if points is not None:
        x, y = points[:, 0, :].T
        ids = color_bins(frame[y, x])
        reject = exclusion_table(tuple(excluded))[ids] != 0
        mask[y[reject], x[reject]] = 0


def detect(frame, p, color_mask, overlay=None):
    mask = color_mask(frame, np.asarray(p["hsv_min"]), np.asarray(p["hsv_max"]))
    if p.get("exclude_bins"):
        remove_colors(frame, mask, p["exclude_bins"])
    if p["opening"]:
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, KERNELS[p["opening"]])
    return (*select(mask, p, overlay), mask)
