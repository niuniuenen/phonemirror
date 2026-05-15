package com.mirror.server;

import android.util.Log;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * TCP Socket 服务端
 * - 监听 PORT，等待 PC 连接
 * - 连接成功后发送握手（分辨率信息）
 * - 发送线程：持续推送最新 JPEG 帧（[4B 大端长度][JPEG数据]）
 * - 接收线程：按 \n 读取 JSON 控制指令并分发给 ControlAccessibilityService
 */
public class SocketServer {

    private static final String TAG  = "SocketServer";
    private static final int    PORT = 8888;
    private static final int    FRAME_QUEUE_SIZE = 2;  // 仅保留最新帧

    private final int phoneW, phoneH;

    private ServerSocket serverSocket;
    private Socket       clientSocket;
    private OutputStream out;

    private final AtomicBoolean running = new AtomicBoolean(false);

    // 帧队列（最新帧覆盖旧帧，避免积压）
    private final BlockingQueue<byte[]> frameQueue =
            new ArrayBlockingQueue<>(FRAME_QUEUE_SIZE);

    public SocketServer(int phoneW, int phoneH) {
        this.phoneW = phoneW;
        this.phoneH = phoneH;
    }

    // ── 启动/停止 ────────────────────────────────────────────

    public void start() {
        running.set(true);
        Thread t = new Thread(this::acceptLoop, "SocketAccept");
        t.setDaemon(true);
        t.start();
        Log.i(TAG, "SocketServer 已启动，监听端口 " + PORT);
    }

    public void stop() {
        running.set(false);
        closeAll();
    }

    /** 由 ScreenProjectionManager 回调，将最新帧放入队列 */
    public void pushFrame(byte[] jpegData) {
        if (jpegData == null || jpegData.length == 0) return;
        
        // 队列满时丢弃旧帧，保证实时性
        if (!frameQueue.offer(jpegData)) {
            frameQueue.poll();
            frameQueue.offer(jpegData);
        }
    }

    // ── 主循环：等待连接 ─────────────────────────────────────

    private void acceptLoop() {
        while (running.get()) {
            try {
                if (serverSocket == null || serverSocket.isClosed()) {
                    serverSocket = new ServerSocket(PORT);
                    serverSocket.setReuseAddress(true);
                }
                Log.i(TAG, "等待 PC 连接...");
                clientSocket = serverSocket.accept();
                clientSocket.setTcpNoDelay(true);
                clientSocket.setKeepAlive(true);
                out = clientSocket.getOutputStream();

                Log.i(TAG, "PC 已连接: " + clientSocket.getRemoteSocketAddress());

                // 发送握手（分辨率）
                sendHandshake();

                // 启动收发线程
                Thread recv = new Thread(() -> recvLoop(clientSocket), "CmdRecv");
                Thread send = new Thread(this::sendLoop, "FrameSend");
                recv.setDaemon(true);
                send.setDaemon(true);
                recv.start();
                send.start();

                send.join();   // 等待发送线程退出（即连接断开）
                recv.interrupt();

            } catch (Exception e) {
                if (running.get()) {
                    Log.w(TAG, "连接异常，等待重连: " + e.getMessage());
                }
                closeClient();
                sleep(2000);
            }
        }
    }

    // ── 握手包 ───────────────────────────────────────────────

    private void sendHandshake() throws IOException {
        JSONObject obj = new JSONObject();
        try {
            obj.put("type",    "handshake");
            obj.put("width",   phoneW);
            obj.put("height",  phoneH);
            obj.put("version", "1.0");
        } catch (Exception ignored) {}

        byte[] body = obj.toString().getBytes("UTF-8");
        sendPacket(body);
        Log.i(TAG, "握手已发送: " + obj);
    }

    // ── 发送循环 ─────────────────────────────────────────────

    private void sendLoop() {
        while (running.get() && clientSocket != null && !clientSocket.isClosed()) {
            try {
                byte[] frame = frameQueue.poll(500, java.util.concurrent.TimeUnit.MILLISECONDS);
                if (frame == null) continue;
                sendPacket(frame);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                break;
            } catch (IOException e) {
                Log.w(TAG, "发送失败，连接断开");
                break;
            }
        }
        closeClient();
    }

    /** 封装 [4字节大端长度][数据] 并发送 */
    private void sendPacket(byte[] data) throws IOException {
        byte[] header = ByteBuffer.allocate(4)
                .order(ByteOrder.BIG_ENDIAN)
                .putInt(data.length)
                .array();
        synchronized (this) {
            out.write(header);
            out.write(data);
            out.flush();
        }
    }

    // ── 接收循环（解析控制指令） ─────────────────────────────

    private void recvLoop(Socket sock) {
        try (InputStream is = sock.getInputStream();
             BufferedReader reader = new BufferedReader(new InputStreamReader(is, "UTF-8"))) {

            String line;
            while (!Thread.currentThread().isInterrupted()
                    && (line = reader.readLine()) != null) {
                line = line.trim();
                if (line.isEmpty()) continue;
                dispatchCommand(line);
            }
        } catch (IOException e) {
            Log.d(TAG, "接收线程退出: " + e.getMessage());
        }
    }

    private void dispatchCommand(String json) {
        try {
            JSONObject obj = new JSONObject(json);
            String action = obj.getString("action");

            ControlAccessibilityService svc = ControlAccessibilityService.getInstance();
            if (svc == null) {
                Log.w(TAG, "无障碍服务未就绪，忽略指令: " + action);
                return;
            }

            switch (action) {
                case "tap": {
                    int x = obj.getInt("x");
                    int y = obj.getInt("y");
                    Log.d(TAG, "Tap(" + x + "," + y + ")");
                    svc.dispatchTap(x, y);
                    break;
                }
                case "swipe": {
                    int x1 = obj.getInt("x1"), y1 = obj.getInt("y1");
                    int x2 = obj.getInt("x2"), y2 = obj.getInt("y2");
                    int dur = obj.optInt("duration", 200);
                    Log.d(TAG, "Swipe(" + x1 + "," + y1 + ")→(" + x2 + "," + y2 + ")");
                    svc.dispatchSwipe(x1, y1, x2, y2, dur);
                    break;
                }
                default:
                    Log.w(TAG, "未知指令: " + action);
            }
        } catch (Exception e) {
            Log.e(TAG, "指令解析失败: " + json, e);
        }
    }

    // ── 清理 ─────────────────────────────────────────────────

    private void closeClient() {
        try { if (clientSocket != null) clientSocket.close(); } catch (IOException ignored) {}
        clientSocket = null;
        out = null;
    }

    private void closeAll() {
        closeClient();
        try { if (serverSocket != null) serverSocket.close(); } catch (IOException ignored) {}
    }

    private void sleep(long ms) {
        try { Thread.sleep(ms); } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
