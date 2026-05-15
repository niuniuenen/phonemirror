"""
手机投屏客户端 (PC端)
================================
依赖: pip install Pillow
用法: python phone_mirror_client.py
网络: 手机开热点后，电脑连接手机热点，手机网关通常为 192.168.43.1
"""

import socket
import struct
import threading
import queue
import json
import io
import time
import tkinter as tk
from PIL import Image, ImageTk

# ── 默认配置 ──────────────────────────────────────────────────
DEFAULT_HOST = "10.59.0.152"
# DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8888
WIN_W, WIN_H = 270, 600          # 初始窗口尺寸
MIN_W, MIN_H = 180, 400          # 最小尺寸
SCROLL_RATIO = 0.35              # 滚动滑动距离占屏高的比例
DRAG_THRESHOLD = 6               # 超过此像素判定为拖拽
# ─────────────────────────────────────────────────────────────


class PhoneMirrorClient:
    def __init__(self):
        # 手机实际分辨率（握手后更新）
        self.phone_w = 1080
        self.phone_h = 2400

        # 画面在 canvas 中的位置与尺寸
        self._disp_x = 0
        self._disp_y = 0
        self._disp_w = WIN_W
        self._disp_h = WIN_H - 55

        # 网络
        self.host = DEFAULT_HOST
        self.port = DEFAULT_PORT
        self.sock: socket.socket | None = None
        self.connected = False
        self.send_q: queue.Queue = queue.Queue()

        # 拖拽跟踪
        self._drag_sx = 0
        self._drag_sy = 0
        self._is_drag = False

        # FPS 统计
        self._frame_count = 0
        self._fps_ts = time.time()
        self._fps = 0

        # Tkinter 图像引用（防止 GC）
        self._img_tk = None

        # 窗口移动偏移
        self._mv_ox = 0
        self._mv_oy = 0

        self._build_gui()

    # ── GUI 构建 ─────────────────────────────────────────────

    def _build_gui(self):
        self.root = tk.Tk()
        self.root.title("手机投屏")
        self.root.overrideredirect(True)          # 无边框
        self.root.attributes("-topmost", True)    # 置顶
        self.root.geometry(f"{WIN_W}x{WIN_H}+100+100")
        self.root.configure(bg="#0d1117")
        self.root.minsize(MIN_W, MIN_H)

        self._build_titlebar()
        self._build_canvas()
        self._build_bottombar()
        self._bind_events()
        self._show_idle()

    def _build_titlebar(self):
        bar = tk.Frame(self.root, bg="#161b22", height=32)
        bar.pack(fill=tk.X)
        bar.pack_propagate(False)
        self._titlebar = bar

        tk.Label(bar, text="📱 手机投屏", bg="#161b22", fg="#c9d1d9",
                 font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT, padx=10)

        self._status_lbl = tk.Label(bar, text="● 未连接", bg="#161b22",
                                    fg="#f85149", font=("Segoe UI", 9))
        self._status_lbl.pack(side=tk.LEFT)

        btn_cfg = dict(bg="#161b22", relief=tk.FLAT, bd=0,
                       activebackground="#30363d", cursor="hand2",
                       font=("Segoe UI", 11), width=2)

        tk.Button(bar, text="✕", fg="#c9d1d9", activeforeground="#f85149",
                  command=self._on_close, **btn_cfg).pack(side=tk.RIGHT)
        tk.Button(bar, text="⚙", fg="#8b949e",
                  command=self._show_settings, **btn_cfg).pack(side=tk.RIGHT)

        bar.bind("<Button-1>", self._mv_start)
        bar.bind("<B1-Motion>", self._mv_do)

    def _build_canvas(self):
        self.canvas = tk.Canvas(self.root, bg="#0d1117", highlightthickness=0,
                                cursor="crosshair")
        self.canvas.pack(fill=tk.BOTH, expand=True)

    def _build_bottombar(self):
        bar = tk.Frame(self.root, bg="#161b22", height=23)
        bar.pack(fill=tk.X)
        bar.pack_propagate(False)

        self._fps_lbl = tk.Label(bar, text="FPS: --", bg="#161b22",
                                 fg="#484f58", font=("Segoe UI", 8))
        self._fps_lbl.pack(side=tk.LEFT, padx=8)

        self._lat_lbl = tk.Label(bar, text="延迟: --", bg="#161b22",
                                 fg="#484f58", font=("Segoe UI", 8))
        self._lat_lbl.pack(side=tk.LEFT)

        # 右下角调整大小
        grip = tk.Label(bar, text="◢", bg="#161b22", fg="#30363d",
                        font=("Segoe UI", 10), cursor="size_nw_se")
        grip.pack(side=tk.RIGHT, padx=2)
        grip.bind("<B1-Motion>", self._on_resize)

    def _bind_events(self):
        c = self.canvas
        c.bind("<Button-1>",       self._md)
        c.bind("<B1-Motion>",      self._mm)
        c.bind("<ButtonRelease-1>", self._mu)
        c.bind("<MouseWheel>",     self._scroll)   # Windows
        c.bind("<Button-4>",       self._scroll)   # Linux up
        c.bind("<Button-5>",       self._scroll)   # Linux down

    def _show_idle(self):
        self.canvas.delete("all")
        # 圆角样式提示框
        cx, cy = WIN_W // 2, WIN_H // 2 - 55
        self.canvas.create_oval(cx - 36, cy - 36, cx + 36, cy + 36,
                                fill="#1f2937", outline="#2d4a6b", width=2,
                                tags="idle")
        self.canvas.create_text(cx, cy, text="📡", font=("Segoe UI", 22),
                                fill="#4a9eff", tags="idle")
        self.canvas.create_text(cx, cy + 52, text="点击连接手机",
                                font=("Segoe UI", 11), fill="#8b949e", tags="idle")
        self.canvas.create_text(cx, cy + 72,
                                text=f"{DEFAULT_HOST}:{DEFAULT_PORT}",
                                font=("Segoe UI", 9), fill="#484f58", tags="idle")
        self.canvas.tag_bind("idle", "<Button-1>",
                             lambda _: self._start_connect())

    # ── 窗口移动 ─────────────────────────────────────────────

    def _mv_start(self, e):
        self._mv_ox, self._mv_oy = e.x, e.y

    def _mv_do(self, e):
        x = self.root.winfo_x() + e.x - self._mv_ox
        y = self.root.winfo_y() + e.y - self._mv_oy
        self.root.geometry(f"+{x}+{y}")

    def _on_resize(self, e):
        rx, ry = self.root.winfo_x(), self.root.winfo_y()
        nw = max(MIN_W, e.x_root - rx)
        nh = max(MIN_H, e.y_root - ry)
        self.root.geometry(f"{nw}x{nh}+{rx}+{ry}")

    # ── 设置窗口 ─────────────────────────────────────────────

    def _show_settings(self):
        win = tk.Toplevel(self.root)
        win.title("设置")
        win.geometry("320x180")
        win.configure(bg="#0d1117")
        win.attributes("-topmost", True)

        lbl_cfg = dict(bg="#0d1117", fg="#c9d1d9", font=("Segoe UI", 10))
        ent_cfg = dict(bg="#161b22", fg="#e6edf3", insertbackground="#58a6ff",
                       relief=tk.FLAT, font=("Segoe UI", 10))

        tk.Label(win, text="手机 IP 地址", **lbl_cfg).grid(
            row=0, column=0, padx=16, pady=16, sticky="w")
        host_var = tk.StringVar(value=self.host)
        tk.Entry(win, textvariable=host_var, width=18, **ent_cfg).grid(
            row=0, column=1, padx=8)

        tk.Label(win, text="端口", **lbl_cfg).grid(
            row=1, column=0, padx=16, pady=8, sticky="w")
        port_var = tk.StringVar(value=str(self.port))
        tk.Entry(win, textvariable=port_var, width=18, **ent_cfg).grid(
            row=1, column=1, padx=8)

        def apply():
            self.host = host_var.get().strip()
            try:
                self.port = int(port_var.get())
            except ValueError:
                pass
            win.destroy()

        tk.Button(win, text="  确 定  ", bg="#1f6feb", fg="white",
                  relief=tk.FLAT, font=("Segoe UI", 10), command=apply,
                  cursor="hand2").grid(row=2, column=0, columnspan=2, pady=20)

    # ── 网络连接 ─────────────────────────────────────────────

    def _start_connect(self):
        self.canvas.delete("idle")
        threading.Thread(target=self._connect_loop, daemon=True).start()

    def _connect_loop(self):
        while True:
            self._set_status("连接中…", "#ffd700")
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(6)
                s.connect((self.host, self.port))
                s.settimeout(None)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.sock = s
                self.connected = True

                # 握手：接收手机分辨率
                self._recv_handshake()
                self._set_status("已连接", "#3fb950")

                # 启动收发线程
                threading.Thread(target=self._recv_loop, daemon=True).start()
                threading.Thread(target=self._send_loop, daemon=True).start()

                # 等待断线
                while self.connected:
                    time.sleep(0.5)

            except Exception:
                self.connected = False
                self._set_status("连接失败，3s 后重试…", "#f85149")

            time.sleep(3)

    def _recv_handshake(self):
        hdr = self._recvall(4)
        if not hdr:
            return
        length = struct.unpack(">I", hdr)[0]
        data = self._recvall(length)
        if data:
            try:
                info = json.loads(data.decode("utf-8"))
                self.phone_w = info.get("width", 1080)
                self.phone_h = info.get("height", 2400)
            except Exception:
                pass

    def _recvall(self, n: int) -> bytes | None:
        buf = bytearray()
        while len(buf) < n:
            try:
                chunk = self.sock.recv(n - len(buf))
                if not chunk:
                    self.connected = False
                    return None
                buf.extend(chunk)
            except OSError:
                self.connected = False
                return None
        return bytes(buf)

    # ── 接收图像流 ───────────────────────────────────────────

    def _recv_loop(self):
        while self.connected:
            hdr = self._recvall(4)
            if not hdr:
                break
            img_len = struct.unpack(">I", hdr)[0]
            if not (0 < img_len < 5_000_000):
                break

            t0 = time.perf_counter()
            raw = self._recvall(img_len)
            if not raw:
                break

            try:
                img = Image.open(io.BytesIO(raw))
            except Exception:
                continue

            # 计算画面在 canvas 中的显示区域
            cw = max(self.canvas.winfo_width(), WIN_W)
            ch = max(self.canvas.winfo_height(), WIN_H - 55)
            ratio = img.width / img.height
            if cw / ch > ratio:
                dh = ch
                dw = int(ch * ratio)
            else:
                dw = cw
                dh = int(cw / ratio)

            img = img.resize((dw, dh), Image.LANCZOS)
            img_tk = ImageTk.PhotoImage(img)

            lat_ms = int((time.perf_counter() - t0) * 1000)
            dx = (cw - dw) // 2
            dy = (ch - dh) // 2

            self.root.after(0, self._render, img_tk, dx, dy, dw, dh, lat_ms)

        self.connected = False
        self._set_status("连接已断开", "#f85149")

    def _render(self, img_tk, dx, dy, dw, dh, lat_ms):
        self._img_tk = img_tk
        self._disp_x, self._disp_y = dx, dy
        self._disp_w, self._disp_h = dw, dh
        self.canvas.delete("frame")
        self.canvas.create_image(dx, dy, anchor=tk.NW, image=img_tk,
                                 tags="frame")

        # FPS
        self._frame_count += 1
        now = time.time()
        if now - self._fps_ts >= 1.0:
            self._fps = self._frame_count
            self._frame_count = 0
            self._fps_ts = now
        self._fps_lbl.config(text=f"FPS: {self._fps}")
        self._lat_lbl.config(text=f"延迟: {lat_ms}ms")

    # ── 发送控制指令 ─────────────────────────────────────────

    def _send_loop(self):
        while self.connected:
            try:
                cmd = self.send_q.get(timeout=1)
                data = (json.dumps(cmd, ensure_ascii=False) + "\n").encode()
                self.sock.sendall(data)
            except queue.Empty:
                continue
            except OSError:
                self.connected = False
                break

    def _send(self, cmd: dict):
        if self.connected:
            self.send_q.put(cmd)

    # ── 坐标映射 ─────────────────────────────────────────────

    def _map(self, wx, wy):
        """窗口坐标 → 手机实际坐标"""
        rx = wx - self._disp_x
        ry = wy - self._disp_y
        px = int(rx * self.phone_w / max(self._disp_w, 1))
        py = int(ry * self.phone_h / max(self._disp_h, 1))
        px = max(0, min(self.phone_w, px))
        py = max(0, min(self.phone_h, py))
        return px, py

    # ── 鼠标事件 ─────────────────────────────────────────────

    def _md(self, e):
        self._drag_sx, self._drag_sy = e.x, e.y
        self._is_drag = False

    def _mm(self, e):
        dx = abs(e.x - self._drag_sx)
        dy = abs(e.y - self._drag_sy)
        if dx > DRAG_THRESHOLD or dy > DRAG_THRESHOLD:
            self._is_drag = True
        self._drag_ex, self._drag_ey = e.x, e.y

    def _mu(self, e):
        if self._is_drag:
            x1, y1 = self._map(self._drag_sx, self._drag_sy)
            x2, y2 = self._map(e.x, e.y)
            self._send({"action": "swipe",
                        "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                        "duration": 300})
        else:
            x, y = self._map(e.x, e.y)
            self._send({"action": "tap", "x": x, "y": y})
        self._is_drag = False

    def _scroll(self, e):
        cx, cy = self._map(e.x, e.y)
        dist = int(self.phone_h * SCROLL_RATIO)

        # 判断方向（Windows: delta; Linux: num）
        if hasattr(e, "delta") and e.delta != 0:
            down = e.delta < 0
        else:
            down = e.num == 5

        if down:
            # 滚轮向下 → 手机上滑（看下一页）
            cmd = {"action": "swipe", "x1": cx, "y1": cy + dist // 2,
                   "x2": cx, "y2": cy - dist // 2, "duration": 200}
        else:
            # 滚轮向上 → 手机下滑（看上一页）
            cmd = {"action": "swipe", "x1": cx, "y1": cy - dist // 2,
                   "x2": cx, "y2": cy + dist // 2, "duration": 200}
        self._send(cmd)

    # ── 状态更新 ─────────────────────────────────────────────

    def _set_status(self, text: str, color: str):
        self.root.after(0, lambda: self._status_lbl.config(
            text=f"● {text}", fg=color))

    def _on_close(self):
        self.connected = False
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.root.destroy()

    def run(self):
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.mainloop()


if __name__ == "__main__":
    PhoneMirrorClient().run()
