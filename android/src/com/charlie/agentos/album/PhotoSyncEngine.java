package com.charlie.agentos.album;

import android.Manifest;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;

import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Full-phone photo scanner & incremental LAN sync engine.
 * Uploads all phone photos directly to Mac fixed archive folder grouped by <DeviceLabel>__<DeviceModel>.
 */
public final class PhotoSyncEngine {
    private static final ExecutorService EXEC = Executors.newSingleThreadExecutor();
    private static final AtomicBoolean RUNNING = new AtomicBoolean(false);
    private static final AtomicBoolean CANCEL_REQ = new AtomicBoolean(false);
    private static final Object LEDGER_LOCK = new Object();

    public static volatile boolean syncing = false;
    public static volatile int scannedTotal = 0;
    public static volatile int syncedThisRun = 0;
    public static volatile int skippedCount = 0;
    public static volatile int pendingRemaining = 0;
    public static volatile int ledgerCount = 0;
    public static volatile String currentFileName = "";
    public static volatile String lastSyncAt = "";
    public static volatile String statusMessage = "等待连接家里 Wi-Fi，打开即自动同步到电脑";
    public static volatile String lastError = "";

    private PhotoSyncEngine() {}

    public static boolean hasPhotoPermission(Context ctx) {
        if (Build.VERSION.SDK_INT >= 33) {
            return ctx.checkSelfPermission(Manifest.permission.READ_MEDIA_IMAGES) == PackageManager.PERMISSION_GRANTED;
        }
        return ctx.checkSelfPermission(Manifest.permission.READ_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED;
    }

    public static void requestStop() {
        CANCEL_REQ.set(true);
    }

    public static void triggerSync(final Context ctx, final boolean userInitiated) {
        if (!hasPhotoPermission(ctx)) {
            statusMessage = "请先点击「授权相册权限」，允许读取手机照片";
            lastError = "未授予相册权限";
            return;
        }
        if (!RUNNING.compareAndSet(false, true)) {
            if (userInitiated) {
                statusMessage = "正在同步中（本轮已传 " + syncedThisRun + " 张）…";
            }
            return;
        }
        CANCEL_REQ.set(false);
        syncing = true;
        lastError = "";
        statusMessage = "正在局域网寻找你的 Mac 电脑…";
        final Context appCtx = ctx.getApplicationContext();
        EXEC.execute(() -> {
            try {
                runSyncInternal(appCtx, userInitiated);
            } catch (Throwable e) {
                lastError = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
                statusMessage = "同步暂停：" + lastError;
            } finally {
                syncing = false;
                RUNNING.set(false);
            }
        });
    }

    public static JSONObject getStatusJson(Context ctx) {
        JSONObject out = new JSONObject();
        try {
            if (ledgerCount == 0) {
                ledgerCount = loadLedger(ctx).length();
            }
            out.put("syncing", syncing);
            out.put("hasPermission", hasPhotoPermission(ctx));
            out.put("onWifi", LanDiscovery.isOnWifi(ctx));
            out.put("macReachable", LanDiscovery.lastReachable);
            out.put("activeUrl", LanDiscovery.activeUrl.isEmpty() ? PrefsStore.getServerUrl(ctx) : LanDiscovery.activeUrl);
            out.put("macHost", LanDiscovery.activeHost);
            out.put("archiveRoot", LanDiscovery.activeArchiveRoot);
            out.put("scannedTotal", scannedTotal);
            out.put("syncedThisRun", syncedThisRun);
            out.put("skippedCount", skippedCount);
            out.put("pendingRemaining", pendingRemaining);
            out.put("ledgerCount", ledgerCount);
            out.put("currentFileName", currentFileName);
            out.put("lastSyncAt", lastSyncAt);
            out.put("statusMessage", statusMessage);
            out.put("lastError", lastError);
            out.put("prefs", PrefsStore.toJson(ctx));
        } catch (Throwable ignored) {}
        return out;
    }

    private static void runSyncInternal(Context ctx, boolean userInitiated) {
        if (!LanDiscovery.isOnWifi(ctx) && !userInitiated) {
            statusMessage = "等待连接 Wi-Fi 后自动同步（不消耗手机流量）";
            return;
        }

        String baseUrl = LanDiscovery.resolveReachableServer(ctx, userInitiated);
        if (baseUrl.isEmpty()) {
            lastError = LanDiscovery.lastError;
            statusMessage = "未连上 Mac 电脑：请确认手机与 Mac 在同一 Wi-Fi 且电脑端已开启";
            return;
        }

        // Register/update phone tag & model first
        registerDeviceOnServer(ctx, baseUrl);

        statusMessage = "正在扫描手机全部相册照片…";
        List<PhotoItem> all = scanAllPhotos(ctx, PrefsStore.isIncludeAllFolders(ctx));
        scannedTotal = all.size();
        syncedThisRun = 0;
        skippedCount = 0;

        JSONObject ledger = loadLedger(ctx);
        List<PhotoItem> todo = new ArrayList<>();
        for (PhotoItem p : all) {
            if (ledger.has(p.sig)) {
                skippedCount++;
            } else {
                todo.add(p);
            }
        }
        pendingRemaining = todo.size();

        if (todo.isEmpty()) {
            lastSyncAt = PrefsStore.nowStr();
            PrefsStore.markWeeklySyncDoneForCurrentWeek(ctx);
            statusMessage = "全部 " + scannedTotal + " 张照片已同步至 Mac 电脑！";
            return;
        }

        int batchLimit = userInitiated ? todo.size() : Math.min(todo.size(), 300);
        int uploaded = 0;
        int failedStreak = 0;

        for (int i = 0; i < batchLimit; i++) {
            if (CANCEL_REQ.get()) {
                statusMessage = "已手动暂停，本轮已同步 " + uploaded + " 张（下次继续断点续传）";
                break;
            }
            if (!LanDiscovery.isOnWifi(ctx) && !userInitiated) {
                statusMessage = "Wi-Fi 已断开，已安全同步 " + uploaded + " 张，重连后自动继续";
                break;
            }
            PhotoItem item = todo.get(i);
            currentFileName = item.name;
            statusMessage = "正在同步到电脑：" + (uploaded + 1) + " / " + batchLimit + "（剩余 " + pendingRemaining + " 张）";
            boolean ok = uploadOnePhoto(ctx, baseUrl, item);
            if (ok) {
                failedStreak = 0;
                uploaded++;
                syncedThisRun = uploaded;
                pendingRemaining = Math.max(0, pendingRemaining - 1);
                try {
                    ledger.put(item.sig, item.name);
                } catch (Throwable ignored) {}
                if (uploaded % 8 == 0) {
                    saveLedger(ctx, ledger);
                }
            } else {
                failedStreak++;
                if (failedStreak >= 3) {
                    lastError = "连续传输失败，请检查 Wi-Fi 连接";
                    statusMessage = "连接中断，已同步 " + uploaded + " 张，恢复网络后自动续传";
                    break;
                }
            }
        }

        saveLedger(ctx, ledger);
        currentFileName = "";
        lastSyncAt = PrefsStore.nowStr();
        if (lastError.isEmpty() && !CANCEL_REQ.get()) {
            if (pendingRemaining == 0) {
                PrefsStore.markWeeklySyncDoneForCurrentWeek(ctx);
            }
            statusMessage = pendingRemaining > 0
                    ? "本轮已同步 " + uploaded + " 张（剩余 " + pendingRemaining + " 张可点按钮继续或下轮续传）"
                    : "全部 " + scannedTotal + " 张照片已完整归档到 Mac！";
        }
    }

    public static boolean registerDeviceOnServer(Context ctx, String baseUrl) {
        HttpURLConnection conn = null;
        try {
            conn = LanDiscovery.openConnection(ctx, baseUrl + "/api/device/register");
            conn.setRequestMethod("POST");
            conn.setDoOutput(true);
            conn.setConnectTimeout(4000);
            conn.setReadTimeout(6000);
            conn.setRequestProperty("Authorization", "Bearer " + PrefsStore.getToken(ctx));
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            JSONObject body = new JSONObject();
            body.put("deviceId", PrefsStore.getDeviceId(ctx));
            body.put("deviceLabel", PrefsStore.getDeviceLabel(ctx));
            body.put("deviceModel", PrefsStore.getDeviceModel());
            byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
            try (OutputStream os = conn.getOutputStream()) {
                os.write(bytes);
            }
            int code = conn.getResponseCode();
            return code >= 200 && code < 300;
        } catch (Throwable ignored) {
            return false;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static final class PhotoItem {
        final Uri uri;
        final String name;
        final String relPath;
        final long size;
        final long takenMs;
        final String sig;

        PhotoItem(Uri uri, String name, String relPath, long size, long takenMs) {
            this.uri = uri;
            this.name = name;
            this.relPath = relPath;
            this.size = size;
            this.takenMs = takenMs;
            this.sig = relPath + "/" + name + "#" + size + "#" + (takenMs / 1000L);
        }
    }

    private static List<PhotoItem> scanAllPhotos(Context ctx, boolean includeAllFolders) {
        List<PhotoItem> out = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        try {
            ContentResolver cr = ctx.getContentResolver();
            Uri uri = MediaStore.Images.Media.EXTERNAL_CONTENT_URI;
            List<String> cols = new ArrayList<>();
            cols.add(MediaStore.Images.Media._ID);
            cols.add(MediaStore.Images.Media.DISPLAY_NAME);
            cols.add(MediaStore.Images.Media.SIZE);
            cols.add(MediaStore.Images.Media.DATE_TAKEN);
            cols.add(MediaStore.Images.Media.DATE_MODIFIED);
            if (Build.VERSION.SDK_INT >= 29) {
                cols.add(MediaStore.Images.Media.RELATIVE_PATH);
            } else {
                cols.add(MediaStore.Images.Media.DATA);
            }
            try (Cursor cur = cr.query(uri, cols.toArray(new String[0]), null, null, MediaStore.Images.Media.DATE_MODIFIED + " DESC")) {
                if (cur != null) {
                    int iId = cur.getColumnIndex(MediaStore.Images.Media._ID);
                    int iName = cur.getColumnIndex(MediaStore.Images.Media.DISPLAY_NAME);
                    int iSize = cur.getColumnIndex(MediaStore.Images.Media.SIZE);
                    int iTaken = cur.getColumnIndex(MediaStore.Images.Media.DATE_TAKEN);
                    int iMod = cur.getColumnIndex(MediaStore.Images.Media.DATE_MODIFIED);
                    int iRel = Build.VERSION.SDK_INT >= 29
                            ? cur.getColumnIndex(MediaStore.Images.Media.RELATIVE_PATH)
                            : cur.getColumnIndex(MediaStore.Images.Media.DATA);
                    while (cur.moveToNext()) {
                        long id = iId >= 0 ? cur.getLong(iId) : -1L;
                        String name = iName >= 0 ? cur.getString(iName) : "";
                        long size = iSize >= 0 ? cur.getLong(iSize) : 0L;
                        if (id < 0 || name == null || name.isEmpty() || size < 4096 || size > 55L * 1024 * 1024) {
                            continue;
                        }
                        String low = name.toLowerCase(Locale.US);
                        if (!(low.endsWith(".jpg") || low.endsWith(".jpeg") || low.endsWith(".png")
                                || low.endsWith(".webp") || low.endsWith(".heic") || low.endsWith(".heif"))) {
                            continue;
                        }
                        String rel = (iRel >= 0 && cur.getString(iRel) != null) ? cur.getString(iRel) : "";
                        String lowRel = rel.toLowerCase(Locale.US);
                        if (lowRel.contains("/.thumbnails") || lowRel.contains("/cache/") || lowRel.contains("android/data/")) {
                            continue;
                        }
                        if (!includeAllFolders) {
                            if (lowRel.contains("screenshot") || lowRel.contains("截屏") || lowRel.contains("weixin") || lowRel.contains("wechat")) {
                                continue;
                            }
                        }
                        long taken = iTaken >= 0 ? cur.getLong(iTaken) : 0L;
                        if (taken <= 0 && iMod >= 0) taken = cur.getLong(iMod) * 1000L;
                        Uri itemUri = Uri.withAppendedPath(uri, String.valueOf(id));
                        PhotoItem p = new PhotoItem(itemUri, name, rel, size, taken);
                        if (seen.add(p.sig)) {
                            out.add(p);
                        }
                    }
                }
            }
        } catch (Throwable ignored) {}
        return out;
    }

    private static boolean uploadOnePhoto(Context ctx, String baseUrl, PhotoItem item) {
        HttpURLConnection conn = null;
        try {
            byte[] payload = readPhotoBytes(ctx, item);
            if (payload == null || payload.length < 1024) return false;

            conn = LanDiscovery.openConnection(ctx, baseUrl + "/api/photos/upload");
            conn.setRequestMethod("POST");
            conn.setDoOutput(true);
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(60000);
            conn.setFixedLengthStreamingMode(payload.length);
            conn.setRequestProperty("Authorization", "Bearer " + PrefsStore.getToken(ctx));
            conn.setRequestProperty("Content-Type", "application/octet-stream");
            conn.setRequestProperty("X-Photo-Name", URLEncoder.encode(item.name, "UTF-8"));
            conn.setRequestProperty("X-Photo-Relpath", URLEncoder.encode(item.relPath, "UTF-8"));
            conn.setRequestProperty("X-Photo-Taken-Ms", String.valueOf(item.takenMs));
            conn.setRequestProperty("X-Device-Id", URLEncoder.encode(PrefsStore.getDeviceId(ctx), "UTF-8"));
            conn.setRequestProperty("X-Device-Label", URLEncoder.encode(PrefsStore.getDeviceLabel(ctx), "UTF-8"));
            conn.setRequestProperty("X-Device-Model", URLEncoder.encode(PrefsStore.getDeviceModel(), "UTF-8"));

            try (OutputStream os = conn.getOutputStream()) {
                os.write(payload);
                os.flush();
            }
            int code = conn.getResponseCode();
            if (code == 401) {
                lastError = "配对口令错误";
                return false;
            }
            return code >= 200 && code < 300;
        } catch (Throwable e) {
            lastError = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
            return false;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static byte[] readPhotoBytes(Context ctx, PhotoItem item) {
        try (InputStream is = ctx.getContentResolver().openInputStream(item.uri)) {
            if (is == null) return null;
            ByteArrayOutputStream baos = new ByteArrayOutputStream((int) Math.min(Math.max(item.size, 8192), 4 * 1024 * 1024));
            byte[] buf = new byte[32768];
            int n;
            while ((n = is.read(buf)) != -1) {
                baos.write(buf, 0, n);
            }
            return baos.toByteArray();
        } catch (Throwable e) {
            return null;
        }
    }

    public static JSONObject downloadAndSaveCreation(Context ctx, String relFile, String filename, String kind, boolean openAfter) {
        JSONObject res = new JSONObject();
        HttpURLConnection conn = null;
        try {
            String baseUrl = LanDiscovery.resolveReachableServer(ctx, false);
            if (baseUrl.isEmpty()) {
                res.put("ok", false);
                res.put("error", "未连接到 Mac 电脑，请确认在同一 Wi-Fi");
                return res;
            }
            String urlStr = baseUrl + "/api/file?rel=" + URLEncoder.encode(relFile, "UTF-8");
            conn = LanDiscovery.openConnection(ctx, urlStr);
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(90000);
            conn.setRequestProperty("Authorization", "Bearer " + PrefsStore.getToken(ctx));
            int code = conn.getResponseCode();
            if (code < 200 || code >= 300) {
                res.put("ok", false);
                res.put("error", "下载失败 HTTP " + code);
                return res;
            }
            ByteArrayOutputStream baos = new ByteArrayOutputStream(256 * 1024);
            try (InputStream is = new BufferedInputStream(conn.getInputStream())) {
                byte[] buf = new byte[32768];
                int n;
                while ((n = is.read(buf)) != -1) {
                    baos.write(buf, 0, n);
                }
            }
            byte[] data = baos.toByteArray();
            String mime = "application/octet-stream";
            if ("pdf".equals(kind)) mime = "application/pdf";
            else if ("image".equals(kind)) mime = "image/png";
            else if ("video".equals(kind)) mime = "video/mp4";
            else if ("html".equals(kind)) mime = "text/html";

            Uri savedUri = saveOutputToDevice(ctx, filename, mime, kind, data);
            if (openAfter && savedUri != null) {
                Intent view = new Intent(Intent.ACTION_VIEW);
                view.setDataAndType(savedUri, mime);
                view.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(Intent.createChooser(view, "打开 AgentOS 相册成品"));
            }
            res.put("ok", true);
            res.put("savedLocation", "image".equals(kind) ? "手机相册 Pictures/AgentOS相册/" + filename : "手机下载 Downloads/AgentOS相册/" + filename);
            return res;
        } catch (Throwable e) {
            try {
                res.put("ok", false);
                res.put("error", e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName());
            } catch (Throwable ignored) {}
            return res;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static Uri saveOutputToDevice(Context ctx, String filename, String mime, String kind, byte[] data) throws Exception {
        String safeName = (filename == null || filename.trim().isEmpty()) ? ("album_" + System.currentTimeMillis()) : filename.trim();
        if (Build.VERSION.SDK_INT >= 29) {
            ContentResolver cr = ctx.getContentResolver();
            ContentValues cv = new ContentValues();
            Uri collection;
            if ("image".equals(kind)) {
                collection = MediaStore.Images.Media.EXTERNAL_CONTENT_URI;
                cv.put(MediaStore.Images.Media.DISPLAY_NAME, safeName);
                cv.put(MediaStore.Images.Media.MIME_TYPE, mime);
                cv.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/AgentOS相册");
                cv.put(MediaStore.Images.Media.IS_PENDING, 1);
            } else if ("video".equals(kind)) {
                collection = MediaStore.Video.Media.EXTERNAL_CONTENT_URI;
                cv.put(MediaStore.Video.Media.DISPLAY_NAME, safeName);
                cv.put(MediaStore.Video.Media.MIME_TYPE, mime);
                cv.put(MediaStore.Video.Media.RELATIVE_PATH, Environment.DIRECTORY_MOVIES + "/AgentOS相册");
                cv.put(MediaStore.Video.Media.IS_PENDING, 1);
            } else {
                collection = MediaStore.Downloads.EXTERNAL_CONTENT_URI;
                cv.put(MediaStore.Downloads.DISPLAY_NAME, safeName);
                cv.put(MediaStore.Downloads.MIME_TYPE, mime);
                cv.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/AgentOS相册");
                cv.put(MediaStore.Downloads.IS_PENDING, 1);
            }
            Uri uri = cr.insert(collection, cv);
            if (uri == null) throw new IllegalStateException("无法写入手机存储");
            try (OutputStream os = cr.openOutputStream(uri)) {
                if (os == null) throw new IllegalStateException("无法打开输出流");
                os.write(data);
                os.flush();
            }
            ContentValues done = new ContentValues();
            done.put(MediaStore.MediaColumns.IS_PENDING, 0);
            cr.update(uri, done, null, null);
            return uri;
        } else {
            File base = Environment.getExternalStoragePublicDirectory(
                    "image".equals(kind) ? Environment.DIRECTORY_PICTURES : Environment.DIRECTORY_DOWNLOADS
            );
            File dir = new File(base, "AgentOS相册");
            if (!dir.exists()) dir.mkdirs();
            File f = new File(dir, safeName);
            try (FileOutputStream fos = new FileOutputStream(f)) {
                fos.write(data);
                fos.flush();
            }
            return Uri.fromFile(f);
        }
    }

    public static void clearLocalLedger(Context ctx) {
        synchronized (LEDGER_LOCK) {
            File f = ledgerFile(ctx);
            if (f.exists()) f.delete();
            ledgerCount = 0;
        }
    }

    private static File ledgerFile(Context ctx) {
        return new File(ctx.getFilesDir(), "agentos_album_ledger.json");
    }

    private static JSONObject loadLedger(Context ctx) {
        synchronized (LEDGER_LOCK) {
            File f = ledgerFile(ctx);
            if (!f.exists()) return new JSONObject();
            try (FileInputStream fis = new FileInputStream(f)) {
                ByteArrayOutputStream baos = new ByteArrayOutputStream();
                byte[] buf = new byte[8192];
                int n;
                while ((n = fis.read(buf)) != -1) baos.write(buf, 0, n);
                JSONObject obj = new JSONObject(baos.toString("UTF-8"));
                ledgerCount = obj.length();
                return obj;
            } catch (Throwable e) {
                return new JSONObject();
            }
        }
    }

    private static void saveLedger(Context ctx, JSONObject obj) {
        synchronized (LEDGER_LOCK) {
            try {
                File f = ledgerFile(ctx);
                File tmp = new File(f.getParentFile(), f.getName() + ".tmp");
                byte[] raw = obj.toString().getBytes(StandardCharsets.UTF_8);
                ledgerCount = obj.length();
                try (FileOutputStream fos = new FileOutputStream(tmp)) {
                    fos.write(raw);
                    fos.flush();
                }
                if (!tmp.renameTo(f)) {
                    try (FileOutputStream fos = new FileOutputStream(f)) {
                        fos.write(raw);
                    }
                    tmp.delete();
                }
            } catch (Throwable ignored) {}
        }
    }
}
