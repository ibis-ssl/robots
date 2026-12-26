#!/usr/bin/env python3
# このファイルはCM4上で動作するカメラサーバー v3 を担当し、画像処理、HTTP API、座標配信を行う。
import argparse
from concurrent.futures import ThreadPoolExecutor
if __package__:
    from . import camera_accel
else:
    import camera_accel
import subprocess
# このファイルは CM4 上のカメラサーバー v3 を担当する。
# 画像取得、HSV ボール検出、HTTP API、multicast 座標配信、ローカルカメラ UDP 送信を行う。
import json
import os
import sys
import threading
import queue
import time
import socket
import struct
import cv2
import numpy as np
import tkinter as tk
from tkinter import font
from flask import Flask, Response, jsonify, request, send_file
import io

# --- 定数・設定 ---
API_PORT   = 8001
LOCAL_CAMERA_UDP_HOST = "127.0.0.1"
LOCAL_CAMERA_UDP_PORT = 8890

# HSV パラメータ初期値
hsv_min = np.array([0, 100, 100])
hsv_max = np.array([15, 255, 255])
hsv_lock = threading.Lock()
hsv_config_lock = threading.Lock()
hsv_config_path = None

# フレーム＆マスク共有
frame_queue = queue.Queue(maxsize=1)
results = queue.Queue(maxsize=2)
MODES = {False: (640, 480, 120), True: (1280, 720, 60)}
detected = {'x': 0, 'y': 0, 'area': 0, 'radius': 0}
last_frame = None
last_mask  = None
frame_lock = threading.Lock()
frame_ready = threading.Condition(frame_lock)
debug_pair = None
requested_wide = threading.Event()
switch_lock = threading.Lock()
OPEN_KERNEL = np.ones((5, 5), np.uint8)

# FPS 計測用
fps = 0.0


def default_hsv_config_path():
    env_path = os.environ.get("ORION_CM4_HSV_CONFIG")
    if env_path:
        return env_path
    return os.path.join(os.getcwd(), "runtime", "cam_server_v3_hsv.json")


def default_hsv_template_path():
    if getattr(sys, "frozen", False):
        return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "default_hsv_config.json")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "default_hsv_config.json")


def load_hsv_json(path):
    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)
    apply_hsv_values(data["hsv_min"], data["hsv_max"])


def validate_hsv_values(values, upper_limits):
    if not isinstance(values, list) or len(values) != 3:
        raise ValueError("HSV must be a list of 3 values")
    result = []
    for value, upper_limit in zip(values, upper_limits):
        value = int(value)
        if not 0 <= value <= upper_limit:
            raise ValueError("HSV value is out of range")
        result.append(value)
    return result


def apply_hsv_values(new_hsv_min, new_hsv_max):
    new_hsv_min = validate_hsv_values(new_hsv_min, [180, 255, 255])
    new_hsv_max = validate_hsv_values(new_hsv_max, [180, 255, 255])
    with hsv_lock:
        hsv_min[:] = new_hsv_min
        hsv_max[:] = new_hsv_max


def load_hsv_config(config_path):
    global hsv_config_path
    hsv_config_path = config_path
    if not os.path.exists(config_path):
        template_path = default_hsv_template_path()
        try:
            if os.path.exists(template_path):
                load_hsv_json(template_path)
                print(f"loaded default HSV config: {template_path}")
            save_hsv_config()
            print(f"created HSV config: {config_path}")
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            print(f"failed to create HSV config {config_path}: {exc}")
        return

    try:
        load_hsv_json(config_path)
        print(f"loaded HSV config: {config_path}")
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"failed to load HSV config {config_path}: {exc}")


def save_hsv_config():
    if hsv_config_path is None:
        return

    with hsv_lock:
        data = {
            "hsv_min": hsv_min.tolist(),
            "hsv_max": hsv_max.tolist(),
        }

    config_dir = os.path.dirname(hsv_config_path)
    if config_dir:
        os.makedirs(config_dir, exist_ok=True)

    with hsv_config_lock:
        tmp_path = f"{hsv_config_path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.replace(tmp_path, hsv_config_path)


def detect_ball(frame):
    with hsv_lock:
        low, high = hsv_min.copy(), hsv_max.copy()
    mask = camera_accel.color_mask(frame, low, high)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, OPEN_KERNEL)

    x, y, area, radius = select_ball(mask)
    return x, y, area, radius, mask


def select_ball(mask):
    """高速・広角とも最大の輪郭から1球だけを選ぶ。"""
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if cnts:
        c = max(cnts, key=cv2.contourArea)
        (x_f, y_f), radius_f = cv2.minEnclosingCircle(c)
        area_f = cv2.contourArea(c)
        x, y, area, radius = x_f, y_f, int(area_f), radius_f
    else:
        x = y = area = radius = 0

    return x, y, area, radius


def clamp_uint16(value):
    return max(0, min(65535, int(value)))


def clamp_uint8(value):
    return max(0, min(255, int(value)))


def pack_local_camera_packet(dx, dy, radius, camera_fps, wide=False):
    """共通座標の1/128単位。最終バイトのbit7で左上原点の旧形式と区別する。"""
    return struct.pack(
        ">hhHBB", round(dx * 128), round(dy * 128),
        clamp_uint16(round(radius * 128)), clamp_uint8(round(camera_fps)),
        0x80 | int(wide),
    )


def get_interface_ip(interface_name):
    import fcntl

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        return socket.inet_ntoa(
            fcntl.ioctl(
                sock.fileno(),
                0x8915,  # SIOCGIFADDR
                struct.pack('256s', interface_name[:15].encode('utf-8'))
            )[20:24]
        )


def configure_multicast_interface(sock, interface_name, interface_ip):
    if interface_ip is None and interface_name:
        interface_ip = get_interface_ip(interface_name)
    if interface_ip is None:
        return None

    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(interface_ip))
    return interface_ip

# --- キャプチャスレッド ---
def configure_uvc(device, native=None):
    """個体別に指定した場合だけ、ストリーム開始後にUVC設定を適用する。"""
    if not os.getenv("ORION_CAMERA_EXPOSURE"):
        return
    exposure = int(os.environ["ORION_CAMERA_EXPOSURE"])
    gain = int(os.environ["ORION_CAMERA_GAIN"])
    frequency = int(os.environ["ORION_CAMERA_POWER_LINE"])
    if not (1 <= exposure <= 5000 and 0 <= gain <= 100 and frequency in (0, 1, 2)):
        raise ValueError("UVC設定が範囲外です")
    if native is not None:
        native.configure(frequency, exposure, gain)
        return
    cmd = ["/usr/bin/v4l2-ctl", "-d", f"/dev/video{device}", "-c"]
    for controls in (f"power_line_frequency={frequency},auto_exposure=1",
                     f"exposure_time_absolute={exposure}", f"gain={gain}"):
        subprocess.run(cmd + [controls], check=True, timeout=3)


def open_camera(device, wide):
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    w, h, rate = MODES[wide]
    mjpg = cv2.VideoWriter_fourcc(*'MJPG')
    cap.set(cv2.CAP_PROP_FOURCC, mjpg)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
    cap.set(cv2.CAP_PROP_FPS, rate)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 3)
    if (not cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
                 or cap.get(cv2.CAP_PROP_FOURCC) != mjpg
                 or cap.get(cv2.CAP_PROP_FRAME_WIDTH) != w
                 or cap.get(cv2.CAP_PROP_FRAME_HEIGHT) != h):
        cap.release()
        raise RuntimeError("MJPEGの圧縮データを取得できません")
    return cap


def switch_resolution(cap, wide):
    """7番機は各解像度のMJPEGに1種類のフレーム周期しかない。"""
    w, h, rate = MODES[wide]
    if not (cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
            and cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
            and cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
            and cap.get(cv2.CAP_PROP_FRAME_WIDTH) == w
            and cap.get(cv2.CAP_PROP_FRAME_HEIGHT) == h
            and cap.get(cv2.CAP_PROP_FOURCC) == cv2.VideoWriter_fourcc(*"MJPG")
            and abs(cap.get(cv2.CAP_PROP_FPS) - rate) < 1):
        raise RuntimeError("解像度変更に失敗したためカメラを開き直します")


def capture_native(device):
    camera = camera_accel.Capture(device)
    try:
        first = True
        while True:
            wide = requested_wide.is_set()
            camera.start(MODES[wide])
            if os.getenv("ORION_CAMERA_EXPOSURE"):
                if first:
                    until = time.monotonic() + 1.2
                    while time.monotonic() < until:
                        camera.read(discard=True)
                configure_uvc(device, camera)
                # 設定前にキューに入った3バッファと露出遷移の1枚を除く。
                for _ in range(4):
                    camera.read(discard=True)
            first = False
            while requested_wide.is_set() == wide:
                queue_frame(wide, camera.read())
    finally:
        camera.close()


def capture_loop(device=0):
    if camera_accel.CAPTURE is not None:
        try:
            capture_native(device)
        except (RuntimeError, KeyError, ValueError) as exc:
            print(f"V4L2直接取得からOpenCVに切り替えます: {exc}", file=sys.stderr, flush=True)
    while True:
        wide = requested_wide.is_set()
        cap = None
        try:
            cap = open_camera(device, wide)
            capture_mode(cap, device, wide)
            while True:
                wide = requested_wide.is_set()
                switch_resolution(cap, wide)
                capture_mode(cap, device, wide, switching=True)
        except (cv2.error, RuntimeError) as exc:
            print(f"カメラ再接続: {exc}", file=sys.stderr, flush=True)
            time.sleep(0.5)
        finally:
            if cap is not None:
                cap.release()


def capture_mode(cap, device, wide, switching=False):
    if os.getenv("ORION_CAMERA_EXPOSURE"):
        if switching:
            # STREAMON 後に露出を設定する。再オープン時だけ初期化を待つ。
            if not cap.grab():
                raise RuntimeError("切り替え後の撮影開始に失敗しました")
        else:
            until = time.monotonic() + 1.2
            while time.monotonic() < until:
                if not cap.grab():
                    time.sleep(0.01)
        try:
            configure_uvc(device)
        except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
            print(f"UVC設定エラー: {exc}", file=sys.stderr, flush=True)
        if switching:
            # 設定前のバッファと、露出が安定するまでのフレームを除く。
            for _ in range(4):
                if not cap.grab():
                    raise RuntimeError("露出設定後の撮影に失敗しました")
    while requested_wide.is_set() == wide:
        if not cap.grab():
            time.sleep(0.005); continue
        ret, frame = cap.retrieve()
        if not ret:
            time.sleep(0.005); continue

        queue_frame(wide, frame)


def queue_frame(wide, frame):
    frame = (time.monotonic_ns(), wide, frame)
    try:
        frame_queue.put_nowait(frame)
    except queue.Full:
        try:
            frame_queue.get_nowait()
        except queue.Empty:
            pass
        frame_queue.put_nowait(frame)


def process_frames():
    decoder = camera_accel.Decoder()
    try:
        while True:
            stamp, wide, packet = frame_queue.get()
            try:
                w, h, _ = MODES[wide]
                frame = decoder.decode(packet, w, h)
                if frame is not None:
                    results.put((stamp, wide, frame, detect_ball(frame)))
            except cv2.error as exc:
                print(f"カメラ処理エラー: {exc}", file=sys.stderr, flush=True)
    finally:
        decoder.close()


def centered_coords(x, y, wide):
    """高速画像を320×240に縮小したときの画素単位で、中心からの変位を返す。"""
    w, h, _ = MODES[wide]
    scale = w // 320
    return (x - w // 2) / scale, (y - h // 2) / scale


def control_coords(x, y, radius, wide=False):
    """中心からの変位と半径を共通座標に換算し、送信時まで丸めない。"""
    if not radius:
        return 0, 0, 0
    dx, dy = centered_coords(x, y, wide)
    scale = MODES[wide][0] // 320
    return dx, dy, radius / scale


# --- 検出＆UDP送信スレッド ---
def detect_loop(mcast_grp, mcast_port, mcast_interface_name=None, mcast_interface_ip=None, local_cam_addr=None):
    global fps, last_mask, last_frame, debug_pair
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, struct.pack('b',1))
    local_cam_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if local_cam_addr is not None else None
    try:
        active_mcast_ip = configure_multicast_interface(sock, mcast_interface_name, mcast_interface_ip)
        if active_mcast_ip:
            print(f"multicast interface: {active_mcast_ip}")
    except OSError as exc:
        print(f"failed to configure multicast interface: {exc}")

    last_report = time.monotonic()
    count = 0
    last_mode = None
    latest = -1
    while True:
        stamp, wide, frame, detection = results.get()
        # 並列処理で後から完了した古い画像は、HTTPにも制御側にも渡さない。
        if stamp <= latest or wide != requested_wide.is_set():
            continue
        latest = stamp
        x, y, area, radius, mask = detection

        # 以降は画像を変更せず、HTTP側の圧縮中も検出を進める。
        with frame_ready:
            last_frame, last_mask = frame, mask
            debug_pair = (frame, mask, x, y, area)
            frame_ready.notify_all()
        detected['x'], detected['y'], detected['area'], detected['radius'] = x, y, area, radius

        # 切り替え前のfpsを新モードの観測に付けない。
        if last_mode != wide:
            last_mode = wide
            fps = count = 0
            last_report = time.monotonic()
        # FPS 更新
        count += 1
        now = time.monotonic()
        if now - last_report >= 1.0:
            fps = count / (now - last_report)
            count = 0
            last_report = now

        dx, dy, r = control_coords(x, y, radius, wide)
        if mcast_grp is not None:
            msg = f"{x:.3f},{y:.3f},{area},{fps:.1f},{int(wide)},{dx:.3f},{dy:.3f}"
            sock.sendto(msg.encode(), (mcast_grp, mcast_port))
        if local_cam_sock is not None:
            try:
                local_cam_sock.sendto(pack_local_camera_packet(dx, dy, r, fps, wide), local_cam_addr)
            except OSError as exc:
                print(f"failed to send local camera packet: {exc}")
                local_cam_sock.close()
                local_cam_sock = None

# --- HTTP API サーバー (Flask) ---
app = Flask(__name__)
mask_encoder = ThreadPoolExecutor(max_workers=1, thread_name_prefix="png")

def stream_pairs(precise=False):
    previous = None
    while True:
        # 次の検出を待つ。低速なクライアントには未送信の古い画像をためない。
        with frame_ready:
            if not frame_ready.wait_for(
                lambda: debug_pair is not None and debug_pair is not previous, timeout=5
            ):
                return
            previous = debug_pair
        raw, mask, x, y, area = previous
        # 圧縮と送信は検出スレッドのロック外で実行する。
        # 同じ組の圧縮を並列化し、PNGの完了を待ってから次の組を取得する。
        pending = mask_encoder.submit(
            cv2.imencode, ".png", mask,
            [cv2.IMWRITE_PNG_COMPRESSION, 1, cv2.IMWRITE_PNG_BILEVEL, 1],
        )
        jpg = cv2.imencode(".jpg", raw, [cv2.IMWRITE_JPEG_QUALITY, 72])[1].tobytes()
        png = pending.result()[1].tobytes()
        px, py = (round(x * 32), round(y * 32)) if precise else (int(x), int(y))
        yield struct.pack("!IIHHI", len(jpg), len(png), px, py, area) + jpg + png


@app.get("/stream/pairs", defaults={"precise": False})
@app.get("/stream/pairs/v2", defaults={"precise": True})
def get_pairs(precise):
    return Response(stream_pairs(precise), mimetype="application/octet-stream",
                    headers={"Cache-Control": "no-store"})


@app.route("/frame/raw")
def get_raw_frame():
    with frame_lock:
        img = last_frame.copy() if last_frame is not None else None
    if img is None:
        return ("No frame", 503)
    _, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY,80])
    return send_file(io.BytesIO(buf.tobytes()), mimetype='image/jpeg')

@app.route("/frame/mask")
def get_mask_frame():
    with frame_lock:
        m = last_mask.copy() if last_mask is not None else None
    if m is None:
        return ("No mask", 503)
    _, buf = cv2.imencode('.jpg', m)
    return send_file(io.BytesIO(buf.tobytes()), mimetype='image/jpeg')

@app.route("/params", methods=["GET"])
def get_params():
    with frame_ready:
        mode = None if debug_pair is None else ("wide" if debug_pair[0].shape[1] == 1280 else "fast")
    with hsv_lock:
        return jsonify({
            "hsv_min": hsv_min.tolist(),
            "hsv_max": hsv_max.tolist(),
            "mode_switch": True,
            "mode": mode,
        })

@app.post("/mode")
def switch_mode():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.get("mode") not in ("fast", "wide"):
        return jsonify(error="expected fast or wide"), 400
    if not switch_lock.acquire(blocking=False):
        return jsonify(error="busy"), 409
    try:
        wide = data["mode"] == "wide"
        shape = MODES[wide][1::-1]
        previous = requested_wide.is_set()
        with frame_ready:
            (requested_wide.set if wide else requested_wide.clear)()
            if not frame_ready.wait_for(
                lambda: debug_pair is not None and debug_pair[0].shape[:2] == shape,
                timeout=6,
            ):
                (requested_wide.set if previous else requested_wide.clear)()
                return jsonify(error="camera timeout"), 504
        return jsonify(mode=data["mode"])
    finally:
        switch_lock.release()


@app.route("/params", methods=["POST"])
def set_params():
    data = request.get_json(silent=True) or {}
    mn = data.get("hsv_min", [])
    mx = data.get("hsv_max", [])
    try:
        apply_hsv_values(mn, mx)
        save_hsv_config()
        return ("OK", 200)
    except (TypeError, ValueError) as exc:
        return (f"Bad Request: {exc}", 400)
    except OSError as exc:
        return (f"Failed to save HSV config: {exc}", 500)

def start_api():
    app.run(host="0.0.0.0", port=API_PORT, threaded=True)

# --- ヘッドレスレポート ---
def headless_report():
    while True:
        time.sleep(1)
        x,y,area,radius = detected['x'], detected['y'], detected['area'], detected['radius']
        print(f"x={x}, y={y}, area={area}, radius={radius}, fps={fps:.1f}", flush=True)

# --- GUI モード ---
class PiGUI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Ball Detector (Pi GUI)")

        mono = font.nametofont("TkFixedFont")
        mono.configure(size=12)

        self.frame_label = tk.Label(self.root)
        self.frame_label.pack()
        self.mask_label  = tk.Label(self.root)
        self.mask_label.pack()

        self.stats = tk.StringVar(value="x=000,y=000,a=000,f=0.0")
        tk.Label(self.root, textvariable=self.stats, font=mono).pack()

        # HSV スライダー
        self.sliders = {}
        with hsv_lock:
            initial_hsv_min = hsv_min.copy()
            initial_hsv_max = hsv_max.copy()
        for name, r, arr, idx in [
            ("H min",(0,180), initial_hsv_min,0),
            ("H max",(0,180), initial_hsv_max,0),
            ("S min",(0,255), initial_hsv_min,1),
            ("S max",(0,255), initial_hsv_max,1),
            ("V min",(0,255), initial_hsv_min,2),
            ("V max",(0,255), initial_hsv_max,2),
        ]:
            var = tk.IntVar(value=int(arr[idx]))
            self.sliders[name] = var
            tk.Scale(self.root, label=name, from_=r[0], to=r[1],
                     orient='horizontal', variable=var,
                     command=self.on_hsv_change).pack(fill='x')

        self.update_gui()

    def on_hsv_change(self, _=None):
        try:
            apply_hsv_values(
                [
                    self.sliders["H min"].get(),
                    self.sliders["S min"].get(),
                    self.sliders["V min"].get(),
                ],
                [
                    self.sliders["H max"].get(),
                    self.sliders["S max"].get(),
                    self.sliders["V max"].get(),
                ],
            )
            save_hsv_config()
        except (OSError, TypeError, ValueError) as exc:
            print(f"failed to save HSV config: {exc}")

    def update_gui(self):
        with frame_lock:
            frame = last_frame.copy() if last_frame is not None else None
        with frame_lock:
            m = last_mask.copy() if last_mask is not None else None

        if frame is not None and m is not None:
            # 十字線
            x, y = round(detected['x']), round(detected['y'])
            cv2.line(frame,(x,0),(x,frame.shape[0]),(0,0,255),1)
            cv2.line(frame,(0,y),(frame.shape[1],y),(0,0,255),1)

            for img,label in ((frame,self.frame_label),(m,self.mask_label)):
                ppm = cv2.imencode('.ppm', img)[1].tobytes()
                img_tk = tk.PhotoImage(master=self.root, data=ppm, format='PPM')
                label.configure(image=img_tk)
                label.image = img_tk

            self.stats.set(
                f"x={detected['x']:.3f},y={detected['y']:.3f},"
                f"a={detected['area']:03d},r={detected['radius']:.3f},fps={fps:.1f}"
            )
        self.root.after(30, self.update_gui)

    def run(self):
        self.root.mainloop()

# --- エントリポイント ---
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('-n', type=int, default=5,
                        help='lower 8 bits of multicast IP and lower 3 digits of port')
    parser.add_argument('--gui', action='store_true', help='Enable local GUI')
    parser.add_argument('--hsv-config', default=default_hsv_config_path(),
                        help='path to persistent HSV config JSON')
    parser.add_argument('--mcast-if', default='wlan0',
                        help='interface name used for multicast send')
    parser.add_argument('--mcast-if-ip', default=None,
                        help='interface IPv4 address used for multicast send')
    parser.add_argument('--local-cam-host', default=LOCAL_CAMERA_UDP_HOST,
                        help='local UDP host used by forward_ai_cmd_v2.cpp')
    parser.add_argument('--local-cam-port', type=int, default=LOCAL_CAMERA_UDP_PORT,
                        help='local UDP port used by forward_ai_cmd_v2.cpp')
    parser.add_argument('--disable-local-cam-udp', action='store_true',
                        help='disable 8-byte local camera UDP packet output')
    parser.add_argument("--camera-debug", "--fhd-debug", dest="camera_debug", action="store_true",
                        help="1280×720で開始し、HTTPだけに配信")
    args = parser.parse_args()
    load_hsv_config(args.hsv_config)

    n = args.n % 256
    mcast_grp = f"224.5.10.{n}"
    mcast_port = 5000 + (n % 1000)
    local_cam_addr = None if args.disable_local_cam_udp else (args.local_cam_host, args.local_cam_port)

    # スレッド開始
    if args.camera_debug:
        # デバッグ中は両解像度とも制御系へ送信しない。
        mcast_grp = local_cam_addr = None
        requested_wide.set()
    cv2.setNumThreads(1)
    print(f"Camera: V4L2={bool(camera_accel.CAPTURE)} TurboJPEG={bool(camera_accel.TURBO)} NEON={bool(camera_accel.NEON)} workers=2", flush=True)
    for _ in range(2):
        threading.Thread(target=process_frames, daemon=True).start()
    threading.Thread(target=capture_loop, daemon=True).start()
    threading.Thread(
        target=detect_loop,
        args=(mcast_grp, mcast_port, args.mcast_if, args.mcast_if_ip, local_cam_addr),
        daemon=True,
    ).start()
    threading.Thread(target=start_api, daemon=True).start()

    if args.gui:
        PiGUI().run()
    else:
        headless_report()
