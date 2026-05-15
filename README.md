# 摸鱼 (Moyu) — Phone Screen Mirroring & Remote Control

[🇨🇳 **中文**](README_zh.md)

> **摸鱼 (mó yú)** is Chinese internet slang for "slacking off" — browse your phone on your work PC, undetected.

Mirror your Android phone screen to a PC over WiFi and control it with mouse & keyboard. **No root required.**

![Tkinter client screenshot](phone_mirror/screenshot.png)
*PhoneMirror Tkinter client — dark theme, frameless, always-on-top*

---

## ✨ Features

- **📱 Screen Mirroring** — Real-time phone screen display on PC via WiFi (MediaProjection API + JPEG streaming)
- **🖱️ Remote Control** — Click, drag, and scroll on PC to control the phone (AccessibilityService, no root)
- **🕵️ Stealth Mode** — PyQt5 client disguised as an IntelliJ IDEA "Build Inspection" tool; hide in plain sight at work
- **📶 Zero Traffic** — Phone acts as WiFi hotspot; turn off mobile data — all traffic is local LAN
- **⚡ Optimized Bandwidth** — Downscaled (360px wide), grayscaled, JPEG quality 35, frame-differencing to skip duplicates
- **🎭 3 Clients** — Choose from Tkinter (lightweight), PyQt5 (stealthy), or Flet (modern Flutter UI)
- **🛠️ No Root** — Uses Android AccessibilityService for gesture injection

---

## 🏗️ How It Works

```
┌─────────────────────┐         TCP (WiFi LAN)        ┌──────────────────────┐
│   Android Phone     │ ◄──────────────────────────► │        PC            │
│  (WiFi Hotspot)     │    port 8888                  │  (Connects to AP)    │
│                     │                               │                      │
│  PhoneMirrorServer  │  ──── JPEG frames ────────►  │  phone_mirror_*.py   │
│  (Java APK)         │  ◄── JSON commands ────────  │  (Python client)     │
└─────────────────────┘                               └──────────────────────┘
```

**Phone → PC:** Screen captured via `MediaProjection`, downscaled + grayscaled + JPEG-compressed, sent as `[4-byte length][JPEG data]`.

**PC → Phone:** Mouse/touch events sent as JSON lines (`{"action":"tap", x, y}`), executed by `AccessibilityService.dispatchGesture()`.

---

## 🚀 Getting Started

### Prerequisites

| Component | Requirements |
|-----------|-------------|
| **Android Phone** | Android 10+ (API 29+) |
| **PC** | Windows / macOS / Linux, Python 3.7+ |
| **Build (optional)** | Android Studio, JDK 17, Android SDK 34 |

### 1. Build & Install the Android App

```bash
cd PhoneMirrorServer
./gradlew assembleDebug
# or open in Android Studio and run
```

Then install `app/build/outputs/apk/debug/app-debug.apk` on your phone.

### 2. Configure the Phone

1. **Enable Accessibility Service** — Go to *Settings → Accessibility → PhoneMirrorControl* and turn it on (required for touch injection)
2. **Disable Battery Optimization** — Allow the app to run in background
3. **Turn on WiFi Hotspot** — Phone acts as the access point

### 3. Run the PC Client

```bash
cd phone_mirror
pip install -r requirements.txt
python phone_mirror_client.py   # Tkinter (lightweight)
# or
python phone_mirror_qt.py       # PyQt5 (IDEA disguise)
# or
python phone_mirror_flet.py     # Flet (modern UI)
```

Default IP: `192.168.43.1` (phone hotspot gateway), Port: `8888`.

### 4. Testing Without a Phone

```bash
cd phone_mirror
python mock_server.py
# Then connect any client to 127.0.0.1:8888
```

---

## 🎮 Usage

| PC Input | Phone Action |
|----------|-------------|
| Left click | Tap |
| Left drag | Swipe |
| Scroll wheel | Vertical swipe (page turn) |

The client window is **always-on-top** and **frameless** (Tkinter version). Use the gear icon ⚙️ to change IP/port.

---

## 📡 Protocol

### Phone → PC (Handshake)
```
[4-byte big-endian length][JSON: {type, width, height, version}]
```

### Phone → PC (Frames)
```
[4-byte big-endian length][JPEG bytes]
```

### PC → Phone (Commands)
```
{"action":"tap",           "x":100, "y":200}
{"action":"swipe",  "x1":100,"y1":200,"x2":300,"y2":400,"duration":300}
```

---

## 📁 Project Structure

```
moyu/
├── phone_mirror/                   # PC Python clients
│   ├── phone_mirror_client.py      # Tkinter client
│   ├── phone_mirror_qt.py          # PyQt5 IDEA-disguised client
│   ├── phone_mirror_flet.py        # Flet (Flutter) client
│   ├── mock_server.py              # Local test server
│   ├── requirements.txt            # PyQt5, Pillow
│   └── phone_mirror_client.spec    # PyInstaller spec
│
├── PhoneMirrorServer/              # Android app (Java)
│   ├── app/src/main/java/com/mirror/server/
│   │   ├── MainActivity.java               # UI + permissions
│   │   ├── MirrorForegroundService.java     # Foreground service
│   │   ├── ScreenProjectionManager.java     # Capture + encode
│   │   ├── SocketServer.java               # TCP server
│   │   └── ControlAccessibilityService.java # Gesture injection
│   └── app/build.gradle
│
└── README.md
```

---

## 🛠️ Tech Stack

| Layer | Technology |
|-------|-----------|
| Android | Java 17, Android SDK 34, MediaProjection API |
| PC Client | Python 3, Tkinter / PyQt5 / Flet, Pillow |
| Protocol | TCP, JSON, JPEG |
| Build | Gradle 8.4, PyInstaller |

---

