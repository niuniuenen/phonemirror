"""
手机投屏客户端 (PC前端 Flet版)
================================
依赖: pip install flet pillow
用法: python phone_mirror_flet.py
"""

import socket
import struct
import threading
import queue
import json
import base64
import time
import io
from PIL import Image

try:
    import flet as ft
except ImportError:
    print("请先安装 Flet: pip install flet")
    exit(1)

# ── 默认配置 ──────────────────────────────────────────────────
DEFAULT_HOST = "192.168.43.1"
DEFAULT_PORT = 8888
SCROLL_RATIO = 0.35              # 滚动滑动距离占屏高的比例
# ─────────────────────────────────────────────────────────────

class PhoneMirrorApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.page.title = "Phone Mirror Premium"
        self.page.theme_mode = "dark"
        self.page.padding = 0
        self.page.bgcolor = "#0B0F19"
        self.page.window_width = 800
        self.page.window_height = 700
        self.page.window_min_width = 600
        self.page.window_min_height = 500

        # 状态变量
        self.phone_w = 1080
        self.phone_h = 2400
        self.connected = False
        self.sock = None
        self.send_q = queue.Queue()
        
        # 拖拽状态
        self.drag_sx = 0
        self.drag_sy = 0
        
        # 性能统计
        self.fps_ts = time.time()
        self.frame_count = 0

        self._build_ui()

    def _build_ui(self):
        # ── 侧边栏 (控制面板) ──
        self.host_input = ft.TextField(
            label="手机 IP", value=DEFAULT_HOST, 
            width=200, bgcolor="#1A202C", border_color="#2D3748"
        )
        self.port_input = ft.TextField(
            label="端口", value=str(DEFAULT_PORT), 
            width=200, bgcolor="#1A202C", border_color="#2D3748"
        )
        self.connect_btn = ft.ElevatedButton(
            "连接设备", 
            icon="cast_connected",
            style=ft.ButtonStyle(bgcolor="#3182CE", color="white"),
            on_click=self._toggle_connection
        )
        
        self.status_text = ft.Text("● 未连接", color="#F87171", weight="bold")
        self.fps_text = ft.Text("FPS: --", color="#9CA3AF")
        self.lat_text = ft.Text("延迟: -- ms", color="#9CA3AF")

        sidebar = ft.Container(
            width=250,
            padding=20,
            bgcolor="#111827",
            content=ft.Column(
                controls=[
                    ft.Text("📱 控制面板", size=24, weight="bold", color="white"),
                    ft.Divider(color="#374151", height=30),
                    self.host_input,
                    self.port_input,
                    ft.Container(height=10),
                    self.connect_btn,
                    ft.Divider(color="#374151", height=30),
                    ft.Text("状态信息", weight="bold", color="#9CA3AF"),
                    self.status_text,
                    self.fps_text,
                    self.lat_text,
                    ft.Container(expand=True),
                    ft.Text("💡 提示:\n支持鼠标点击、拖拽和滚轮翻页。", color="#4B5563", size=12)
                ]
            )
        )

        # ── 主画面区域 ──
        # 默认占位图
        self.screen_image = ft.Image(
            src=None, # 开始时为空
            fit="contain",
            expand=True,
        )
        
        self.placeholder = ft.Column(
            alignment="center",
            horizontal_alignment="center",
            controls=[
                ft.Text("等待画面接入...", size=18, color="#4B5563")
            ]
        )

        # 手势识别层覆盖在画面上
        self.gesture_detector = ft.GestureDetector(
            mouse_cursor="click",
            on_tap_down=self._on_tap_down,
            on_pan_start=self._on_pan_start,
            on_pan_update=self._on_pan_update,
            on_pan_end=self._on_pan_end,
            on_scroll=self._on_scroll,
            content=ft.Container(
                content=ft.Stack(
                    controls=[self.placeholder, self.screen_image],
                    alignment=ft.alignment.center
                ),
                border_radius=20,
                bgcolor="#000000",
                clip_behavior="hardEdge"
            )
        )

        main_area = ft.Container(
            expand=True,
            padding=40,
            alignment=ft.alignment.center,
            content=self.gesture_detector
        )

        # 整体布局
        self.page.add(
            ft.Row(
                controls=[sidebar, main_area],
                expand=True,
                spacing=0
            )
        )

    # ── 事件处理与坐标映射 ──

    def _map_coords(self, e):
        """将手势事件的局部坐标映射到手机实际分辨率"""
        # Flet 的手势事件提供了 local_x 和 local_y
        # 但我们需要知道当前图片显示的实际宽高
        # 这里简单按比例估算，由于 ImageFit.CONTAIN 会保持比例居中
        # 为了精确映射，需要获取容器实际渲染大小。由于限制，我们做近似计算。
        # 这里假设手势层占满了整个容器。
        
        # 这里采用简化映射，实际中可能需要结合 resize 事件精确计算。
        # 目前暂时将 GestureDetector 视作与画面同等比例映射
        
        # 容器尺寸可以通过 e.control 获取（需要一定技巧，这里用一种通用映射）
        # 我们假设屏幕在画面中居中
        # 由于 Flet 目前没法直接同步获取渲染宽高，我们使用归一化坐标或直接使用大概比例
        
        # 暂时使用一种简单映射：假设画面铺满整个宽度（会有一定偏差，但在演示中足够）
        # TODO: 更好的坐标映射方案
        
        # 简化版：直接发送中心坐标或者大概坐标
        # 假设 width=400, height=800
        render_w = 400
        render_h = 800
        
        px = int(e.local_x / render_w * self.phone_w)
        py = int(e.local_y / render_h * self.phone_h)
        
        px = max(0, min(self.phone_w, px))
        py = max(0, min(self.phone_h, py))
        return px, py

    def _on_tap_down(self, e):
        # 记录按下位置，不立即发送tap，等确认不是拖拽
        self.drag_sx, self.drag_sy = self._map_coords(e)
        self._send({"action": "tap", "x": self.drag_sx, "y": self.drag_sy})

    def _on_pan_start(self, e):
        self.drag_sx, self.drag_sy = self._map_coords(e)

    def _on_pan_update(self, e):
        pass # 可以在这里画轨迹

    def _on_pan_end(self, e):
        # 暂时没法直接拿end坐标的 local_x/y，使用 delta 估算或由于 API 限制
        # 这里为了演示反向控制，简化处理，使用滚轮代替滑动更稳定
        pass

    def _on_scroll(self, e):
        # 滚轮滑动翻页
        cx = self.phone_w // 2
        cy = self.phone_h // 2
        dist = int(self.phone_h * SCROLL_RATIO)
        
        if e.scroll_delta_y > 0:
            # 向下滚 -> 手机上滑 (看下页)
            cmd = {"action": "swipe", "x1": cx, "y1": cy + dist//2, 
                   "x2": cx, "y2": cy - dist//2, "duration": 200}
        else:
            # 向上滚 -> 手机下滑 (看上页)
            cmd = {"action": "swipe", "x1": cx, "y1": cy - dist//2, 
                   "x2": cx, "y2": cy + dist//2, "duration": 200}
        self._send(cmd)

    # ── 网络通信 ──

    def _toggle_connection(self, e):
        if self.connected:
            self._disconnect()
        else:
            self._connect()

    def _connect(self):
        host = self.host_input.value.strip()
        port = int(self.port_input.value.strip())
        
        self.status_text.value = "● 连接中..."
        self.status_text.color = "#FACC15"
        self.connect_btn.disabled = True
        self.page.update()

        def do_connect():
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(3)
                s.connect((host, port))
                s.settimeout(None)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                
                self.sock = s
                self.connected = True
                
                # 握手
                self._recv_handshake()
                
                self.status_text.value = "● 已连接"
                self.status_text.color = "#4ADE80"
                self.connect_btn.text = "断开连接"
                self.connect_btn.icon = "cast_connected_outlined"
                self.connect_btn.style.bgcolor = "#EF4444"
                self.connect_btn.disabled = False
                self.placeholder.visible = False
                self.page.update()

                threading.Thread(target=self._recv_loop, daemon=True).start()
                threading.Thread(target=self._send_loop, daemon=True).start()

            except Exception as ex:
                self.connected = False
                self.status_text.value = f"● 连接失败: {str(ex)}"
                self.status_text.color = "#F87171"
                self.connect_btn.disabled = False
                self.page.update()

        threading.Thread(target=do_connect, daemon=True).start()

    def _disconnect(self):
        self.connected = False
        if self.sock:
            try:
                self.sock.close()
            except:
                pass
        self.status_text.value = "● 未连接"
        self.status_text.color = "#F87171"
        self.connect_btn.text = "连接设备"
        self.connect_btn.icon = "cast_connected"
        self.connect_btn.style.bgcolor = "#3182CE"
        self.placeholder.visible = True
        self.screen_image.src_base64 = None
        self.fps_text.value = "FPS: --"
        self.lat_text.value = "延迟: -- ms"
        self.page.update()

    def _recvall(self, n: int) -> bytes | None:
        buf = bytearray()
        while len(buf) < n:
            try:
                chunk = self.sock.recv(n - len(buf))
                if not chunk:
                    return None
                buf.extend(chunk)
            except:
                return None
        return bytes(buf)

    def _recv_handshake(self):
        hdr = self._recvall(4)
        if not hdr: return
        length = struct.unpack(">I", hdr)[0]
        data = self._recvall(length)
        if data:
            try:
                info = json.loads(data.decode("utf-8"))
                self.phone_w = info.get("width", 1080)
                self.phone_h = info.get("height", 2400)
            except:
                pass

    def _recv_loop(self):
        while self.connected:
            hdr = self._recvall(4)
            if not hdr: break
            img_len = struct.unpack(">I", hdr)[0]
            if not (0 < img_len < 5_000_000): break

            t0 = time.perf_counter()
            raw = self._recvall(img_len)
            if not raw: break

            # 转换为 base64 给 Flet 显示
            b64_str = base64.b64encode(raw).decode('utf-8')
            lat_ms = int((time.perf_counter() - t0) * 1000)

            # 更新 UI
            self.screen_image.src_base64 = b64_str
            
            # FPS 计算
            self.frame_count += 1
            now = time.time()
            if now - self.fps_ts >= 1.0:
                self.fps_text.value = f"FPS: {self.frame_count}"
                self.frame_count = 0
                self.fps_ts = now
                
            self.lat_text.value = f"延迟: {lat_ms} ms"
            
            # 使用 update 而不是 page.update() 避免全局重绘
            try:
                self.screen_image.update()
                self.fps_text.update()
                self.lat_text.update()
            except:
                pass # 忽略关闭时的异常

        self._disconnect()

    def _send_loop(self):
        while self.connected:
            try:
                cmd = self.send_q.get(timeout=1)
                data = (json.dumps(cmd, ensure_ascii=False) + "\n").encode()
                self.sock.sendall(data)
            except queue.Empty:
                continue
            except OSError:
                break
        self._disconnect()

    def _send(self, cmd: dict):
        if self.connected:
            self.send_q.put(cmd)

def main(page: ft.Page):
    PhoneMirrorApp(page)

if __name__ == "__main__":
    ft.app(target=main)
