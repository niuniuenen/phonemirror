package com.mirror.server;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.widget.Button;
import android.widget.TextView;
import android.widget.Toast;

public class MainActivity extends Activity {

    private static final int REQ_MEDIA_PROJECTION = 1001;
    private MediaProjectionManager projectionManager;
    private TextView tvStatus;
    private Button btnStart, btnAccessibility;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        tvStatus       = findViewById(R.id.tv_status);
        btnStart       = findViewById(R.id.btn_start);
        btnAccessibility = findViewById(R.id.btn_accessibility);

        projectionManager = (MediaProjectionManager)
                getSystemService(MEDIA_PROJECTION_SERVICE);

        btnAccessibility.setOnClickListener(v -> openAccessibilitySettings());

        btnStart.setOnClickListener(v -> {
            if (!isAccessibilityEnabled()) {
                showAccessibilityDialog();
                return;
            }
            // 申请屏幕录制权限
            startActivityForResult(
                    projectionManager.createScreenCaptureIntent(),
                    REQ_MEDIA_PROJECTION);
        });

        updateAccessibilityBtn();
    }

    @Override
    protected void onResume() {
        super.onResume();
        updateAccessibilityBtn();
    }

    private void updateAccessibilityBtn() {
        boolean ok = isAccessibilityEnabled();
        btnAccessibility.setText(ok ? "✓ 无障碍服务已开启" : "① 开启无障碍服务");
        btnAccessibility.setEnabled(!ok);
        btnStart.setEnabled(ok);
    }

    private boolean isAccessibilityEnabled() {
        try {
            int state = Settings.Secure.getInt(getContentResolver(),
                    Settings.Secure.ACCESSIBILITY_ENABLED);
            if (state != 1) return false;

            String services = Settings.Secure.getString(getContentResolver(),
                    Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
            if (services == null) return false;
            return services.contains(getPackageName() + "/"
                    + ControlAccessibilityService.class.getName());
        } catch (Exception e) {
            return false;
        }
    }

    private void openAccessibilitySettings() {
        startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));
    }

    private void showAccessibilityDialog() {
        new AlertDialog.Builder(this)
                .setTitle("需要无障碍权限")
                .setMessage("请在无障碍设置中找到\"手机投屏\"并开启，这是免Root模拟触控的必要权限。")
                .setPositiveButton("去设置", (d, w) -> openAccessibilitySettings())
                .setNegativeButton("取消", null)
                .show();
    }

    @Override
    protected void onActivityResult(int req, int result, Intent data) {
        if (req == REQ_MEDIA_PROJECTION) {
            if (result == RESULT_OK && data != null) {
                // 传入 MediaProjection 结果并启动前台服务
                Intent svc = new Intent(this, MirrorForegroundService.class);
                svc.putExtra(MirrorForegroundService.EXTRA_RESULT_CODE, result);
                svc.putExtra(MirrorForegroundService.EXTRA_RESULT_DATA, data);
                startForegroundService(svc);

                String ip = getLocalIpAddress();
                tvStatus.setText("✓ 投屏服务已启动\n等待电脑连接...\n\n手机当前IP: " + ip + "\n监听端口: 8888");
                btnStart.setText("服务运行中...");
                btnStart.setEnabled(false);
                Toast.makeText(this, "服务启动成功", Toast.LENGTH_SHORT).show();
            } else {
                Toast.makeText(this, "屏幕录制权限被拒绝", Toast.LENGTH_SHORT).show();
            }
        }
    }

    private String getLocalIpAddress() {
        try {
            java.util.List<java.net.NetworkInterface> interfaces = java.util.Collections.list(java.net.NetworkInterface.getNetworkInterfaces());
            String fallbackIp = "192.168.43.1";
            for (java.net.NetworkInterface intf : interfaces) {
                java.util.List<java.net.InetAddress> addrs = java.util.Collections.list(intf.getInetAddresses());
                for (java.net.InetAddress addr : addrs) {
                    if (!addr.isLoopbackAddress()) {
                        String sAddr = addr.getHostAddress();
                        boolean isIPv4 = sAddr.indexOf(':') < 0;
                        if (isIPv4) {
                            if (intf.getName().contains("wlan") || intf.getName().contains("ap") || intf.getName().contains("swlan")) {
                                return sAddr;
                            }
                            fallbackIp = sAddr;
                        }
                    }
                }
            }
            return fallbackIp;
        } catch (Exception ex) {
            return "192.168.43.1 (默认)";
        }
    }
}
