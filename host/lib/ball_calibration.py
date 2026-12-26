"""正面のオレンジ球の色登録と、手動指定・背景走査による除外色の集計を行う。"""
import cv2
import numpy as np

from cm4.camera import calibration as cal, camera_accel


def front_roi(frame):
    """正面の球は距離により上下するので、左右中央付近で丸い橙色領域を探す。"""
    width = frame.shape[1]
    mask = camera_accel.color_mask(frame, np.array([168, 100, 45]), np.array([25, 255, 255]))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cal.KERNELS[3])
    candidates = []
    for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(c)
        distance = abs(x + w / 2 - width / 2)
        area = cv2.contourArea(c)
        if distance > width * 0.12 or area < 16 or min(w, h) < 0.5 * max(w, h):
            continue
        fill = area / (w * h)
        if fill >= 0.4:
            candidates.append((area * fill / (1 + distance / w), (x, y, w, h)))
    if not candidates:
        raise ValueError("正面に球が見つかりません。球全体を左ドラッグで囲んでください。")
    return max(candidates)[1]


def register_ball(frame, regions):
    """球の反射、影、カーペットを除き、色相の0をまたいで代表色を求める。"""
    selected = np.zeros(frame.shape[:2], np.uint8)
    for x, y, w, h in regions:
        selected[y:y+h, x:x+w] = 255
    colors = frame[selected != 0]
    if len(colors) < 12:
        raise ValueError("球全体を囲んでください。")
    pixels = cv2.cvtColor(colors[:, None], cv2.COLOR_BGR2HSV)[:, 0].astype(np.int16)
    hue = (pixels[:, 0] + 90) % 180 - 90
    valid = (hue >= -12) & (hue <= 25) & (pixels[:, 1] >= 100) & (pixels[:, 2] >= 45)
    if valid.sum() < 12:
        raise ValueError("橙色の画素が不足しています。球の色が濃い部分を含めてください。")
    center = int(round(np.median(hue[valid])))
    sat = int(np.clip(np.median(pixels[valid, 1]) - 35, 105, 175))
    value = int(np.clip(np.percentile(pixels[valid, 2], 10) - 20, 40, 80))
    # よく現れる色は、背景走査中に見つかっても除外しない。
    core = valid & (np.abs(hue - center) <= 5) & (pixels[:, 1] >= sat) & (pixels[:, 2] >= value)
    ids, counts = np.unique(cal.color_bins(colors[core]), return_counts=True)
    protected = ids[counts >= max(2, 0.005 * counts.sum())]
    if not protected.size:
        raise ValueError("球の代表色が定まりません。球を近づけてください。")
    return dict(hsv_min=[(center-5) % 180, sat, value], hsv_max=[(center+5) % 180, 255, 255],
                ball_bins=protected.tolist(), exclude_bins=[])


def background_colors(frame, params, min_pixels=1):
    """オープニング前にHSVを通る色だけを候補にする。"""
    mask = camera_accel.color_mask(frame, np.asarray(params["hsv_min"]), np.asarray(params["hsv_max"]))
    points = cv2.findNonZero(mask)
    if points is None:
        return np.empty(0, np.uint16)
    x, y = points[:, 0, :].T
    ids, counts = np.unique(cal.color_bins(frame[y, x]), return_counts=True)
    return ids[counts >= min_pixels]


class BackgroundScan:
    """一時的なJPEGノイズを除くため、画素数と出現フレーム数を別々に数える。"""
    def __init__(self, mode):
        self.mode = mode
        self.frames = 0
        self.hits = np.zeros(cal.BIN_COUNT, np.int64)

    def add(self, ids):
        self.frames += 1
        self.hits[ids] += 1

    def colors(self):
        return np.flatnonzero(self.hits >= 3).tolist()


def merge_exclusions(params, colors):
    protected = set(params.get("ball_bins", []))
    previous = set(params.get("exclude_bins", []))
    excluded = set(map(int, colors))
    combined = previous | (excluded - protected)
    return sorted(combined), len(combined - previous), len(excluded & protected)
