"""ビューワーで撮影・認識条件を編集し、固定画像の比較と実機統計を表示する。"""
import json
from pathlib import Path
import threading

import cv2
import numpy as np
import requests
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout,
    QLabel, QPushButton, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from cm4.camera import calibration as cal, camera_accel
from host.lib.cm4_camera_client import build_connection_config


def estimate(samples, background):
    """球の色相を円周上で展開し、背景と重なる余白を各軸で削る。"""
    h = samples[:, 0].astype(float)
    center = np.angle(np.exp(1j * h * np.pi / 90).mean()) * 90 / np.pi

    def unwrap(a):
        v = a.astype(float)
        v[:, 0] = (v[:, 0] - center + 90) % 180 - 90 + center
        return v

    lo, hi = np.percentile(unwrap(samples), (2, 98), axis=0)
    lower, upper = lo - [6, 35, 35], hi + [6, 35, 35]
    if len(background):
        bg = unwrap(background)
        bg = bg[((bg >= lower) & (bg <= upper)).all(axis=1)]
        for i in range(3):
            left, right = bg[:, i][bg[:, i] < lo[i]], bg[:, i][bg[:, i] > hi[i]]
            if left.size:
                lower[i] = (left.max() + lo[i]) / 2
            if right.size:
                upper[i] = (right.min() + hi[i]) / 2

    def bounds(a):
        return [int(a[0]) % 180, *a[1:].clip(0, 255).astype(int).tolist()]

    return bounds(np.floor(lower)), bounds(np.ceil(upper))


def graph(data, histogram=False):
    image = np.full((90, 456, 3), 35, np.uint8)
    for i, (values, color) in enumerate(zip(data, [(60, 175, 255), (110, 235, 130), (255, 180, 80)])):
        values = np.asarray(values, dtype=float)
        if histogram:
            values = np.histogram(values, bins=114, range=(0, 180 if i == 0 else 256))[0]
        valid = np.isfinite(values)
        if not valid.any():
            continue
        y = values[valid]
        pts = np.column_stack((np.linspace(0, 455, len(values))[valid],
                               28 + i * 30 - 26 * (y - y.min()) / max(np.ptp(y), 0.001)))
        cv2.polylines(image, [pts.astype(np.int32)], False, color, 1)
    pix = QPixmap()
    pix.loadFromData(cv2.imencode(".png", image)[1].tobytes())
    return pix


class Calibration(QWidget):
    done = Signal(object, str, object)

    def __init__(self, viewer):
        super().__init__()
        self.viewer = viewer
        self.done.connect(self.finish)
        self.fields = {}
        self.loading = False
        self.frozen = None
        self.stats_busy = False
        self.stats_generation = 0
        self.busy = False
        self.scope = QComboBox()
        self.scope.addItems(["両モード共通", "高速のみ", "高精細のみ"])
        self.scope.currentIndexChanged.connect(self.change_scope)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        root.addLayout(bar)
        bar.addWidget(self.scope)

        def button(layout, name, callback):
            b = QPushButton(name)
            b.clicked.connect(lambda: callback())
            layout.addWidget(b)
            return b

        button(bar, "共通値に戻す", self.inherit)
        self.freeze = button(bar, "画像を固定", self.pause)
        button(bar, "画像保存", self.save_image)
        self.outlines = QCheckBox("候補輪郭")
        bar.addWidget(self.outlines)
        self.status = QLabel()
        bar.addWidget(self.status, 1)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        self.defaults = cal.DEFAULT
        self.manual = QCheckBox("手動露出")
        self.manual.toggled.connect(self.edit)
        for title, names in [
            ("撮影", [("exposure", "露出 ×0.1 ms"), ("gain", "ゲイン"), ("frequency", "フリッカー補正")]),
            ("色抽出", [(c + "_" + side, c.upper() + label) for c in "hsv"
                       for side, label in (("min", " 下限"), ("max", " 上限"))]),
            ("形状", [("opening", "オープニング"), ("min_area", "最小面積"), ("max_area", "最大面積 (0 無制限)"),
                    ("min_radius", "最小半径"), ("circularity", "最小円形度")]),
        ]:
            tab = QWidget()
            self.tabs.addTab(tab, title)
            grid = QGridLayout(tab)
            for n, (key, label) in enumerate(names):
                row, col = n % 3, n // 3 * 3
                grid.addWidget(QLabel(label), row, col)
                if key in ("frequency", "opening"):
                    widget = QComboBox()
                    for text, value in ([("無効", 0), ("50 Hz", 1), ("60 Hz", 2)] if key == "frequency"
                                        else [("無効", 0), ("3×3", 3), ("5×5", 5), ("7×7", 7)]):
                        widget.addItem(text, value)
                    widget.currentIndexChanged.connect(self.edit)
                    grid.addWidget(widget, row, col+1, 1, 2)
                else:
                    lo, hi = cal.LIMITS.get(key, (0, 180 if key.startswith("h") else 255))
                    decimal = key in ("min_area", "max_area", "min_radius", "circularity")
                    widget = QDoubleSpinBox() if decimal else QSpinBox()
                    widget.setRange(lo, hi)
                    scale = 100 if decimal else 1
                    widget.setSingleStep(1 / scale if decimal else 1)
                    slider = QSlider(Qt.Horizontal)
                    widget.slider = slider
                    slider.setRange(lo * scale, hi * scale)
                    slider.valueChanged.connect(lambda x, w=widget, k=scale: w.setValue(x / k if k > 1 else x))
                    widget.valueChanged.connect(lambda x, s=slider, k=scale: s.setValue(round(x * k)))
                    widget.valueChanged.connect(self.edit)
                    grid.addWidget(slider, row, col+1)
                    grid.addWidget(widget, row, col+2)
                self.fields[key] = widget
            if title == "撮影":
                grid.addWidget(self.manual, 0, 3)
                grid.addWidget(QLabel("固定画像には撮影条件が反映されません。試行で確認してください。"), 1, 3)
            elif title == "色抽出":
                self.hist = QLabel("固定画像で球を左、背景を右ドラッグ")
                grid.addWidget(self.hist, 0, 6, 3, 1)
                tools = QHBoxLayout()
                grid.addLayout(tools, 3, 0, 1, 7)
                button(tools, "HSV推定", self.suggest)
                button(tools, "選択解除", self.clear_samples)
                self.compare = QCheckBox("固定時の設定で比較")
                self.compare.toggled.connect(self.preview)
                tools.addWidget(self.compare)
                self.region_label = QLabel()
                tools.addWidget(self.region_label)
                tools.addStretch()
        stats = QWidget()
        self.tabs.addTab(stats, "精度評価")
        layout = QHBoxLayout(stats)
        self.chart, self.metrics = QLabel(), QLabel()
        layout.addWidget(self.chart)
        layout.addWidget(self.metrics, 1)
        self.no_ball = QCheckBox("球なし試験")
        self.no_ball.toggled.connect(self.reset_stats)
        layout.addWidget(self.no_ball)
        button(layout, "計測開始", self.reset_stats)
        actions = QHBoxLayout()
        root.addLayout(actions)
        for title, action in [("試行（90秒）", "trial"), ("機体に保存", "save"), ("保存値に戻す", "restore")]:
            button(actions, title, lambda a=action: self.submit(a))
        actions.addStretch()
        button(actions, "読込", lambda: self.file(False))
        button(actions, "書出", lambda: self.file(True))
        button(actions, "初期値を編集欄へ", lambda: self.load(self.defaults))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.render = QTimer(self)
        self.render.setSingleShot(True)
        self.render.timeout.connect(self.preview)
        self.reset()

    @staticmethod
    def outline_mask(data, coords):
        mask = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if mask is None:
            return data
        overlay = cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(overlay, contours, -1, (0, 0, 255), 2)
        if coords[2]:
            for contour in contours:
                (x, y), _ = cv2.minEnclosingCircle(contour)
                if abs(x - coords[0]) < 0.02 and abs(y - coords[1]) < 0.02:
                    cv2.drawContours(overlay, [contour], -1, (0, 255, 0), 2)
                    break
        return cv2.imencode(".png", overlay, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tobytes()

    def reset(self):
        self.timer.stop()
        self.setEnabled(False)
        self.frozen = None
        self.freeze.setText("画像を固定")
        self.freeze.setEnabled(True)
        self.busy = self.stats_busy = False
        self.status.clear()
        self.chart.clear()
        self.metrics.clear()
        self.clear_samples()
        self.load(cal.DEFAULT)

    def connect_server(self, params):
        self.defaults = params["defaults"]
        self.applied = params["config"]
        self.was_trial = params.get("trial", False)
        self.load(params["config"])
        self.setEnabled(True)
        self.timer.start(500)
        self.status.setText("試行中" if params["trial"] else "機体設定を取得済み")

    def load(self, data):
        self.config = cal.normalize(json.loads(json.dumps(data)), self.defaults)
        self.change_scope()
        self.preview()

    def change_scope(self):
        self.mode = (None, "fast", "wide")[self.scope.currentIndex()]
        p = cal.effective(self.config, self.mode)
        self.loading = True
        self.manual.setChecked("exposure" in p)
        for key, widget in self.fields.items():
            if key in cal.LIMITS:
                value = p.get(key, 78 if key == "exposure" else 0)
            else:
                value = p["hsv_" + key[2:]]["hsv".index(key[0])]
            if isinstance(widget, QComboBox):
                widget.setCurrentIndex(widget.findData(value))
            else:
                widget.setValue(value)
        self.loading = False
        self.manual.setEnabled("exposure" not in self.defaults and not self.mode)
        self.enable_uvc()

    def enable_uvc(self):
        for key in cal.UVC:
            self.fields[key].setEnabled(self.manual.isChecked())
            if key != "frequency":
                self.fields[key].slider.setEnabled(self.manual.isChecked())

    def inherit(self):
        if self.mode:
            self.config["modes"].pop(self.mode, None)
            self.change_scope()
            self.preview()

    def edit(self):
        if self.loading:
            return
        self.enable_uvc()
        values = {k: w.currentData() if isinstance(w, QComboBox) else w.value()
                  for k, w in self.fields.items()}
        d = {k: values[k] for k in cal.LIMITS if self.manual.isChecked() or k not in cal.UVC}
        for side in ("min", "max"):
            d["hsv_" + side] = [values[c + "_" + side] for c in "hsv"]
        if self.mode:
            self.config["modes"][self.mode] = {k: v for k, v in d.items() if self.config.get(k) != v}
        else:
            self.config = dict(d, modes=self.config["modes"])
        self.render.start(70)

    def request(self, action, data=None):
        cancel = self.viewer._params_cancel
        generation = self.stats_generation
        base = build_connection_config(self.viewer.machine_no)["api_server"]

        def worker():
            try:
                if action in ("stats", "frame"):
                    r = requests.get(base + "/calibration/" + action, timeout=(1, 5))
                else:
                    r = requests.post(base + "/params", json=dict(action=action, config=data), timeout=(1, 12))
                if not r.ok:
                    raise ValueError(r.text[:120])
                result = r.content if action == "frame" else r.json()
            except Exception as exc:
                result = exc
            if not cancel.is_set():
                self.done.emit(cancel, action, (generation, result) if action == "stats" else result)

        threading.Thread(target=worker, daemon=True).start()

    def submit(self, action):
        if self.busy:
            return
        try:
            data = None if action in ("restore", "measure", "frame") else cal.normalize(self.config, self.defaults)
        except ValueError as exc:
            self.viewer.set_message(str(exc))
            return
        self.invalidate_stats()
        self.busy = True
        self.setEnabled(False)
        self.request(action, data)

    def finish(self, cancel, action, result):
        if cancel.is_set():
            return
        if action == "stats":
            self.stats_busy = False
            generation, result = result
            if generation != self.stats_generation or self.viewer.mode_busy:
                return
            if isinstance(result, Exception):
                self.status.setText("統計を取得できません")
            else:
                self.show_stats(result)
            return
        self.busy = False
        self.setEnabled(True)
        if isinstance(result, Exception):
            self.viewer.set_message(str(result)[:120])
            return
        if action == "measure":
            self.poll()
            return
        if action == "frame":
            self.frozen = cv2.imdecode(np.frombuffer(result, np.uint8), cv2.IMREAD_COLOR)
            if self.frozen is None:
                self.viewer.set_message("画像を取得できません")
                return
            self.baseline = cal.effective(self.config, self.frame_mode())
            self.viewer.set_message("固定画像のプレビューです。実機の撮影・認識は続いています。")
            self.freeze.setText("ライブに戻す")
            self.viewer.refresh_modes()
            self.tabs.setCurrentIndex(1)
            self.preview()
        else:
            self.applied = result["config"]
            self.was_trial = action == "trial"
            self.load(result["config"])
            self.viewer.set_message({"save": "機体に保存しました", "restore": "保存値に戻しました",
                                     "trial": "実機で試行中です。90秒後に保存値に戻ります。"}[action])

    def pause(self):
        if self.frozen is None:
            self.submit("frame")
        else:
            self.frozen = None
            self.viewer.set_message("ライブ表示に戻りました。")
            self.clear_samples()
            self.freeze.setText("画像を固定")
            self.viewer.refresh_modes()

    def frame_mode(self):
        return "wide" if self.frozen.shape[1] == 1280 else "fast"

    def preview(self):
        if self.frozen is None:
            return
        p = self.baseline if self.compare.isChecked() else cal.effective(self.config, self.frame_mode())
        try:
            cal.check(p)
        except ValueError as exc:
            self.viewer.set_message(str(exc))
            return
        image = self.frozen.copy()
        x, y, area, radius, mask = cal.detect(image, p, camera_accel.color_mask, image)
        for bg, (a, b, w, h) in self.regions:
            cv2.rectangle(image, (a, b), (a+w, b+h), (255, 180, 0) if bg else (0, 255, 255), 2)
        for name, frame in (("raw", image), ("mask", mask)):
            self.viewer.update_frame(name, cv2.imencode(".png", frame, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tobytes(), (x,y,area))

    def clear_samples(self):
        self.regions = []
        self.hist.setText("固定画像で球を左、背景を右ドラッグ")
        self.region_label.clear()
        self.viewer.raw_label.clear_selection()
        self.compare.setChecked(False)
        self.preview()

    def region(self, roi, bg=False):
        if self.frozen is None:
            self.viewer.set_message("先に「画像を固定」を押し、球の内側を左、背景を右ドラッグしてください。")
            return
        self.regions.append((bg, roi))
        self.viewer.raw_label.clear_selection()
        self.suggest(False)
        self.preview()

    def suggest(self, apply=True):
        samples = [[], []]
        for bg, (x,y,w,h) in self.regions:
            samples[int(bg)].append(cv2.cvtColor(self.frozen[y:y+h,x:x+w], cv2.COLOR_BGR2HSV).reshape(-1,3))
        self.region_label.setText(f"球 {len(samples[0])}  背景 {len(samples[1])}  ヒストグラム H / S / V")
        if not samples[0]:
            return
        ball = np.concatenate(samples[0])
        self.hist.setPixmap(graph(ball.T, True))
        if apply:
            low, high = estimate(ball, np.concatenate(samples[1]) if samples[1] else [])
            target = self.config["modes"].setdefault(self.mode, {}) if self.mode else self.config
            target.update(hsv_min=low, hsv_max=high)
            self.change_scope()
            self.compare.setChecked(False)
            self.preview()

    def save_image(self):
        if self.frozen is None:
            self.viewer.set_message("画像を固定してから保存してください。")
            return
        name, _ = QFileDialog.getSaveFileName(self, "原画像を保存", "ball.png", "PNG (*.png)")
        if name:
            try:
                Path(name).write_bytes(cv2.imencode(".png", self.frozen)[1].tobytes())
            except OSError as exc:
                self.viewer.set_message(str(exc))

    def file(self, save):
        dialog = QFileDialog.getSaveFileName if save else QFileDialog.getOpenFileName
        name, _ = dialog(self, "認識設定", "ball.json" if save else "", "JSON (*.json)")
        if not name:
            return
        try:
            if save:
                data = cal.normalize(self.config, self.defaults)
                Path(name).write_text(json.dumps(data, indent=2), encoding="utf-8")
            else:
                self.load(json.loads(Path(name).read_text(encoding="utf-8-sig")))
                self.viewer.set_message("編集欄に読み込みました。機体は未変更です。")
        except (ValueError, OSError) as exc:
            self.viewer.set_message(str(exc))

    def invalidate_stats(self):
        self.stats_generation += 1
        self.status.setText("統計の更新待ち")
        self.chart.clear()
        self.metrics.clear()

    def poll(self):
        if not self.stats_busy and not self.busy and not self.viewer.mode_busy:
            self.stats_busy = True
            self.request("stats")

    def reset_stats(self):
        self.submit("measure")

    def show_stats(self, data):
        if self.viewer.current_mode and data["mode"] != self.viewer.current_mode:
            self.invalidate_stats()
            return
        n = len(data["samples"])
        if data["remaining"]:
            state = f"試行 残り{data['remaining']}秒"
            self.was_trial = True
        else:
            state = "保存値で動作中"
            if self.was_trial:
                self.applied = None
                self.was_trial = False
                self.viewer.set_message("試行終了。編集欄の値を保持しています。「保存値に戻す」で再取得できます。")
        if self.config != self.applied:
            state += "（編集欄未反映）"
        self.status.setText(f"{state}   {data['mode']}   {data['fps']:.1f} fps   {n}/200 枚")
        if not n or self.tabs.currentIndex() != 3:
            return
        a = np.array(data["samples"])
        valid = a[:, 3] > 0
        kind = "誤検出" if self.no_ball.isChecked() else "検出"
        text = f"実機 {kind}率 {valid.mean():.1%}   画面端 {int(a[:,4].sum())}枚   認識 {a[:,5].mean():.2f} ms"
        a[~valid,:3] = np.nan
        self.chart.setPixmap(graph(a[:,:3].T))
        if valid.any():
            for key, values in zip(("X", "Y", "半径", "面積"), a[valid,:4].T):
                text += f"\n{key}   平均 {values.mean():.3f}    σ {values.std():.3f}"
                if key == "面積":
                    text += f"    CV {values.std()/values.mean():.1%}"
        self.metrics.setText(text)
