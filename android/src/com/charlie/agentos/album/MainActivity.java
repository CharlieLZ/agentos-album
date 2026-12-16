package com.charlie.agentos.album;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private static final int REQ_PERMS = 2026;
    private WebView webView;
    private final ExecutorService ioExec = Executors.newCachedThreadPool();

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        webView = new WebView(this);
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setAllowFileAccess(true);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        ws.setMediaPlaybackRequiresUserGesture(false);

        webView.setWebViewClient(new WebViewClient());
        webView.setWebChromeClient(new WebChromeClient());
        webView.addJavascriptInterface(new AlbumJsBridge(), "AgentOSAlbum");

        setContentView(webView);
        webView.loadUrl("file:///android_asset/www/index.html");

        requestNeededPermissions();
        if (PrefsStore.isAutoSyncEnabled(this)) {
            AlbumSyncService.ensureRunning(this);
        }

        // Auto-discover Mac on launch; only auto-sync if today is the scheduled weekly Wi-Fi sync day
        ioExec.execute(() -> {
            String url = LanDiscovery.resolveReachableServer(this, false);
            if (!url.isEmpty()
                    && PhotoSyncEngine.hasPhotoPermission(this)
                    && PrefsStore.isWeeklySyncDueToday(this)
                    && LanDiscovery.isOnWifi(this)) {
                PhotoSyncEngine.triggerSync(this, false);
            }
        });
    }

    private void requestNeededPermissions() {
        List<String> req = new ArrayList<>();
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission(Manifest.permission.READ_MEDIA_IMAGES) != PackageManager.PERMISSION_GRANTED) {
                req.add(Manifest.permission.READ_MEDIA_IMAGES);
            }
            if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                req.add(Manifest.permission.POST_NOTIFICATIONS);
            }
        } else {
            if (checkSelfPermission(Manifest.permission.READ_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED) {
                req.add(Manifest.permission.READ_EXTERNAL_STORAGE);
            }
        }
        if (Build.VERSION.SDK_INT >= 29 && checkSelfPermission(Manifest.permission.ACCESS_MEDIA_LOCATION) != PackageManager.PERMISSION_GRANTED) {
            req.add(Manifest.permission.ACCESS_MEDIA_LOCATION);
        }
        if (!req.isEmpty()) {
            requestPermissions(req.toArray(new String[0]), REQ_PERMS);
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_PERMS && PhotoSyncEngine.hasPhotoPermission(this)) {
            if (PrefsStore.isAutoSyncEnabled(this)) {
                AlbumSyncService.ensureRunning(this);
            }
            evalJs("window.onNativeRefresh && window.onNativeRefresh();");
        }
    }

    private void evalJs(final String script) {
        runOnUiThread(() -> {
            if (webView != null) {
                webView.evaluateJavascript(script, null);
            }
        });
    }

    private String httpCall(String method, String path, String jsonBody, int readTimeoutMs) {
        HttpURLConnection conn = null;
        try {
            String base = LanDiscovery.resolveReachableServer(this, false);
            if (base.isEmpty()) {
                return "{\"ok\":false,\"error\":\"未连接到 Mac 电脑，请确认手机与 Mac 在同一 Wi-Fi\"}";
            }
            conn = LanDiscovery.openConnection(this, base + path);
            conn.setRequestMethod(method);
            conn.setConnectTimeout(5000);
            conn.setReadTimeout(readTimeoutMs);
            conn.setRequestProperty("Authorization", "Bearer " + PrefsStore.getToken(this));
            if (jsonBody != null) {
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                byte[] b = jsonBody.getBytes(StandardCharsets.UTF_8);
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(b);
                }
            }
            int code = conn.getResponseCode();
            InputStream is = code < 400 ? conn.getInputStream() : conn.getErrorStream();
            String raw = LanDiscovery.readStream(is, 512 * 1024);
            if (raw.isEmpty()) {
                return "{\"ok\":false,\"error\":\"HTTP " + code + "\"}";
            }
            return raw;
        } catch (Throwable e) {
            String msg = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
            return "{\"ok\":false,\"error\":" + JSONObject.quote(msg) + "}";
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private final class AlbumJsBridge {
        @JavascriptInterface
        public String getLocalState() {
            return PhotoSyncEngine.getStatusJson(MainActivity.this).toString();
        }

        @JavascriptInterface
        public void requestPermissionsNow() {
            runOnUiThread(MainActivity.this::requestNeededPermissions);
        }

        @JavascriptInterface
        public void saveConfig(String label, String serverUrl, String token, boolean autoSync, boolean includeAll, int weeklySyncDay) {
            PrefsStore.setDeviceLabel(MainActivity.this, label);
            if (serverUrl != null && !serverUrl.trim().isEmpty()) {
                PrefsStore.setServerUrl(MainActivity.this, serverUrl);
            }
            if (token != null && !token.trim().isEmpty()) {
                PrefsStore.setToken(MainActivity.this, token);
            }
            PrefsStore.setAutoSyncEnabled(MainActivity.this, autoSync);
            PrefsStore.setIncludeAllFolders(MainActivity.this, includeAll);
            if (weeklySyncDay >= 1 && weeklySyncDay <= 7) {
                PrefsStore.setWeeklySyncDay(MainActivity.this, weeklySyncDay);
            }
            if (autoSync) {
                AlbumSyncService.ensureRunning(MainActivity.this);
            } else {
                AlbumSyncService.stopService(MainActivity.this);
            }
            ioExec.execute(() -> {
                String url = LanDiscovery.resolveReachableServer(MainActivity.this, false);
                if (!url.isEmpty()) {
                    PhotoSyncEngine.registerDeviceOnServer(MainActivity.this, url);
                }
                evalJs("window.onNativeRefresh && window.onNativeRefresh();");
            });
        }

        @JavascriptInterface
        public void discoverMacAsync(final String cbName) {
            ioExec.execute(() -> {
                String url = LanDiscovery.resolveReachableServer(MainActivity.this, true);
                JSONObject o = new JSONObject();
                try {
                    o.put("ok", !url.isEmpty());
                    o.put("url", url);
                    o.put("host", LanDiscovery.activeHost);
                    o.put("archiveRoot", LanDiscovery.activeArchiveRoot);
                    o.put("error", LanDiscovery.lastError);
                } catch (Throwable ignored) {}
                evalJs("window[" + JSONObject.quote(cbName) + "] && window[" + JSONObject.quote(cbName) + "](" + o.toString() + ");");
            });
        }

        @JavascriptInterface
        public void startSync() {
            PhotoSyncEngine.triggerSync(MainActivity.this, true);
        }

        @JavascriptInterface
        public void stopSync() {
            PhotoSyncEngine.requestStop();
        }

        @JavascriptInterface
        public void resetLocalLedger() {
            PhotoSyncEngine.clearLocalLedger(MainActivity.this);
            evalJs("window.onNativeRefresh && window.onNativeRefresh();");
        }

        @JavascriptInterface
        public void fetchMacStatusAsync(final String cbName) {
            ioExec.execute(() -> {
                String raw = httpCall("GET", "/api/status", null, 12000);
                evalJs("window[" + JSONObject.quote(cbName) + "] && window[" + JSONObject.quote(cbName) + "](" + raw + ");");
            });
        }

        @JavascriptInterface
        public void fetchChatHistoryAsync(final String cbName) {
            ioExec.execute(() -> {
                String raw = httpCall("GET", "/api/chat/history", null, 10000);
                evalJs("window[" + JSONObject.quote(cbName) + "] && window[" + JSONObject.quote(cbName) + "](" + raw + ");");
            });
        }

        @JavascriptInterface
        public void sendAgiChatAsync(final String message, final String cbName) {
            ioExec.execute(() -> {
                JSONObject req = new JSONObject();
                try { req.put("message", message); } catch (Throwable ignored) {}
                String raw = httpCall("POST", "/api/chat", req.toString(), 180000);
                evalJs("window[" + JSONObject.quote(cbName) + "] && window[" + JSONObject.quote(cbName) + "](" + raw + ");");
            });
        }

        @JavascriptInterface
        public void triggerVisionScanAsync(final String cbName) {
            ioExec.execute(() -> {
                String raw = httpCall("POST", "/api/vision/scan", "{\"limit\":80}", 120000);
                evalJs("window[" + JSONObject.quote(cbName) + "] && window[" + JSONObject.quote(cbName) + "](" + raw + ");");
            });
        }

        @JavascriptInterface
        public void downloadCreationAsync(final String relFile, final String filename, final String kind, final boolean openAfter, final String cbName) {
            ioExec.execute(() -> {
                JSONObject res = PhotoSyncEngine.downloadAndSaveCreation(MainActivity.this, relFile, filename, kind, openAfter);
                evalJs("window[" + JSONObject.quote(cbName) + "] && window[" + JSONObject.quote(cbName) + "](" + res.toString() + ");");
            });
        }
    }

    @Override
    protected void onDestroy() {
        ioExec.shutdownNow();
        super.onDestroy();
    }
}
