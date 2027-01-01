import collections
import contextlib
import csv
import datetime
import io
import json
import math
import socket
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import stream
from PIL import Image, ImageTk
from stream import adb, launch, packets, server

RUNTIME = Path(__file__).resolve().parents[2] / "runtime"
TRACKS = RUNTIME / "tracks"
BG = "#101922"
WHITE = "#eef5fa"
DIM = "#9eb5c5"
TEAL = "#6ce3c4"
YELLOW = "#ffd661"
root = tk.Tk()
root.title("MobileVision   /   Android   •   Global coordinates")
root.geometry("1180x730")
root.minsize(1080, 630)
root.configure(bg=BG)
wireless = "--wifi" in sys.argv
fast_vp = "--fast-vp" in sys.argv
latest = "--latest" in sys.argv
stream.delivery_mode = stream.CONTROL if latest else stream.MEASURE
initial_mode = 240 if fast_vp or "--crop" in sys.argv else 120
if wireless:
    from wifi import Wireless, folder

    root.title("MobileVision   /   Wi-Fi   •   Global coordinates")
    try:
        s = Wireless()
    except (OSError, ValueError):
        messagebox.showerror(
            "MobileVision",
            "USB pairing needed. Run uv run src/pc/pair_wifi.py with the phone app open.",
        )
        sys.exit()
stream.capture_mode = initial_mode
try:
    if not wireless:
        s = server()
except OSError:
    messagebox.showinfo("MobileVision", "Already running or port 19540 is in use.")
    sys.exit()
mode = tk.IntVar(value=initial_mode)
bar = tk.Frame(root, bg=BG)
bar.pack(fill="x", padx=24, pady=(18, 8))


def label(parent, txt, size=10, color=WHITE):
    return tk.Label(parent, text=txt, bg=BG, fg=color, font=("Segoe UI", size, "bold"))


label(bar, "MobileVision", 17).pack(side="left")
live = label(bar, "Wi-Fi" if wireless else "USB", 11, TEAL)
live.pack(side="left", padx=12)
if wireless:

    def change_peer():
        import ipaddress
        from tkinter.simpledialog import askstring

        value = askstring("MobileVision", "Phone Wi-Fi IPv4", initialvalue=s.peer)
        if not value:
            return
        try:
            ip = ipaddress.IPv4Address(value.strip())
        except ValueError:
            return
        if not ip.is_private or ip.is_loopback:
            return
        s.peer = str(ip)
        (folder / "address.txt").write_text(s.peer)
        if stream.active:
            try:
                stream.active.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    tk.Button(
        bar, text="IP", command=change_peer, bg="#253849", fg=WHITE, relief="flat"
    ).pack(side="left")
engine = tk.IntVar(value=int(fast_vp))
stream.set_engine(fast_vp)
engbar = tk.Frame(root, bg=BG)
engbar.pack(fill="x", padx=24, pady=(4, 6))
label(engbar, "ENGINE", 10, DIM).pack(side="left", padx=(0, 16))


def change_engine():
    global last, lost, photo_key
    stream.set_engine(engine.get())
    last = None
    lost = 0
    photo_key = None
    times.clear()
    clear()
    events.clear()


for index, title in enumerate(("MobileVision", "Vision Processor")):
    tk.Radiobutton(
        engbar,
        text=title,
        variable=engine,
        value=index,
        indicatoron=0,
        command=change_engine,
        font=("Segoe UI", 10, "bold"),
        fg=WHITE,
        bg="#253849",
        selectcolor="#137b70",
        activebackground="#295166",
        activeforeground=WHITE,
        relief="flat",
        padx=15,
        pady=5,
    ).pack(side="left", padx=(0, 4))
engine_status = label(engbar, "Connecting...", 10, DIM)
engine_status.pack(side="left", padx=14)
delivery_label = label(
    engbar,
    "CONTROL  /  Latest" if latest else "MEASURE  /  All frames",
    10,
    YELLOW if latest else TEAL,
)
delivery_label.pack(side="right")
controls = tk.Frame(root, bg=BG)
controls.pack(fill="x", padx=23, pady=5)
settings = RUNTIME / "selected.json"
try:
    initial = json.loads(settings.read_text())["ids"]
except (OSError, ValueError, KeyError, TypeError):
    initial = [0, 2, 3, 7]
flags = [tk.BooleanVar(value=i in initial) for i in range(16)]
video = tk.BooleanVar()
overlay = tk.BooleanVar(value=True)


def ids():
    return [i for i, f in enumerate(flags) if f.get()]


def update_ids():
    times.clear()
    events.clear()
    stream.configure(sum(1 << i for i in ids()), video.get())
    RUNTIME.mkdir(exist_ok=True)
    settings.write_text(json.dumps({"ids": ids()}))
    for i in range(16):
        if not flags[i].get():
            trail[i].clear()


def choose(values):
    for i, f in enumerate(flags):
        f.set(i in values)
    update_ids()


def check(parent, name, var, action):
    return tk.Checkbutton(
        parent,
        text=name,
        variable=var,
        command=action,
        bg=BG,
        fg=WHITE,
        activebackground=BG,
        activeforeground=TEAL,
        selectcolor="#176a60",
        font=("Segoe UI", 10, "bold"),
        padx=1,
        bd=0,
    )


label(controls, "ID  /  OUTPUT", 10, YELLOW).pack(side="left", padx=(0, 10))
for i, flag in enumerate(flags):
    check(controls, str(i), flag, update_ids).pack(side="left", expand=True)
for name, values in [("All", range(16)), ("None", []), ("0 + 7", [0, 7])]:
    tk.Button(
        controls,
        text=name,
        command=lambda v=values: choose(v),
        bg="#253849",
        fg=WHITE,
        relief="flat",
    ).pack(side="left", padx=2)
if not latest:
    check(
        bar, "Camera", video, lambda: stream.configure(stream.selected, video.get())
    ).pack(side="left", padx=4)
    check(bar, "Overlay", overlay, None).pack(side="left", padx=4)
stream.configure(sum(1 << i for i in ids()), False)
photo = None
photo_key = None
page = 0


def scroll(e):
    global page
    page = max(0, min(max(0, len(ids()) - 1), page + (-1 if e.delta > 0 else 1)))


root.bind("<MouseWheel>", scroll)
c = tk.Canvas(root, bg=BG, highlightthickness=0)
c.pack(expand=True, fill="both", padx=20)
foot = label(root, "", 10, DIM)
foot.pack(fill="x", pady=(0, 14))
# Only the display can skip old frames. CSV and UDP run on the receive path.
events = collections.deque(maxlen=120)
quality = label(engbar, "", 10, DIM)
quality.pack(side="left", padx=6)
closing = threading.Event()
starting = threading.Lock()
trail = {i: collections.deque() for i in range(16)}
last = None
times = collections.deque()
lost = 0
logfile = None
record_error = None
lock = threading.Lock()


@contextlib.contextmanager
def recording():
    global record_error, logfile
    with lock:
        try:
            yield
        except OSError as exc:
            record_error = str(exc)
            if logfile:
                with contextlib.suppress(OSError):
                    logfile.close()
                logfile = None


def receive():
    flushed = time.monotonic()
    for t, d in packets(s):
        with recording():
            if logfile:
                for r in d.robots_yellow:
                    writer.writerow(
                        [
                            time.time(),
                            t,
                            d.frame_number,
                            d.t_capture,
                            d.t_sent,
                            r.robot_id,
                            r.x,
                            r.y,
                            r.orientation,
                            ("VP" if stream.actual_engine == 1 else "MobileVision"),
                            r.confidence,
                        ]
                    )
                if time.monotonic() - flushed >= 1:
                    logfile.flush()
                    flushed = time.monotonic()
        events.append((t, d, stream.actual_engine))


def save():
    global logfile, writer, record_error
    with recording():
        record_error = None
        if logfile:
            logfile.close()
            logfile = None
            rec.configure(text="●   CSV", fg=WHITE)
        else:
            TRACKS.mkdir(parents=True, exist_ok=True)
            path = TRACKS / datetime.datetime.now().strftime(
                "track_%Y%m%d_%H%M%S_%f.csv"
            )
            logfile = open(path, "w", newline="")  # noqa: SIM115 - closed by STOP or window close
            writer = csv.writer(logfile)
            writer.writerow(
                [
                    "pc_unix",
                    "pc_monotonic",
                    "frame",
                    "phone_capture",
                    "phone_sent",
                    "id",
                    "x_mm",
                    "y_mm",
                    "theta_rad",
                    "engine",
                    "confidence",
                ]
            )
            rec.configure(text="■   STOP", fg="#ff917c")


def clear():
    for a in trail.values():
        a.clear()


def start_usb():
    if starting.acquire(blocking=False):
        try:
            if not closing.is_set():
                launch(stream.capture_mode)
        finally:
            starting.release()


def monitor_usb():
    # Only restore the tunnel on a transient disconnect. Never open the camera
    # automatically after the user has closed the phone activity.
    last_online = -math.inf
    while not closing.wait(1):
        if stream.active:
            last_online = time.monotonic()
        elif time.monotonic() - last_online < 30 and not starting.locked():
            stream.restore_usb()


def switch():
    global last, lost
    stream.image_frame = None
    events.clear()
    clear()
    last = None
    times.clear()
    lost = 0
    stream.capture_mode = mode.get()
    if wireless or stream.active:
        stream.configure(stream.selected, video.get())
    else:
        threading.Thread(target=start_usb, daemon=True).start()


def btn(text, cmd):
    b = tk.Button(
        bar,
        text=text,
        command=cmd,
        relief="flat",
        bg="#253849",
        fg=WHITE,
        font=("Segoe UI", 10, "bold"),
        padx=13,
        pady=5,
    )
    b.pack(side="right", padx=3)
    return b


rec = btn("●   CSV", save)
btn("Clear trail", clear)


def reconnect():
    conn = stream.active
    if conn:
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    else:
        switch()


btn("Reconnect", reconnect)
for m in [240, 120, 30]:
    tk.Radiobutton(
        bar,
        text=str(m),
        variable=mode,
        value=m,
        indicatoron=0,
        command=switch,
        font=("Segoe UI", 10, "bold"),
        fg=WHITE,
        bg="#253849",
        selectcolor="#137b70",
        relief="flat",
        padx=12,
        pady=5,
    ).pack(side="right", padx=2)


def txt(x, y, msg, size=10, col=WHITE, anchor="w"):
    c.create_text(
        x, y, text=msg, anchor=anchor, fill=col, font=("Consolas", size, "bold")
    )


def camera_view(w, h):
    global photo, photo_key
    frame = stream.image_frame
    if not frame or time.perf_counter() - frame[0] > 0.6:
        txt((w - 260) / 2, h / 2, "Waiting for camera...", 14, DIM, "center")
        return
    stamp, det, data = frame
    width = min(w - 280, int((h - 48) * 16 / 9))
    height = round(width * 9 / 16)
    if min(width, height) < 5:
        return
    key = stamp, width
    if key != photo_key:
        try:
            with Image.open(io.BytesIO(data), formats=("JPEG",)) as original:
                if original.size not in ((640, 360), (1280, 720)):
                    raise ValueError("Unexpected camera resolution")
                pic = original.resize((width, height), Image.Resampling.BILINEAR)
        except (OSError, ValueError, Image.DecompressionBombError):
            txt(20, 40, "Invalid preview frame", 12, YELLOW)
            return
        photo = ImageTk.PhotoImage(pic)
        photo_key = key
    x0 = (w - 260 - width) / 2
    y0 = (h - height) / 2
    c.create_image(x0, y0, anchor="nw", image=photo)
    txt(x0, y0 - 14, f"CAMERA   /   frame {det.frame_number}", 10, TEAL)
    if not overlay.get():
        return
    for r in det.robots_yellow:
        if not flags[r.robot_id].get():
            continue
        x = x0 + width * (r.pixel_x / 1280)
        y = y0 + height * (r.pixel_y / 720)
        rad = width * 0.05
        c.create_oval(x - rad, y - rad, x + rad, y + rad, outline=TEAL, width=2)
        c.create_line(
            x,
            y,
            x + 1.45 * rad * math.cos(r.orientation),
            y - 1.45 * rad * math.sin(r.orientation),
            fill=WHITE,
            width=3,
            arrow="last",
        )
        c.create_rectangle(
            x - 16, y - rad - 18, x + 16, y - rad + 2, fill=BG, outline=""
        )
        txt(x, y - rad - 8, str(r.robot_id), 11, YELLOW, "center")


def draw():
    global last, lost, page
    now = time.perf_counter()
    wanted = set(ids())
    for _ in range(len(events)):
        t, d, source = events.popleft()
        if source != engine.get():
            continue
        if last:
            lost += max(0, d.frame_number - last[1].frame_number - 1)
        last = t, d
        times.append((t, wanted <= {r.robot_id for r in d.robots_yellow}))
        for r in d.robots_yellow:
            if r.robot_id in trail and flags[r.robot_id].get():
                trail[r.robot_id].append((t, r.x, r.y))
    while times and times[0][0] < now - 1:
        times.popleft()
    ok = last and now - last[0] < 0.25 and stream.actual_engine == engine.get()
    if stream.actual_engine == 2:
        engine_status.configure(
            text="VP unavailable  /  select MobileVision", fg="#ff917c"
        )
    elif ok:
        engine_status.configure(
            text=("OpenCL  /  VP active" if engine.get() else "MobileVision active"),
            fg=TEAL,
        )
    else:
        engine_status.configure(
            text=(
                "Switching..."
                if stream.active
                else s.error
                if wireless and s.error
                else "Waiting for phone"
            ),
            fg=DIM,
        )
    robots = {r.robot_id: r for r in last[1].robots_yellow} if ok else {}
    span = times[-1][0] - times[0][0] if times else 0
    hz = (len(times) - 1) / span if span > 0 else 0
    if ok and wanted and times:
        ratio = sum(complete for _, complete in times) / len(times)
        quality.configure(
            text=f"All selected IDs   {ratio:.1%}  /  1 s",
            fg=TEAL if ratio >= 0.99 else YELLOW,
        )
    else:
        quality.configure(text="")
    live.configure(
        text=(f"LIVE   {hz:.1f} Hz" if ok else "NO DATA"), fg=TEAL if ok else "#fa9e77"
    )
    w, h = c.winfo_width(), c.winfo_height()
    c.delete("all")
    scale = max(0.01, min((w - 320) / 2000, (h - 115) / 1100))
    ox = (w - 262) / 2
    oy = h / 2

    def xy(x, y):
        return (ox + x * scale, oy - y * scale)

    def line(x, y, u, v, col, **kw):
        c.create_line(*xy(x, y), *xy(u, v), fill=col, **kw)

    x1, y1 = xy(-1000, 550)
    x2, y2 = xy(1000, -550)
    c.create_rectangle(x1, y1, x2, y2, fill="#103b37", outline="#629d8b", width=2)
    for x in range(-900, 1000, 100):
        line(x, -550, x, 550, "#205049")
    for y in range(-500, 501, 100):
        line(-1000, y, 1000, y, "#205049")
    for x in range(-1000, 1001, 500):
        txt(xy(x, 0)[0], y2 + 18, str(x), 10, DIM, "center")
    for y in range(-500, 501, 250):
        txt(x1 - 6, xy(0, y)[1], str(y), 9, DIM, "e")
    line(-1000, 0, 1000, 0, "#89b9a7", arrow="last")
    line(0, -550, 0, 550, "#89b9a7", arrow="last")
    txt(x2 - 23, oy - 15, "+X")
    txt(ox + 8, y1 + 15, "+Y")
    txt(x1, y1 - 21, "GLOBAL  /  mm     100 mm grid", 11, DIM)
    if video.get():
        c.delete("all")
        camera_view(w, h)
    a = w - 246
    enabled = ids()
    visible = max(1, (h - 65) // 77)
    page = min(page, max(0, len(enabled) - visible))
    txt(
        a,
        22,
        f"YELLOW    {sum(i in robots for i in enabled)} / {len(enabled)} detected",
        11,
        YELLOW,
    )
    for j, i in enumerate(enabled):
        r = robots.get(i)
        tr = trail[i]
        while tr and tr[0][0] < now - 4:
            tr.popleft()
        if not video.get():
            if len(tr) > 1:
                c.create_line(
                    *[n for _, x, y in tr for n in xy(x, y)],
                    fill=TEAL if i % 2 == 0 else "#99bdff",
                    width=2,
                )
            if r:
                theta = r.orientation
                u, v = xy(r.x, r.y)
                radius = 85 * scale
                c.create_oval(
                    u - radius,
                    v - radius,
                    u + radius,
                    v + radius,
                    fill="#19212a",
                    outline=YELLOW,
                    width=3,
                )
                line(
                    r.x + 45 * math.cos(theta),
                    r.y + 45 * math.sin(theta),
                    r.x + 148 * math.cos(theta),
                    r.y + 148 * math.sin(theta),
                    YELLOW,
                    width=3,
                    arrow="last",
                )
                txt(u, v, str(i), 14, YELLOW, "center")
        if not page <= j < page + visible:
            continue
        top = 42 + (j - page) * 77
        c.create_rectangle(a, top, w - 4, top + 70, fill="#192b39", outline="")
        txt(a + 10, top + 18, f"ID {i:02d}", 12, YELLOW)
        if not r:
            txt(w - 14, top + 19, "No detection", 10, DIM, "e")
            continue
        txt(
            w - 14, top + 18, f"Yaw {math.degrees(r.orientation):+6.1f}°", 11, TEAL, "e"
        )
        txt(a + 10, top + 49, f"X {r.x:+.1f}  Y {r.y:+.1f} mm", 10, WHITE)
    if len(enabled) > visible:
        txt(a, h - 12, "Scroll for more IDs", 10, DIM)
    if not enabled:
        txt(a, 75, "Output disabled", 11, DIM)
    if not ok and not video.get():
        txt(
            ox,
            oy + 34,
            (
                "Open MobileVision WiFi on phone"
                if wireless
                else "Check USB and unlock phone"
            ),
            13,
            WHITE,
            "center",
        )
    session = stream.delivery_status
    if session and not closing.is_set():
        if session.error:
            delivery_label.configure(text=session.error[:40], fg="#ff917c")
        elif session.udp_errors:
            delivery_label.configure(
                text=f"UDP errors {session.udp_errors}", fg="#ff917c"
            )
        elif latest:
            delivery_label.configure(
                text=f"CONTROL  /  Latest   ·   expired {session.rejected}"
            )
        else:
            delivery_label.configure(
                text=f"MEASURE  /  Saved {session.received}   ·   missing {session.missing}",
                fg="#ff917c" if session.missing else TEAL,
            )
    if record_error:
        rec.configure(text="CSV error", fg="#ff917c")
    foot.configure(
        text=("CSV: " + record_error)
        if record_error
        else "Invalid runtime/calibration.json — output paused"
        if stream.calibration_error
        else ("Wi-Fi  " + s.peer if wireless else "USB / ADB")
        + f"     |     frame {last[1].frame_number if last else '-'}     |     skipped {lost}"
        "     |     4 s trail     |     UDP 127.0.0.1:10006     |     "
        + ("Calibrated" if stream.calibrated else "Default scale")
    )
    root.after(16, draw)


def close():
    if closing.is_set():
        return
    closing.set()
    if stream.drain():
        delivery_label.configure(text="Finishing measurement…", fg=YELLOW)
        root.after(30, finish)
    else:
        stream.capture_mode = 255
        if stream.active:
            stream.configure(0, False)
        finish()


def finish():
    if stream.draining and worker.is_alive():
        root.after(30, finish)
        return
    if logfile:
        save()
    status = stream.delivery_status
    if (
        stream.draining
        and status
        and (status.error or not status.complete or status.missing)
    ):
        messagebox.showwarning(
            "MobileVision", "Incomplete data. Check runtime/frames/*.partial"
        )
    root.destroy()
    if not wireless and stream.usb_device:
        adb("reverse", "--remove", "localabstract:p20ssl")


root.protocol("WM_DELETE_WINDOW", close)
if not wireless:
    threading.Thread(target=monitor_usb, daemon=True).start()
worker = threading.Thread(target=receive, daemon=True)
worker.start()
switch()
draw()
root.mainloop()
