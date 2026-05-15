"""
模拟手机服务端 — 测试脚本
================================
用途：在没有手机的情况下，在 PC 本地模拟手机 Server，
      验证 phone_mirror_client.py 能正常接收画面和控制指令。

使用步骤：
  1. 先运行本脚本:  python mock_server.py
  2. 修改客户端 DEFAULT_HOST 为 "127.0.0.1"
  3. 再运行客户端:  python phone_mirror_client.py
"""

import socket
import struct
import threading
import json
import io
import time
import random
from PIL import Image, ImageDraw, ImageFont

HOST = "127.0.0.1"
PORT = 8888
PHONE_W = 1080
PHONE_H = 2400
FPS = 3
JPEG_QUALITY = 35
OUTPUT_W = 360
OUTPUT_H = int(OUTPUT_W * PHONE_H / PHONE_W)


def make_test_frame(frame_no: int) -> bytes:
    """生成带帧号的测试图片，模拟手机屏幕"""
    img = Image.new("L", (OUTPUT_W, OUTPUT_H), color=30)
    draw = ImageDraw.Draw(img)

    # 背景文字（模拟小说文本）
    lines = [
        "　　第一章  序幕",
        "",
        "　　这是一个测试画面，",
        "　　模拟手机屏幕内容。",
        "",
        f"　　当前帧编号: #{frame_no}",
        f"　　分辨率: {OUTPUT_W}×{OUTPUT_H}",
        f"　　时间: {time.strftime('%H:%M:%S')}",
        "",
        "　　用鼠标点击或滚动",
        "　　测试反向控制指令。",
    ]
    y = 40
    for line in lines:
        draw.text((20, y), line, fill=200)
        y += 32

    # 帧号标记
    draw.rectangle([0, 0, OUTPUT_W - 1, OUTPUT_H - 1], outline=80, width=2)
    draw.text((OUTPUT_W - 60, OUTPUT_H - 20), f"#{frame_no}", fill=120)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=JPEG_QUALITY)
    return buf.getvalue()


def send_handshake(conn: socket.socket):
    info = json.dumps({"type": "handshake",
                        "width": PHONE_W,
                        "height": PHONE_H,
                        "version": "1.0"}).encode()
    conn.sendall(struct.pack(">I", len(info)) + info)
    print(f"[握手] 已发送分辨率 {PHONE_W}x{PHONE_H}")


def handle_client(conn: socket.socket, addr):
    print(f"[连接] 客户端已连接: {addr}")
    send_handshake(conn)

    # 接收控制指令（独立线程）
    def recv_cmds():
        buf = ""
        while True:
            try:
                chunk = conn.recv(1024).decode("utf-8", errors="ignore")
                if not chunk:
                    break
                buf += chunk
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    line = line.strip()
                    if line:
                        try:
                            cmd = json.loads(line)
                            print(f"[指令] 收到: {cmd}")
                        except json.JSONDecodeError:
                            print(f"[指令] JSON解析失败: {line!r}")
            except OSError:
                break
        print("[指令] 接收线程退出")

    threading.Thread(target=recv_cmds, daemon=True).start()

    # 发送图像流
    frame_no = 0
    interval = 1.0 / FPS
    try:
        while True:
            t0 = time.perf_counter()
            jpeg = make_test_frame(frame_no)
            header = struct.pack(">I", len(jpeg))
            conn.sendall(header + jpeg)
            frame_no += 1

            elapsed = time.perf_counter() - t0
            sleep = max(0.0, interval - elapsed)
            time.sleep(sleep)
    except OSError as e:
        print(f"[断开] {e}")
    finally:
        conn.close()
        print("[连接] 客户端已断开")


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((HOST, PORT))
    srv.listen(1)
    print(f"[服务端] 模拟手机服务端已启动，监听 {HOST}:{PORT}")
    print(f"[服务端] 请将客户端 DEFAULT_HOST 改为 '127.0.0.1' 后运行")
    print("-" * 50)
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_client, args=(conn, addr),
                         daemon=True).start()


if __name__ == "__main__":
    main()
