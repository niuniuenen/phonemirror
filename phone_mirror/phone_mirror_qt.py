"""
Code Review Tool - Internal Build Inspection
(实际是手机投屏客户端，伪装成 IDEA 插件风格)
依赖: pip install PyQt5 Pillow
"""
import socket, struct, threading, queue, json, io, time, sys
from PyQt5.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QFrame, QSplitter, QTreeWidget,
    QTreeWidgetItem, QTabBar, QStatusBar, QProgressBar, QToolBar, QAction,
    QSizePolicy, QStyle, QMenu)
from PyQt5.QtCore import Qt, QPoint, QTimer, pyqtSignal, QSize, QThread
from PyQt5.QtGui import QPixmap, QImage, QFont, QColor, QPainter, QIcon, QCursor

DEFAULT_HOST = "10.59.0.152"
DEFAULT_PORT = 8888
SCROLL_RATIO = 0.35
DRAG_THRESHOLD = 6

# ── IDEA Darcula 配色 ──
IDEA_STYLES = """
* { font-family: "JetBrains Mono", "Consolas", "Courier New", monospace; font-size: 12px; }
QWidget { background: #2b2b2b; color: #a9b7c6; border: none; }
QFrame#titleBar { background: #3c3f41; border-bottom: 1px solid #515151; }
QLabel#titleLabel { color: #bbbbbb; font-size: 13px; font-weight: bold; }
QLabel#menuLabel { color: #bbbbbb; font-size: 12px; padding: 2px 8px; }
QLabel#menuLabel:hover { background: #4e5254; }
QPushButton#winBtn { background: transparent; color: #888; font-size: 14px;
    padding: 4px 10px; border: none; min-width: 30px; }
QPushButton#winBtn:hover { background: #515658; color: #ccc; }
QTabBar { background: #3c3f41; }
QTabBar::tab { background: #3c3f41; color: #888; padding: 6px 16px;
    border: none; border-bottom: 2px solid transparent; min-width: 80px; }
QTabBar::tab:selected { color: #a9b7c6; border-bottom: 2px solid #4a82c7;
    background: #2b2b2b; }
QTabBar::tab:hover { color: #bbb; background: #353738; }
QTreeWidget { background: #2b2b2b; color: #a9b7c6; border: none;
    selection-background-color: #214283; font-size: 12px; }
QTreeWidget::item { padding: 2px 0; }
QTreeWidget::item:hover { background: #353739; }
QSplitter::handle { background: #3c3f41; width: 1px; }
QLineEdit { background: #45494a; color: #a9b7c6; border: 1px solid #646464;
    border-radius: 2px; padding: 3px 6px; }
QLineEdit:focus { border: 1px solid #4a82c7; }
QPushButton#actionBtn { background: #365880; color: #a9b7c6; border: none;
    border-radius: 2px; padding: 4px 12px; }
QPushButton#actionBtn:hover { background: #4a6fa5; }
QPushButton#actionBtn:pressed { background: #2d4a6e; }
QFrame#toolbar { background: #3c3f41; border-bottom: 1px solid #515151; }
QFrame#statusBar { background: #3c3f41; border-top: 1px solid #515151; }
QFrame#sidebar { background: #2b2b2b; border-right: 1px solid #3c3f41; }
QLabel#statusLabel { color: #666; font-size: 11px; padding: 0 8px; }
QLabel#greenDot { color: #50a14f; }
QLabel#redDot { color: #e45649; }
QLabel#yellowDot { color: #e5c07b; }
QProgressBar { background: #3c3f41; border: none; height: 2px; }
QProgressBar::chunk { background: #4a82c7; }
QFrame#settingsPanel { background: #313335; border: 1px solid #515151; }
"""

FAKE_FILES = [
    ("src/main/java/com/app", [
        ("MainActivity.java", "☕"), ("AppConfig.java", "☕"),
        ("NetworkManager.java", "☕"), ("DataRepository.java", "☕"),
    ]),
    ("src/main/res/layout", [
        ("activity_main.xml", "🔷"), ("fragment_detail.xml", "🔷"),
    ]),
    ("src/test/java", [
        ("MainActivityTest.java", "☕"), ("NetworkTest.java", "☕"),
    ]),
    ("gradle/wrapper", [
        ("gradle-wrapper.properties", "⚙"), ("build.gradle", "🐘"),
    ]),
]


class ImageReceiver(QThread):
    """接收图像帧的工作线程"""
    frame_received = pyqtSignal(bytes, int)  # jpeg_data, latency_ms
    status_changed = pyqtSignal(str, str)     # text, color_name
    handshake_done = pyqtSignal(int, int)      # phone_w, phone_h

    def __init__(self, host, port):
        super().__init__()
        self.host = host
        self.port = port
        self.sock = None
        self.connected = False
        self.send_q = queue.Queue()
        self._stop = False

    def _recvall(self, n):
        buf = bytearray()
        while len(buf) < n and not self._stop:
            try:
                chunk = self.sock.recv(n - len(buf))
                if not chunk:
                    return None
                buf.extend(chunk)
            except OSError:
                return None
        return bytes(buf) if len(buf) == n else None

    def run(self):
        self._stop = False
        while not self._stop:
            self.status_changed.emit("Connecting...", "yellow")
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(6)
                s.connect((self.host, self.port))
                s.settimeout(None)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.sock = s
                self.connected = True

                # 握手
                hdr = self._recvall(4)
                if hdr:
                    length = struct.unpack(">I", hdr)[0]
                    data = self._recvall(length)
                    if data:
                        info = json.loads(data.decode("utf-8"))
                        self.handshake_done.emit(
                            info.get("width", 1080), info.get("height", 2400))

                self.status_changed.emit("Connected", "green")

                # 启动发送线程
                threading.Thread(target=self._send_loop, daemon=True).start()

                # 接收循环
                while self.connected and not self._stop:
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
                    lat = int((time.perf_counter() - t0) * 1000)
                    self.frame_received.emit(raw, lat)

            except Exception:
                pass

            self.connected = False
            if not self._stop:
                self.status_changed.emit("Disconnected, retrying...", "red")
                time.sleep(3)

    def _send_loop(self):
        while self.connected and not self._stop:
            try:
                cmd = self.send_q.get(timeout=1)
                data = (json.dumps(cmd, ensure_ascii=False) + "\n").encode()
                self.sock.sendall(data)
            except queue.Empty:
                continue
            except OSError:
                break

    def send_cmd(self, cmd):
        if self.connected:
            self.send_q.put(cmd)

    def stop(self):
        self._stop = True
        self.connected = False
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass


class ScreenLabel(QLabel):
    """显示手机画面的Label，处理鼠标事件进行坐标映射"""
    tap_signal = pyqtSignal(int, int)
    swipe_signal = pyqtSignal(int, int, int, int, int)
    scroll_signal = pyqtSignal(int, int, bool)

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(200, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background: #1e1e1e;")
        self.phone_w, self.phone_h = 1080, 2400
        self._pixmap = None
        self._drag_start = None
        self._is_drag = False
        self._show_placeholder()

    def _show_placeholder(self):
        self.setText("  Waiting for build output...  ")
        self.setStyleSheet("background: #1e1e1e; color: #555; font-size: 13px;")

    def set_frame(self, jpeg_data):
        qimg = QImage.fromData(jpeg_data)
        if qimg.isNull():
            return
        self._pixmap = QPixmap.fromImage(qimg)
        self._update_display()

    def _update_display(self):
        if not self._pixmap:
            return
        w, h = self.width(), self.height()
        scaled = self._pixmap.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.setPixmap(scaled)
        self.setStyleSheet("background: #1e1e1e;")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._update_display()

    def _map_coords(self, pos):
        if not self.pixmap():
            return 0, 0
        pw, ph = self.pixmap().width(), self.pixmap().height()
        ox = (self.width() - pw) // 2
        oy = (self.height() - ph) // 2
        rx, ry = pos.x() - ox, pos.y() - oy
        px = int(rx * self.phone_w / max(pw, 1))
        py = int(ry * self.phone_h / max(ph, 1))
        return max(0, min(self.phone_w, px)), max(0, min(self.phone_h, py))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_start = e.pos()
            self._is_drag = False

    def mouseMoveEvent(self, e):
        if self._drag_start:
            dx = abs(e.pos().x() - self._drag_start.x())
            dy = abs(e.pos().y() - self._drag_start.y())
            if dx > DRAG_THRESHOLD or dy > DRAG_THRESHOLD:
                self._is_drag = True

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or not self._drag_start:
            return
        if self._is_drag:
            x1, y1 = self._map_coords(self._drag_start)
            x2, y2 = self._map_coords(e.pos())
            self.swipe_signal.emit(x1, y1, x2, y2, 300)
        else:
            x, y = self._map_coords(e.pos())
            self.tap_signal.emit(x, y)
        self._drag_start = None
        self._is_drag = False

    def wheelEvent(self, e):
        x, y = self._map_coords(e.pos())
        down = e.angleDelta().y() < 0
        self.scroll_signal.emit(x, y, down)


class IDEAWindow(QWidget):
    """主窗口 - 伪装成 IntelliJ IDEA 的 Build / Inspection 工具"""

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setMinimumSize(700, 450)
        self.resize(900, 620)
        self.setStyleSheet(IDEA_STYLES)

        self.phone_w, self.phone_h = 1080, 2400
        self._frame_count = 0
        self._fps_ts = time.time()
        self._fps = 0
        self._drag_pos = None
        self._receiver = None
        self._settings_visible = False

        self._build_ui()
        self._connect_default()

    # ── UI 构建 ──

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._make_titlebar())
        root.addWidget(self._make_menubar())
        root.addWidget(self._make_toolbar())
        root.addWidget(self._make_body())
        root.addWidget(self._make_statusbar())

    def _make_titlebar(self):
        bar = QFrame()
        bar.setObjectName("titleBar")
        bar.setFixedHeight(30)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10, 0, 4, 0)
        lay.setSpacing(0)

        title = QLabel("  IntelliJ IDEA — PhoneMirrorServer [app]")
        title.setObjectName("titleLabel")
        lay.addWidget(title)
        lay.addStretch()

        for txt, slot in [("─", self.showMinimized), ("□", self._toggle_max), ("✕", self.close)]:
            b = QPushButton(txt)
            b.setObjectName("winBtn")
            b.clicked.connect(slot)
            b.setFixedSize(36, 28)
            lay.addWidget(b)

        bar.mousePressEvent = self._bar_press
        bar.mouseMoveEvent = self._bar_move
        return bar

    def _make_menubar(self):
        bar = QFrame()
        bar.setObjectName("titleBar")
        bar.setFixedHeight(24)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10, 0, 0, 0)
        lay.setSpacing(0)
        for m in ["File", "Edit", "View", "Navigate", "Code", "Refactor", "Build", "Run", "Tools", "Help"]:
            lb = QLabel(m)
            lb.setObjectName("menuLabel")
            lay.addWidget(lb)
        lay.addStretch()
        return bar

    def _make_toolbar(self):
        bar = QFrame()
        bar.setObjectName("toolbar")
        bar.setFixedHeight(28)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setSpacing(4)

        # 伪造工具栏按钮
        icons = ["▶ app", "🔨", "🐛", "📋", "⟳"]
        for ic in icons:
            lb = QLabel(ic)
            lb.setStyleSheet("color: #999; padding: 2px 6px; font-size: 11px;")
            lay.addWidget(lb)
        lay.addStretch()

        # 搜索框
        search = QLineEdit()
        search.setPlaceholderText("🔍 Search Everywhere  (Double Shift)")
        search.setFixedWidth(240)
        search.setFixedHeight(22)
        lay.addWidget(search)
        return bar

    def _make_body(self):
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._make_sidebar())
        splitter.addWidget(self._make_center())
        splitter.setSizes([200, 700])
        splitter.setHandleWidth(1)
        return splitter

    def _make_sidebar(self):
        frame = QFrame()
        frame.setObjectName("sidebar")
        frame.setMinimumWidth(160)
        frame.setMaximumWidth(300)
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # 侧边栏标签
        header = QLabel("  ▼ Project")
        header.setFixedHeight(24)
        header.setStyleSheet("background: #3c3f41; color: #aaa; font-weight: bold; font-size: 11px; padding-left: 4px;")
        lay.addWidget(header)

        # 假文件树
        tree = QTreeWidget()
        tree.setHeaderHidden(True)
        tree.setIndentation(16)
        tree.setAnimated(True)

        root_item = QTreeWidgetItem(tree, ["📁 PhoneMirrorServer"])
        root_item.setExpanded(True)
        for folder, files in FAKE_FILES:
            folder_item = QTreeWidgetItem(root_item, [f"📁 {folder.split('/')[-1]}"])
            folder_item.setExpanded(folder == "src/main/java/com/app")
            for fname, icon in files:
                QTreeWidgetItem(folder_item, [f"{icon} {fname}"])

        lay.addWidget(tree)

        # 设置面板（隐藏的连接配置）
        self._settings_panel = QFrame()
        self._settings_panel.setObjectName("settingsPanel")
        self._settings_panel.setVisible(False)
        sl = QVBoxLayout(self._settings_panel)
        sl.setContentsMargins(8, 8, 8, 8)
        sl.setSpacing(6)

        sl.addWidget(QLabel("Remote Host:"))
        self._host_input = QLineEdit(DEFAULT_HOST)
        sl.addWidget(self._host_input)

        sl.addWidget(QLabel("Port:"))
        self._port_input = QLineEdit(str(DEFAULT_PORT))
        sl.addWidget(self._port_input)

        btn_row = QHBoxLayout()
        conn_btn = QPushButton("Apply")
        conn_btn.setObjectName("actionBtn")
        conn_btn.clicked.connect(self._apply_settings)
        btn_row.addWidget(conn_btn)

        disc_btn = QPushButton("Stop")
        disc_btn.setObjectName("actionBtn")
        disc_btn.clicked.connect(self._disconnect)
        btn_row.addWidget(disc_btn)
        sl.addLayout(btn_row)

        lay.addWidget(self._settings_panel)
        return frame

    def _make_center(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # 标签页栏
        self._tabs = QTabBar()
        self._tabs.addTab("Build Output")
        self._tabs.addTab("Logcat")
        self._tabs.addTab("Inspection Results")
        self._tabs.setCurrentIndex(0)
        self._tabs.setExpanding(False)
        lay.addWidget(self._tabs)

        # 画面区域
        self._screen = ScreenLabel()
        self._screen.tap_signal.connect(self._on_tap)
        self._screen.swipe_signal.connect(self._on_swipe)
        self._screen.scroll_signal.connect(self._on_scroll)
        lay.addWidget(self._screen)

        return w

    def _make_statusbar(self):
        bar = QFrame()
        bar.setObjectName("statusBar")
        bar.setFixedHeight(22)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setSpacing(12)

        self._status_dot = QLabel("●")
        self._status_dot.setObjectName("redDot")
        self._status_dot.setFixedWidth(12)
        lay.addWidget(self._status_dot)

        self._status_text = QLabel("Waiting for device...")
        self._status_text.setObjectName("statusLabel")
        lay.addWidget(self._status_text)

        lay.addStretch()

        # FPS 伪装成 Memory
        self._fps_label = QLabel("Memory: -- MB")
        self._fps_label.setObjectName("statusLabel")
        lay.addWidget(self._fps_label)

        self._lat_label = QLabel("GC: -- ms")
        self._lat_label.setObjectName("statusLabel")
        lay.addWidget(self._lat_label)

        # 版本号
        ver = QLabel("IntelliJ IDEA 2024.3.1")
        ver.setObjectName("statusLabel")
        lay.addWidget(ver)

        # 齿轮按钮 - 打开隐藏的设置面板
        gear = QPushButton("⚙")
        gear.setObjectName("winBtn")
        gear.setFixedSize(22, 20)
        gear.setToolTip("Build Settings")
        gear.clicked.connect(self._toggle_settings)
        lay.addWidget(gear)

        return bar

    # ── 标题栏拖拽 ──

    def _bar_press(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_pos = e.globalPos() - self.frameGeometry().topLeft()

    def _bar_move(self, e):
        if self._drag_pos and e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self._drag_pos)

    def _toggle_max(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    # ── 设置面板 ──

    def _toggle_settings(self):
        self._settings_visible = not self._settings_visible
        self._settings_panel.setVisible(self._settings_visible)

    def _apply_settings(self):
        self._disconnect()
        host = self._host_input.text().strip()
        port = int(self._port_input.text().strip())
        self._start_connection(host, port)
        self._settings_panel.setVisible(False)
        self._settings_visible = False

    # ── 网络连接 ──

    def _connect_default(self):
        self._start_connection(DEFAULT_HOST, DEFAULT_PORT)

    def _start_connection(self, host, port):
        self._receiver = ImageReceiver(host, port)
        self._receiver.frame_received.connect(self._on_frame)
        self._receiver.status_changed.connect(self._on_status)
        self._receiver.handshake_done.connect(self._on_handshake)
        self._receiver.start()

    def _disconnect(self):
        if self._receiver:
            self._receiver.stop()
            self._receiver.wait(2000)
            self._receiver = None
        self._on_status("Stopped", "red")

    def _on_handshake(self, w, h):
        self.phone_w, self.phone_h = w, h
        self._screen.phone_w = w
        self._screen.phone_h = h

    def _on_frame(self, jpeg_data, lat_ms):
        self._screen.set_frame(jpeg_data)

        self._frame_count += 1
        now = time.time()
        if now - self._fps_ts >= 1.0:
            self._fps = self._frame_count
            self._frame_count = 0
            self._fps_ts = now

        # 伪装成 Memory 和 GC 信息
        fake_mem = 256 + self._fps * 3
        self._fps_label.setText(f"Memory: {fake_mem} MB")
        self._lat_label.setText(f"GC: {lat_ms} ms")

    def _on_status(self, text, color):
        color_map = {"green": "greenDot", "red": "redDot", "yellow": "yellowDot"}
        self._status_dot.setObjectName(color_map.get(color, "redDot"))
        self._status_dot.setStyle(self._status_dot.style())  # force refresh
        # 伪装状态文本
        fake_map = {
            "Connected": "Build running...",
            "Connecting...": "Syncing project...",
            "Disconnected, retrying...": "Build failed, retrying...",
            "Stopped": "Build stopped",
        }
        self._status_text.setText(fake_map.get(text, text))

    # ── 控制指令 ──

    def _on_tap(self, x, y):
        if self._receiver:
            self._receiver.send_cmd({"action": "tap", "x": x, "y": y})

    def _on_swipe(self, x1, y1, x2, y2, dur):
        if self._receiver:
            self._receiver.send_cmd({"action": "swipe", "x1": x1, "y1": y1,
                                     "x2": x2, "y2": y2, "duration": dur})

    def _on_scroll(self, cx, cy, down):
        dist = int(self.phone_h * SCROLL_RATIO)
        if down:
            cmd = {"action": "swipe", "x1": cx, "y1": cy + dist // 2,
                   "x2": cx, "y2": cy - dist // 2, "duration": 200}
        else:
            cmd = {"action": "swipe", "x1": cx, "y1": cy - dist // 2,
                   "x2": cx, "y2": cy + dist // 2, "duration": 200}
        if self._receiver:
            self._receiver.send_cmd(cmd)

    # ── 窗口关闭 ──

    def closeEvent(self, e):
        self._disconnect()
        e.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setFont(QFont("Consolas", 10))
    win = IDEAWindow()
    win.show()
    sys.exit(app.exec_())
