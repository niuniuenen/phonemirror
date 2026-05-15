# 摸鱼 — 手机投屏 & 远程控制

[🇬🇧 **English**](README.md)

> **摸鱼** — 上班时用电脑看手机，摸鱼神器。

通过 WiFi 将 Android 手机屏幕实时镜像到电脑，并支持鼠标键盘控制。**无需 Root。**

![Tkinter 客户端截图](phone_mirror/screenshot.png)
*PhoneMirror Tkinter 客户端 — 深色主题、无边框、窗口置顶*

---

## ✨ 功能

- **📱 屏幕镜像** — 通过 WiFi 实时显示手机屏幕（MediaProjection + JPEG 流）
- **🖱️ 远程控制** — 在电脑上点击、拖拽、滚动即可操控手机（无障碍服务，无需 Root）
- **🕵️ 伪装模式** — PyQt5 客户端伪装成 IntelliJ IDEA "Build Inspection" 工具，工位上光明正大使用
- **📶 零流量** — 手机开热点，电脑连热点局域网，关闭移动数据 — 完全本地流量
- **⚡ 带宽优化** — 缩放到 360px 宽、灰度化、JPEG 质量 35、帧差异检测跳过重复帧
- **🎭 三种客户端** — Tkinter（轻量）、PyQt5（伪装）、Flet（现代 Flutter UI）
- **🛠️ 无需 Root** — 基于 Android 无障碍服务实现手势注入

---

## 🏗️ 工作原理

```
┌─────────────────────┐         TCP (WiFi 局域网)       ┌──────────────────────┐
│    Android 手机      │ ◄────────────────────────────► │       电脑           │
│   (WiFi 热点)       │    端口 8888                    │  (连接手机热点)      │
│                     │                                 │                      │
│  PhoneMirrorServer  │  ──── JPEG 帧 ───────────────► │  phone_mirror_*.py   │
│  (Java APK)         │  ◄── JSON 命令 ─────────────── │  (Python 客户端)     │
└─────────────────────┘                                 └──────────────────────┘
```

**手机 → 电脑：** 通过 `MediaProjection` 截屏，缩放 + 灰度化 + JPEG 压缩，以 `[4字节长度][JPEG数据]` 格式发送。

**电脑 → 手机：** 鼠标事件转为 JSON 指令（`{"action":"tap", x, y}`），通过 `AccessibilityService.dispatchGesture()` 执行。

---

## 🚀 快速开始

### 环境要求

| 组件 | 要求 |
|-----------|-------------|
| **Android 手机** | Android 10+ (API 29+) |
| **电脑** | Windows / macOS / Linux，Python 3.7+ |
| **编译环境（可选）** | Android Studio、JDK 17、Android SDK 34 |

### 1. 编译安装 APK

```bash
cd PhoneMirrorServer
./gradlew assembleDebug
# 或用 Android Studio 直接运行
```

安装 `app/build/outputs/apk/debug/app-debug.apk` 到手机。

### 2. 配置手机

1. **开启无障碍服务** — *设置 → 无障碍 → PhoneMirrorControl*，打开开关（触控注入必需）
2. **关闭电池优化** — 允许后台运行
3. **开启 WiFi 热点** — 手机作为热点

### 3. 运行 PC 客户端

```bash
cd phone_mirror
pip install -r requirements.txt
python phone_mirror_client.py   # Tkinter（轻量）
# 或
python phone_mirror_qt.py       # PyQt5（伪装 IDEA）
# 或
python phone_mirror_flet.py     # Flet（现代 UI）
```

默认 IP：`192.168.43.1`（手机热点网关），端口：`8888`。

### 4. 无手机调试

```bash
cd phone_mirror
python mock_server.py
# 客户端连接 127.0.0.1:8888 即可
```

---

## 🎮 使用说明

| 电脑输入 | 手机动作 |
|----------|---------|
| 左键点击 | 点击 |
| 左键拖拽 | 滑动 |
| 滚轮滚动 | 上下翻页 |

客户端窗口**置顶**且**无边框**（Tkinter 版本）。点击 ⚙️ 图标修改 IP/端口。

---

## 📡 通信协议

### 手机 → 电脑（握手）
```
[4字节大端长度][JSON: {type, width, height, version}]
```

### 手机 → 电脑（帧数据）
```
[4字节大端长度][JPEG 数据]
```

### 电脑 → 手机（命令）
```
{"action":"tap",           "x":100, "y":200}
{"action":"swipe",  "x1":100,"y1":200,"x2":300,"y2":400,"duration":300}
```

---

## 📁 项目结构

```
moyu/
├── phone_mirror/                   # PC Python 客户端
│   ├── phone_mirror_client.py      # Tkinter 客户端
│   ├── phone_mirror_qt.py          # PyQt5 IDEA 伪装客户端
│   ├── phone_mirror_flet.py        # Flet (Flutter) 客户端
│   ├── mock_server.py              # 本地测试服务器
│   ├── requirements.txt            # PyQt5, Pillow
│   └── phone_mirror_client.spec    # PyInstaller 打包配置
│
├── PhoneMirrorServer/              # Android 应用 (Java)
│   ├── app/src/main/java/com/mirror/server/
│   │   ├── MainActivity.java               # 主界面 + 权限
│   │   ├── MirrorForegroundService.java     # 前台服务
│   │   ├── ScreenProjectionManager.java     # 截屏 + 编码
│   │   ├── SocketServer.java               # TCP 服务器
│   │   └── ControlAccessibilityService.java # 手势注入
│   └── app/build.gradle
│
├── README.md
└── README_zh.md
```

---

## 🛠️ 技术栈

| 层 | 技术 |
|-------|-----------|
| Android | Java 17, Android SDK 34, MediaProjection |
| PC 客户端 | Python 3, Tkinter / PyQt5 / Flet, Pillow |
| 通信协议 | TCP, JSON, JPEG |
| 构建工具 | Gradle 8.4, PyInstaller |

---

## 📄 许可证

MIT
