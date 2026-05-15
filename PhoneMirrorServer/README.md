# 手机投屏服务端 — Android 编译与安装指南

## 环境要求

| 工具 | 最低版本 | 下载地址 |
|------|---------|---------|
| Android Studio | Hedgehog (2023.1.1) 或更新 | https://developer.android.com/studio |
| JDK | 17（AS 自带） | — |
| Android SDK | API 34 (Android 14) | 通过 AS SDK Manager 安装 |
| 手机系统 | Android 10 (API 29)+ | — |

---

## 编译步骤

### 1. 打开项目

1. 启动 **Android Studio**
2. 菜单 → **File → Open**
3. 选择 `e:\jie\moyu\PhoneMirrorServer` 文件夹
4. 等待 Gradle 同步完成（首次需下载依赖，约 3–10 分钟）

> 若 Gradle 同步失败，检查网络是否可访问 `dl.google.com`，或在 **File → Settings → Build → Gradle → Gradle JDK** 中选择 JDK 17。

### 2. 配置 SDK

打开 **Tools → SDK Manager**，确保以下已安装：
- ☑ Android SDK Platform **API 34**
- ☑ Android SDK Build-Tools **34.0.0**

### 3. 构建 APK

**方式 A（推荐）：调试包，直接安装到手机**

```
菜单 → Build → Build Bundle(s) / APK(s) → Build APK(s)
```

生成路径：`app\build\outputs\apk\debug\app-debug.apk`

**方式 B：通过 USB 直接安装到手机（最简单）**

1. 手机开启**开发者模式** → 开启 **USB 调试**
2. USB 连接电脑
3. 点击 Android Studio 工具栏的 **▶ Run**（绿色三角）
4. APK 自动编译并安装到手机

---

## 手机配置步骤

### 第一步：安装 APK

将 `app-debug.apk` 复制到手机，使用文件管理器安装（需允许"安装未知来源应用"）。

### 第二步：开启无障碍服务

```
设置 → 无障碍 → 已安装的应用 → 手机投屏 → 开启
```

> ⚠️ MIUI/HyperOS 路径可能为：设置 → 特殊功能 → 无障碍

### 第三步：关闭电池优化（防止后台被杀）

```
设置 → 电池 → 选择应用"手机投屏" → 无限制
```

> MIUI 额外设置：安全中心 → 授权管理 → 后台运行，找到"手机投屏"允许后台运行

### 第四步：启动服务

1. 打开 **手机投屏** App
2. 点击"① 开启无障碍服务"（首次需要）
3. 点击"② 启动投屏服务"
4. 系统弹出屏幕录制权限对话框 → 点击**立即开始**
5. 通知栏出现"手机投屏运行中"即为成功

---

## 电脑端启动步骤

### 安装依赖

```powershell
cd e:\jie\moyu\phone_mirror
pip install -r requirements.txt
```

### 运行

```powershell
python phone_mirror_client.py
```

窗口出现后，点击中间的📡图标连接手机。

---

## 本地测试（无需手机）

```powershell
# 终端1：启动模拟手机服务端
python test_mock_server.py

# 终端2：修改 phone_mirror_client.py 第10行
# DEFAULT_HOST = "127.0.0.1"
# 然后运行客户端
python phone_mirror_client.py
```

---

## 网络拓扑

```
小米手机（热点 AP）
    IP: 192.168.43.1
    端口: 8888
        │
        │ WiFi（手机热点）
        │
华为电脑（STA）
    运行 phone_mirror_client.py
```

> ⚠️ **0流量保证**：手机开热点后，可在「手机设置 → 移动网络」中**关闭移动数据**。此时热点仅提供本地局域网，不消耗运营商流量。

---

## 常见问题

| 问题 | 解决方案 |
|------|---------|
| Gradle 同步失败 | 检查网络；或配置 HTTPS 代理 |
| 无障碍服务找不到 | 确认已安装 APK；AS直接Run时直接安装 |
| 连接超时 | 确认电脑已连接手机热点；检查防火墙 |
| 画面卡顿/黑屏 | 手机关闭省电模式；增大帧率到5fps |
| 点击无响应 | 确认无障碍服务已开启且App有悬浮窗权限 |
| MIUI 后台被杀 | 锁定后台任务（下拉多任务界面，长按App选"锁定"）|

---

## 文件结构

```
e:\jie\moyu\
├── phone_mirror\                    # 电脑端
│   ├── phone_mirror_client.py       # 主程序
│   ├── requirements.txt             # 依赖
│   └── test_mock_server.py          # 测试脚本
│
└── PhoneMirrorServer\               # 手机端 Android 项目
    ├── app\src\main\
    │   ├── AndroidManifest.xml
    │   ├── java\com\mirror\server\
    │   │   ├── MainActivity.java
    │   │   ├── MirrorForegroundService.java
    │   │   ├── ScreenProjectionManager.java
    │   │   ├── SocketServer.java
    │   │   └── ControlAccessibilityService.java
    │   └── res\
    │       ├── layout\activity_main.xml
    │       ├── values\strings.xml
    │       └── xml\accessibility_service_config.xml
    ├── app\build.gradle
    ├── build.gradle
    └── settings.gradle
```
