package com.mirror.server;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.graphics.Point;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.IBinder;
import android.util.DisplayMetrics;
import android.view.WindowManager;

import androidx.core.app.NotificationCompat;

public class MirrorForegroundService extends Service {

    public static final String EXTRA_RESULT_CODE = "result_code";
    public static final String EXTRA_RESULT_DATA = "result_data";

    private static final String CHANNEL_ID   = "mirror_channel";
    private static final int    NOTIF_ID     = 1001;

    private MediaProjection            mediaProjection;
    private ScreenProjectionManager    screenMgr;
    private SocketServer               socketServer;

    @Override
    public void onCreate() {
        super.onCreate();
        createNotificationChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        int resultCode = intent.getIntExtra(EXTRA_RESULT_CODE, -1);
        Intent resultData = intent.getParcelableExtra(EXTRA_RESULT_DATA);

        // 1. 立即进入前台（Android 14 规范：必须在 getMediaProjection 之前调用 startForeground）
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.Q) {
            startForeground(NOTIF_ID, buildNotification(), android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        } else {
            startForeground(NOTIF_ID, buildNotification());
        }

        // 2. 获取 MediaProjection
        MediaProjectionManager mgr = (MediaProjectionManager)
                getSystemService(MEDIA_PROJECTION_SERVICE);
        mediaProjection = mgr.getMediaProjection(resultCode, resultData);

        // 3. 注册回调（Android 14 单应用共享必须注册，否则可能导致安全异常或闪退）
        mediaProjection.registerCallback(new MediaProjection.Callback() {
            @Override
            public void onStop() {
                super.onStop();
                // 当用户在系统界面主动停止共享，或者共享的应用关闭时，停止服务
                stopSelf();
            }
        }, null);

        // 获取屏幕参数
        WindowManager wm = (WindowManager) getSystemService(WINDOW_SERVICE);
        DisplayMetrics dm = new DisplayMetrics();
        wm.getDefaultDisplay().getRealMetrics(dm);
        int screenW    = dm.widthPixels;
        int screenH    = dm.heightPixels;
        int screenDpi  = dm.densityDpi;

        // 初始化 Socket 服务（先于 ScreenMgr，以便帧回调时直接推送）
        socketServer = new SocketServer(screenW, screenH);
        socketServer.start();

        // 初始化屏幕采集（采集到新帧 → 交给 SocketServer 推送）
        screenMgr = new ScreenProjectionManager(
                mediaProjection, screenW, screenH, screenDpi,
                jpegData -> socketServer.pushFrame(jpegData));
        screenMgr.start();

        return START_NOT_STICKY;   // MediaProjection 必须有用户授权数据，不能由系统自动无参重启
    }

    @Override
    public void onDestroy() {
        if (screenMgr != null) screenMgr.stop();
        if (socketServer != null) socketServer.stop();
        if (mediaProjection != null) mediaProjection.stop();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    // ── 通知 ────────────────────────────────────────────────

    private void createNotificationChannel() {
        NotificationChannel ch = new NotificationChannel(
                CHANNEL_ID, "投屏服务", NotificationManager.IMPORTANCE_LOW);
        ch.setDescription("保持投屏服务在后台运行");
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(ch);
    }

    private Notification buildNotification() {
        Intent openApp = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, openApp,
                PendingIntent.FLAG_IMMUTABLE);

        return new NotificationCompat.Builder(this, CHANNEL_ID)
                .setContentTitle("手机投屏运行中")
                .setContentText("等待电脑连接 192.168.43.1:8888")
                .setSmallIcon(android.R.drawable.ic_menu_share)
                .setContentIntent(pi)
                .setOngoing(true)
                .build();
    }
}
