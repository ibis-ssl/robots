# このファイルはホスト側カメラデバッグ GUI を担当する。
# host.lib.cm4_camera_client を利用して画像表示、座標表示、HSV 調整、ROI からの自動推定を行う。
import argparse
import sys
import threading
import time

from host.lib.cm4_camera_client import (
    DEFAULT_MACHINE_NO,
    apply_hsv_params,
    build_connection_config,
    build_debug_connection_config,
    create_coord_socket,
    estimate_hsv_params_from_frame_bytes,
    fetch_frame,
    iter_frame_pairs,
    fetch_hsv_params,
    set_camera_mode,
)

try:
    from PySide6.QtCore import QObject, QRect, Qt, Signal
    from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QFormLayout,
        QGroupBox,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QSlider,
        QSpinBox,
        QVBoxLayout,
        QWidget,
    )
except ImportError as exc:
    raise SystemExit(f"PySide6 is required for cam_viewer.py: {exc}")


SOURCE_FRAME_SIZE = (320, 240)
DISPLAY_FRAME_SIZE = (480, 360)
FRAME_FETCH_INTERVAL = 0.1
HSV_DEFAULTS = {"h_min": 0, "h_max": 15, "s_min": 100, "s_max": 255, "v_min": 100, "v_max": 255}
HSV_LIMITS = {"h_min": 180, "h_max": 180, "s_min": 255, "s_max": 255, "v_min": 255, "v_max": 255}


class FrameLabel(QLabel):
    roi_selected = Signal(tuple)

    def __init__(self):
        super().__init__()
        self.setFixedSize(*DISPLAY_FRAME_SIZE)
        self.setAlignment(Qt.AlignCenter)
        self.source_size = SOURCE_FRAME_SIZE
        self._pixmap = None
        self._selection_start = None
        self._selection_end = None

    def set_frame_pixmap(self, pixmap):
        self._pixmap = pixmap
        self.update()

    def clear_selection(self):
        self._selection_start = None
        self._selection_end = None
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._selection_start = event.position().toPoint()
            self._selection_end = self._selection_start
            self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._selection_start is not None:
            self._selection_end = event.position().toPoint()
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._selection_start is not None:
            self._selection_end = event.position().toPoint()
            rect = QRect(self._selection_start, self._selection_end).normalized()
            rect = rect.intersected(self.rect())
            if rect.width() > 3 and rect.height() > 3:
                scale_x = self.source_size[0] / self.width()
                scale_y = self.source_size[1] / self.height()
                roi = (
                    int(rect.x() * scale_x),
                    int(rect.y() * scale_y),
                    max(1, int(rect.width() * scale_x)),
                    max(1, int(rect.height() * scale_y)),
                )
                self.roi_selected.emit(roi)
            self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        if self._pixmap is not None:
            painter.drawPixmap(0, 0, self._pixmap)
        else:
            painter.fillRect(self.rect(), QColor("#202020"))

        if self._selection_start is not None and self._selection_end is not None:
            rect = QRect(self._selection_start, self._selection_end).normalized()
            painter.setPen(QPen(QColor("#00ff88"), 2))
            painter.drawRect(rect)
        painter.end()


class ViewerSignals(QObject):
    frame_ready = Signal()
    coords_ready = Signal(str)
    connection_ready = Signal(str)
    message_ready = Signal(str)
    mode_done = Signal(object, str)
    mode_access = Signal(object, bool)
    params_ready = Signal(object, object)
    roi_estimated = Signal(dict)


class CameraWindow(QWidget):
    def __init__(self, machine_no=DEFAULT_MACHINE_NO):
        super().__init__()
        self.machine_no = machine_no
        self.coords_text = "000,000,000,000"
        self.coords_received = False
        self.paired_coords = None
        self.running = True
        self._params_cancel = threading.Event()
        self.signals = ViewerSignals()
        self._pair_lock = threading.Lock()
        self._pending_pair = None
        self.slider_map = {}
        self.last_raw_frame_bytes = None

        self._setup_ui()
        self.signals.frame_ready.connect(self.show_latest_pair)
        self.signals.coords_ready.connect(self.update_coords)
        self.signals.connection_ready.connect(self.update_connection_label)
        self.signals.message_ready.connect(self.set_message)
        self.signals.mode_done.connect(self.finish_mode_switch)
        self.signals.mode_access.connect(self.update_mode_access)
        self.signals.params_ready.connect(self.apply_server_params)
        self.signals.roi_estimated.connect(self.apply_estimated_params)

        self.apply_connection(self.machine_no)
        threading.Thread(target=self.frame_loop, daemon=True).start()
        threading.Thread(target=self.coord_loop, daemon=True).start()

    def _setup_ui(self):
        self.setWindowTitle("Ball Tracker")
        self.resize(920, 760)

        root_layout = QVBoxLayout(self)

        header_layout = QHBoxLayout()
        header_layout.addWidget(QLabel("機体番号"))

        self.machine_spin = QSpinBox()
        self.machine_spin.setRange(0, 155)
        self.machine_spin.setValue(self.machine_no)
        header_layout.addWidget(self.machine_spin)

        update_button = QPushButton("接続先を更新")
        update_button.clicked.connect(self.on_apply_connection)
        header_layout.addWidget(update_button)
        self.mode_label = QLabel()
        self.mode_buttons = {}
        for mode, title in (("fast", "高速"), ("wide", "高精細")):
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, m=mode: self.switch_mode(m))
            self.mode_buttons[mode] = button
            header_layout.addWidget(button)
        header_layout.addWidget(self.mode_label)
        header_layout.addStretch()
        root_layout.addLayout(header_layout)

        self.connection_label = QLabel("")
        root_layout.addWidget(self.connection_label)

        self.message_label = QLabel("Ready")
        root_layout.addWidget(self.message_label)

        image_layout = QHBoxLayout()
        self.raw_label = FrameLabel()
        self.raw_label.roi_selected.connect(self.on_roi_selected)

        self.mask_label = QLabel()
        self.mask_label.setFixedSize(*DISPLAY_FRAME_SIZE)
        self.mask_label.setAlignment(Qt.AlignCenter)
        # 共通座標1単位を1.5表示画素に固定し、撮影範囲外は余白にする。
        # ROIのマウス座標には画像部分だけが含まれる。
        for label in (self.raw_label, self.mask_label):
            panel = QWidget()
            panel.setFixedSize(*DISPLAY_FRAME_SIZE)
            panel.setStyleSheet("background-color: #202020;")
            layout = QVBoxLayout(panel)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(label, 0, Qt.AlignCenter)
            image_layout.addWidget(panel)
        root_layout.addLayout(image_layout)

        root_layout.addWidget(QLabel("raw 画像をドラッグすると ROI から HSV を推定します。"))
        coords_layout = QHBoxLayout()
        self.common_coords = QCheckBox("共通座標（中心原点）")
        self.common_coords.setChecked(True)
        self.common_coords.toggled.connect(self.refresh_coords)
        coords_layout.addWidget(self.common_coords)
        self.coords_label = QLabel("観測待ち")
        coords_layout.addWidget(self.coords_label, 1)
        root_layout.addLayout(coords_layout)

        hsv_group = QGroupBox("HSV")
        hsv_layout = QFormLayout(hsv_group)
        for key in ("h_min", "h_max", "s_min", "s_max", "v_min", "v_max"):
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, HSV_LIMITS[key])
            slider.setValue(HSV_DEFAULTS[key])
            self.slider_map[key] = slider
            hsv_layout.addRow(key.upper(), slider)
        root_layout.addWidget(hsv_group)

        button_layout = QHBoxLayout()
        estimate_button = QPushButton("ROI 推定値を再適用")
        estimate_button.clicked.connect(self.on_reapply_last_roi)
        button_layout.addWidget(estimate_button)

        apply_button = QPushButton("Apply")
        apply_button.clicked.connect(self.on_apply_hsv)
        button_layout.addWidget(apply_button)
        button_layout.addStretch()
        root_layout.addLayout(button_layout)

        self.last_estimated_params = None

    def closeEvent(self, event):
        self.running = False
        self._params_cancel.set()
        super().closeEvent(event)

    def on_apply_connection(self):
        self.apply_connection(self.machine_spin.value())

    def apply_connection(self, machine_no):
        self.machine_no = machine_no
        self.mode_busy = False
        self.mode_enabled = False
        self.current_mode = None
        self.mode_size = None
        self.refresh_modes()
        config = build_debug_connection_config(machine_no)
        self.coords_text = "000,000,000,000"
        self.coords_received = False
        self.paired_coords = None
        self.last_raw_frame_bytes = None
        self.last_estimated_params = None
        self.raw_label.clear_selection()
        host_interface = config.get("host_interface") or "unknown"
        host_ip = config.get("host_ip") or "unknown"
        self.signals.connection_ready.emit(
            f"機体{machine_no}: {config['api_server']} / {config['mcast_group']}:{config['mcast_port']} / "
            f"host {host_ip} ({host_interface})"
        )
        self.refresh_coords()

        self._params_cancel.set()
        cancel = self._params_cancel = threading.Event()
        self.set_message(f"機体{machine_no} のカメラ設定を取得中です")

        def worker():
            while not cancel.is_set():
                try:
                    params = fetch_hsv_params(machine_no)
                except Exception as exc:
                    if not cancel.is_set():
                        self.signals.params_ready.emit(cancel, type(exc).__name__)
                    cancel.wait(2)
                    continue
                if not cancel.is_set():
                    self.signals.params_ready.emit(cancel, params)
                return

        threading.Thread(target=worker, daemon=True).start()

    def update_connection_label(self, text):
        self.connection_label.setText(text)

    def set_message(self, text):
        self.message_label.setText(text)

    def apply_server_params(self, cancel, params):
        if cancel.is_set():
            return
        if isinstance(params, str):
            self.set_message(
                f"機体{self.machine_no} のカメラ設定を再取得します（{params}）。"
                "機体側のカメラサーバーが起動しているか確認してください。"
            )
            return
        self.mode_enabled = params.get("mode_switch") is True
        self.refresh_modes()
        hsv_min = params.get("hsv_min", [])
        hsv_max = params.get("hsv_max", [])
        if len(hsv_min) != 3 or len(hsv_max) != 3:
            self.set_message("カメラのHSV設定が不正です")
            return
        self.set_message(f"機体{self.machine_no} の現在パラメータを取得しました")

        self.slider_map["h_min"].setValue(int(hsv_min[0]))
        self.slider_map["h_max"].setValue(int(hsv_max[0]))
        self.slider_map["s_min"].setValue(int(hsv_min[1]))
        self.slider_map["s_max"].setValue(int(hsv_max[1]))
        self.slider_map["v_min"].setValue(int(hsv_min[2]))
        self.slider_map["v_max"].setValue(int(hsv_max[2]))

    def update_mode_access(self, cancel, enabled):
        if not cancel.is_set():
            self.mode_enabled = enabled
            self.refresh_modes()

    def refresh_modes(self):
        for mode, button in self.mode_buttons.items():
            button.setEnabled(self.mode_enabled and not self.mode_busy and mode != self.current_mode)
        text = "映像待ち"
        if self.mode_size:
            width, height = self.mode_size
            title = "高精細" if self.current_mode == "wide" else "高速"
            text = f"{title} {width}×{height}"
        if self.mode_busy:
            text = "切り替え中…"
        elif not self.mode_enabled:
            text += "（サーバー側で切替無効）"
        self.mode_label.setText(text)

    def switch_mode(self, mode):
        number, cancel = self.machine_no, self._params_cancel
        self.mode_busy = True
        self.refresh_modes()
        self.raw_label.clear_selection()
        self.last_estimated_params = None

        def worker():
            error = ""
            try:
                set_camera_mode(number, mode)
            except Exception as exc:
                error = str(exc)
            if not cancel.is_set():
                self.signals.mode_done.emit(cancel, error)

        threading.Thread(target=worker, daemon=True).start()

    def finish_mode_switch(self, cancel, error):
        if cancel.is_set():
            return
        self.mode_busy = False
        self.refresh_modes()
        self.set_message(f"モード切り替え失敗: {error}" if error else "撮影モードを変更しました")

    def on_apply_hsv(self):
        hsv_min = [self.slider_map["h_min"].value(), self.slider_map["s_min"].value(), self.slider_map["v_min"].value()]
        hsv_max = [self.slider_map["h_max"].value(), self.slider_map["s_max"].value(), self.slider_map["v_max"].value()]
        machine_no = self.machine_no

        def worker():
            try:
                apply_hsv_params(machine_no, hsv_min, hsv_max)
                self.signals.message_ready.emit(f"機体{machine_no} へ HSV を送信しました")
            except Exception as exc:
                self.signals.message_ready.emit(f"HSV 送信失敗: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def on_roi_selected(self, roi):
        if self.last_raw_frame_bytes is None:
            self.set_message("raw 画像が未取得のため ROI 推定できません")
            return

        frame_bytes = self.last_raw_frame_bytes
        machine_no = self.machine_no

        def worker():
            try:
                estimated = estimate_hsv_params_from_frame_bytes(frame_bytes, roi)
                self.signals.roi_estimated.emit(estimated)
                apply_hsv_params(machine_no, estimated["hsv_min"], estimated["hsv_max"])
                self.signals.message_ready.emit(
                    f"ROI 推定を適用: H={estimated['hsv_min'][0]}..{estimated['hsv_max'][0]} "
                    f"S={estimated['hsv_min'][1]}..{estimated['hsv_max'][1]} "
                    f"V={estimated['hsv_min'][2]}..{estimated['hsv_max'][2]}"
                )
            except Exception as exc:
                self.signals.message_ready.emit(f"ROI 推定失敗: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def apply_estimated_params(self, estimated):
        self.last_estimated_params = estimated
        self.slider_map["h_min"].setValue(int(estimated["hsv_min"][0]))
        self.slider_map["h_max"].setValue(int(estimated["hsv_max"][0]))
        self.slider_map["s_min"].setValue(int(estimated["hsv_min"][1]))
        self.slider_map["s_max"].setValue(int(estimated["hsv_max"][1]))
        self.slider_map["v_min"].setValue(int(estimated["hsv_min"][2]))
        self.slider_map["v_max"].setValue(int(estimated["hsv_max"][2]))

    def on_reapply_last_roi(self):
        if self.last_estimated_params is None:
            self.set_message("再適用できる ROI 推定値がありません")
            return

        estimated = self.last_estimated_params
        machine_no = self.machine_no

        def worker():
            try:
                apply_hsv_params(machine_no, estimated["hsv_min"], estimated["hsv_max"])
                self.signals.message_ready.emit(f"ROI 推定値を機体{machine_no}へ再適用しました")
            except Exception as exc:
                self.signals.message_ready.emit(f"ROI 推定値の再適用失敗: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def frame_loop(self):
        previous = None
        while self.running:
            number = self.machine_no
            cancel = self._params_cancel
            reconnect = previous is cancel
            previous = cancel
            try:
                for raw, mask, coords in iter_frame_pairs(number, timeout=5):
                    if not self.running or self.machine_no != number or cancel.is_set():
                        break
                    if reconnect:
                        # 再接続時は編集途中のHSVを保ち、撮影モードの変更可否だけを更新する。
                        enabled = fetch_hsv_params(number).get("mode_switch") is True
                        self.signals.mode_access.emit(cancel, enabled)
                        reconnect = False
                    self.queue_pair(number, raw, mask, coords)
            except Exception:
                # 配信APIのない機体でも単画像を表示し、定期的に接続を再試行する。
                for _ in range(30):
                    if not self.running or self.machine_no != number:
                        break
                    try:
                        raw = fetch_frame(number, "raw")
                        mask = fetch_frame(number, "mask")
                        self.queue_pair(number, raw, mask, None)
                    except Exception:
                        time.sleep(0.5)
                        break
                    time.sleep(FRAME_FETCH_INTERVAL)

    def queue_pair(self, number, raw, mask, coords):
        # GUIが描画中でも受信を続け、未描画の組は最新1件だけ保持する。
        with self._pair_lock:
            notify = self._pending_pair is None
            self._pending_pair = (number, raw, mask, coords)
        if notify:
            self.signals.frame_ready.emit()

    def show_latest_pair(self):
        with self._pair_lock:
            pair, self._pending_pair = self._pending_pair, None
        if pair is not None:
            self.update_pair(*pair)

    def update_pair(self, number, raw, mask, coords):
        if number == self.machine_no:
            self.update_frame("raw", raw, coords)
            self.update_frame("mask", mask, coords)

    def coord_loop(self):
        sock = None
        active_machine_no = None

        while self.running:
            try:
                if active_machine_no != self.machine_no:
                    if sock is not None:
                        sock.close()
                    sock = create_coord_socket(self.machine_no, receive_timeout=1.0)
                    active_machine_no = self.machine_no

                data, _address = sock.recvfrom(1024)
                self.signals.coords_ready.emit(data.decode())
            except OSError:
                if sock is not None:
                    sock.close()
                sock = None
                active_machine_no = None
                time.sleep(0.5)
            except Exception:
                time.sleep(0.1)

        if sock is not None:
            sock.close()

    def update_coords(self, coords_text):
        self.coords_text = coords_text
        self.coords_received = True
        if self.paired_coords is None:
            self.refresh_coords()

    def refresh_coords(self):
        fields = self.coords_text.split(",")
        if self.paired_coords is not None:
            # 表示中の画像と同じフレームを使う。別経路のUDPとは到着順が異なる。
            x, y, area = self.paired_coords
            width, height = self.mode_size
            if (width, height) not in ((640, 480), (1280, 720)):
                self.coords_label.setText(f"画像 ({x}, {y})   面積 {area}")
                return
            scale = width // 320
            dx = (x - width // 2) / scale
            dy = (y - height // 2) / scale
            mode = "1" if self.current_mode == "wide" else "0"
            fps = fields[3] if len(fields) == 7 and fields[4] == mode else ""
        elif len(fields) == 7 and fields[4] in ("0", "1"):
            x, y, area, fps, mode, dx, dy = fields
        else:
            self.coords_label.setText("観測待ち" if not self.coords_received else f"画像 {self.coords_text}")
            return
        title = "高精細" if mode == "1" else "高速"
        if self.common_coords.isChecked():
            position = f"中心 ({dx:.3f}, {dy:.3f})" if self.paired_coords is not None else f"中心 ({dx}, {dy})"
        else:
            position = f"画像 ({x:.3f}, {y:.3f})" if self.paired_coords is not None else f"画像 ({x}, {y})"
        if str(area) == "0":
            position = "未検出"
        rate = f"   {fps} fps" if fps else ""
        self.coords_label.setText(f"{title}   {position}   面積 {area}{rate}")

    def update_frame(self, image_name, image_bytes, paired=None):
        try:
            image = QImage.fromData(image_bytes)
            if image.isNull():
                raise ValueError("画像のデコードに失敗しました")
            width, height = image.width(), image.height()
            wide = (width, height) in ((1280, 720), (960, 540))
            pixmap = QPixmap.fromImage(image).scaled(*DISPLAY_FRAME_SIZE, Qt.KeepAspectRatio)
            label = self.raw_label if image_name == "raw" else self.mask_label
            if label.size() != pixmap.size():
                label.setFixedSize(pixmap.size())
            if image_name == "raw":
                if self.raw_label.source_size != (width, height):
                    self.raw_label.clear_selection()
                self.raw_label.source_size = (width, height)
                mode = "wide" if wide or height == 180 else "fast"
                if self.mode_size != (width, height):
                    self.mode_size = (width, height)
                    self.current_mode = mode
                    self.refresh_modes()
                self.paired_coords = paired
                self.refresh_coords()

            coords = paired if paired is not None else self.coords_text.split(",")
            if paired is None and len(coords) == 7 and coords[4] != str(int(wide)):
                coords = []  # 異なる解像度の座標は使わない。
            if (
                (paired is not None or self.coords_received)
                and len(coords) >= 3
                and int(coords[2]) > 0
            ):
                x = int(float(coords[0]) * pixmap.width() / width)
                y = int(float(coords[1]) * pixmap.height() / height)
                if 0 <= x < pixmap.width() and 0 <= y < pixmap.height():
                    painter = QPainter(pixmap)
                    painter.setPen(QPen(Qt.red, 1))
                    painter.drawLine(x, 0, x, pixmap.height() - 1)
                    painter.drawLine(0, y, pixmap.width() - 1, y)
                    painter.end()

            if image_name == "raw":
                self.last_raw_frame_bytes = image_bytes
                self.raw_label.set_frame_pixmap(pixmap)
            else:
                self.mask_label.setPixmap(pixmap)
        except Exception as exc:
            self.set_message(f"Frame render error: {exc}")


def main():
    parser = argparse.ArgumentParser(description="CM4 camera debug viewer")
    parser.add_argument("--machine-no", type=int, default=DEFAULT_MACHINE_NO)
    args, qt_args = parser.parse_known_args()

    app = QApplication([sys.argv[0], *qt_args])
    window = CameraWindow(args.machine_no)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
