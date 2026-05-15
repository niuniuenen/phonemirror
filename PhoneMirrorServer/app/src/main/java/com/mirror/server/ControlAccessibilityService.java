package com.mirror.server;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.graphics.Path;
import android.util.Log;
import android.view.accessibility.AccessibilityEvent;

/**
 * 无障碍控制服务（免Root触控执行器）
 * 系统级别的 AccessibilityService，可调用 dispatchGesture 执行手势。
 * 用户需在「设置 → 无障碍」中手动开启本服务。
 */
public class ControlAccessibilityService extends AccessibilityService {

    private static final String TAG = "CtrlA11yService";

    // 单例引用，供 SocketServer 调用
    private static volatile ControlAccessibilityService sInstance;

    public static ControlAccessibilityService getInstance() {
        return sInstance;
    }

    // ── 生命周期 ─────────────────────────────────────────────

    @Override
    public void onServiceConnected() {
        super.onServiceConnected();
        sInstance = this;
        Log.i(TAG, "无障碍服务已连接");
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        // 本服务不需要监听无障碍事件，仅执行手势
    }

    @Override
    public void onInterrupt() {
        Log.w(TAG, "无障碍服务被中断");
    }

    @Override
    public void onDestroy() {
        super.onDestroy();
        sInstance = null;
        Log.i(TAG, "无障碍服务已销毁");
    }

    // ── 触控动作 ─────────────────────────────────────────────

    /**
     * 模拟单次点击
     *
     * @param x 手机实际坐标 x（像素）
     * @param y 手机实际坐标 y（像素）
     */
    public void dispatchTap(int x, int y) {
        Path path = new Path();
        path.moveTo(x, y);

        GestureDescription gesture = new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(
                        path, 0L, 80L))   // 按下80ms后松开
                .build();

        dispatchGesture(gesture, new GestureResultCallback() {
            @Override
            public void onCompleted(GestureDescription d) {
                Log.d(TAG, "Tap 完成: (" + x + "," + y + ")");
            }
            @Override
            public void onCancelled(GestureDescription d) {
                Log.w(TAG, "Tap 取消");
            }
        }, null);
    }

    /**
     * 模拟滑动（翻页等）
     *
     * @param x1,y1   起点坐标
     * @param x2,y2   终点坐标
     * @param durationMs 滑动耗时（毫秒）
     */
    public void dispatchSwipe(int x1, int y1, int x2, int y2, int durationMs) {
        Path path = new Path();
        path.moveTo(x1, y1);
        path.lineTo(x2, y2);

        GestureDescription gesture = new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(
                        path, 0L, durationMs))
                .build();

        dispatchGesture(gesture, new GestureResultCallback() {
            @Override
            public void onCompleted(GestureDescription d) {
                Log.d(TAG, "Swipe 完成: (" + x1 + "," + y1
                        + ")→(" + x2 + "," + y2 + ")");
            }
            @Override
            public void onCancelled(GestureDescription d) {
                Log.w(TAG, "Swipe 取消");
            }
        }, null);
    }
}
