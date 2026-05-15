package com.mirror.server;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * 屏幕采集与图像处理模块
 * 采集 → 下采样 → 灰度化 → 差分检测 → JPEG压缩 → 回调
 */
public class ScreenProjectionManager {

    private static final String TAG = "ScreenProjMgr";

    // ── 输出参数（可在此调整） ───────────────────────────────
    private static final int    OUTPUT_WIDTH  = 360;     // 输出宽度(px)
    private static final int    JPEG_QUALITY  = 35;      // JPEG 质量(0-100)
    private static final int    TARGET_FPS    = 3;       // 目标帧率
    private static final int    DIFF_SAMPLES  = 256;     // 差分采样像素数
    private static final int    DIFF_THRESHOLD = 8;      // 灰度差异阈值
    // ────────────────────────────────────────────────────────

    public interface FrameCallback {
        void onFrame(byte[] jpegData);
    }

    private final MediaProjection mediaProjection;
    private final int screenW, screenH, screenDpi;
    private final int outW, outH;
    private final FrameCallback callback;

    private ImageReader   imageReader;
    private VirtualDisplay virtualDisplay;
    private HandlerThread  handlerThread;
    private Handler        handler;

    private final AtomicBoolean running = new AtomicBoolean(false);

    // 差分检测
    private int[] lastSamples;

    // 灰度画笔（复用）
    private final Paint grayPaint;

    public ScreenProjectionManager(MediaProjection projection,
                                   int w, int h, int dpi,
                                   FrameCallback cb) {
        this.mediaProjection = projection;
        this.screenW = w;
        this.screenH = h;
        this.screenDpi = dpi;
        this.callback = cb;
        this.outW = OUTPUT_WIDTH;
        this.outH = (int) (OUTPUT_WIDTH * ((float) h / w));

        // 初始化灰度画笔
        ColorMatrix cm = new ColorMatrix();
        cm.setSaturation(0f);
        grayPaint = new Paint();
        grayPaint.setColorFilter(new ColorMatrixColorFilter(cm));
    }

    public void start() {
        running.set(true);

        handlerThread = new HandlerThread("ImgReaderThread");
        handlerThread.start();
        handler = new Handler(handlerThread.getLooper());

        imageReader = ImageReader.newInstance(
                screenW, screenH, PixelFormat.RGBA_8888, 2);

        virtualDisplay = mediaProjection.createVirtualDisplay(
                "MirrorVDisplay",
                screenW, screenH, screenDpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                imageReader.getSurface(), null, handler);

        Thread procThread = new Thread(this::processLoop, "FrameProcessor");
        procThread.setDaemon(true);
        procThread.start();

        Log.i(TAG, "采集已启动: " + screenW + "x" + screenH
                + " → " + outW + "x" + outH + " @ " + TARGET_FPS + "fps");
    }

    public void stop() {
        running.set(false);
        if (virtualDisplay != null) virtualDisplay.release();
        if (imageReader != null)    imageReader.close();
        if (handlerThread != null)  handlerThread.quitSafely();
    }

    // ── 主处理循环 ───────────────────────────────────────────

    private void processLoop() {
        final long frameIntervalMs = 1000L / TARGET_FPS;

        while (running.get()) {
            long t0 = System.currentTimeMillis();

            try {
                Image image = imageReader.acquireLatestImage();
                if (image == null) {
                    sleepMs(50);
                    continue;
                }

                byte[] jpeg;
                try {
                    jpeg = processImage(image);
                } finally {
                    image.close();
                }

                if (jpeg != null) {
                    callback.onFrame(jpeg);
                }

                long elapsed = System.currentTimeMillis() - t0;
                sleepMs(Math.max(0L, frameIntervalMs - elapsed));

            } catch (Exception e) {
                Log.e(TAG, "处理帧异常", e);
                sleepMs(200);
            }
        }
    }

    // ── 图像处理流水线 ───────────────────────────────────────

    private byte[] processImage(Image image) {
        // 1. 从 ImageReader 读取 RGBA 数据 → Bitmap
        Image.Plane plane = image.getPlanes()[0];
        ByteBuffer buf = plane.getBuffer();
        int rowStride  = plane.getRowStride();
        int pixStride  = plane.getPixelStride();
        int paddedW    = rowStride / pixStride;
        int imgW       = image.getWidth();
        int imgH       = image.getHeight();

        Bitmap raw = Bitmap.createBitmap(paddedW, imgH, Bitmap.Config.ARGB_8888);
        raw.copyPixelsFromBuffer(buf);

        // 裁掉行填充
        Bitmap cropped = (paddedW == imgW)
                ? raw
                : Bitmap.createBitmap(raw, 0, 0, imgW, imgH);

        // 2. 下采样
        Bitmap scaled = Bitmap.createScaledBitmap(cropped, outW, outH, true);
        if (cropped != raw) cropped.recycle();
        raw.recycle();

        // 3. 灰度化
        Bitmap gray = Bitmap.createBitmap(outW, outH, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(gray);
        canvas.drawBitmap(scaled, 0, 0, grayPaint);
        scaled.recycle();

        // 4. 差分检测
        if (!hasChanged(gray)) {
            gray.recycle();
            return null;   // 画面无变化，跳过
        }

        // 5. JPEG 压缩
        ByteArrayOutputStream out = new ByteArrayOutputStream(32 * 1024);
        gray.compress(Bitmap.CompressFormat.JPEG, JPEG_QUALITY, out);
        gray.recycle();

        return out.toByteArray();
    }

    /**
     * 简单差分检测：均匀采样 DIFF_SAMPLES 个像素，
     * 若平均绝对差超过阈值则认为画面有变化。
     */
    private boolean hasChanged(Bitmap bmp) {
        int total = outW * outH;
        int step  = Math.max(1, total / DIFF_SAMPLES);

        int[] pixels = new int[DIFF_SAMPLES];
        int[] samples = new int[DIFF_SAMPLES];
        int idx = 0;
        for (int i = 0; i < total && idx < DIFF_SAMPLES; i += step) {
            int x = i % outW;
            int y = i / outW;
            int argb = bmp.getPixel(x, y);
            // 取 R 通道作为灰度值（已灰度化，R=G=B）
            samples[idx++] = (argb >> 16) & 0xFF;
        }

        if (lastSamples == null) {
            lastSamples = samples;
            return true;
        }

        long diff = 0;
        for (int i = 0; i < idx; i++) {
            diff += Math.abs(samples[i] - lastSamples[i]);
        }
        long avgDiff = diff / idx;

        if (avgDiff >= DIFF_THRESHOLD) {
            lastSamples = samples;
            return true;
        }
        return false;
    }

    private void sleepMs(long ms) {
        if (ms <= 0) return;
        try { Thread.sleep(ms); } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
