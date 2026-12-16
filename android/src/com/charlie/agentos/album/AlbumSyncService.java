package com.charlie.agentos.album;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;

import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * Weekly Wi-Fi auto-sync keeper (Android 15 safe specialUse foreground service).
 * Runs once per week on the user-selected weekday whenever connected to home Wi-Fi;
 * first-time and ad-hoc syncs are always available via the manual sync button.
 */
public class AlbumSyncService extends Service {
    private static final String CHANNEL_ID = "agentos_album_sync_channel";
    private static final int NOTIF_ID = 8793;
    private ScheduledExecutorService weeklyCheckScheduler;

    public static void ensureRunning(Context ctx) {
        if (!PrefsStore.isAutoSyncEnabled(ctx)) return;
        Intent serviceIntent = new Intent(ctx.getApplicationContext(), AlbumSyncService.class);
        if (Build.VERSION.SDK_INT >= 26) {
            ctx.getApplicationContext().startForegroundService(serviceIntent);
        } else {
            ctx.getApplicationContext().startService(serviceIntent);
        }
    }

    public static void stopService(Context ctx) {
        ctx.getApplicationContext().stopService(new Intent(ctx.getApplicationContext(), AlbumSyncService.class));
    }

    @Override
    public void onCreate() {
        super.onCreate();
        createChannel();
        String dayLabel = PrefsStore.weekdayLabelZh(PrefsStore.getWeeklySyncDay(this));
        Notification notif = buildNotification(dayLabel + "连 Wi-Fi 自动同步（首次可手动点同步）");
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTIF_ID, notif);
        }
        weeklyCheckScheduler = Executors.newSingleThreadScheduledExecutor();
        // Lightweight check every 15 minutes; only actually syncs on the chosen weekly weekday on Wi-Fi
        weeklyCheckScheduler.scheduleWithFixedDelay(this::checkWeeklyScheduleAndSync, 15, 900, TimeUnit.SECONDS);
    }

    private void checkWeeklyScheduleAndSync() {
        if (!PrefsStore.isAutoSyncEnabled(this)) {
            stopSelf();
            return;
        }
        if (PrefsStore.isWeeklySyncDueToday(this)
                && LanDiscovery.isOnWifi(this)
                && PhotoSyncEngine.hasPhotoPermission(this)) {
            PhotoSyncEngine.triggerSync(this, false);
        }
        refreshNotification();
    }

    private void refreshNotification() {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (nm == null) return;
        String dayLabel = PrefsStore.weekdayLabelZh(PrefsStore.getWeeklySyncDay(this));
        String summary = PhotoSyncEngine.syncing
                ? PhotoSyncEngine.statusMessage
                : (dayLabel + "连 Wi-Fi 自动同步 · 已归档 " + PhotoSyncEngine.ledgerCount + " 张");
        nm.notify(NOTIF_ID, buildNotification(summary));
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel ch = new NotificationChannel(
                    CHANNEL_ID,
                    "AgentOS相册每周自动同步",
                    NotificationManager.IMPORTANCE_LOW
            );
            ch.setDescription("每周选定一天连上家里 Wi-Fi 自动把手机相册同步到本地电脑");
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm != null) nm.createNotificationChannel(ch);
        }
    }

    private Notification buildNotification(String text) {
        Intent open = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(
                this, 0, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );
        Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
        return builder.setContentTitle("AgentOS相册 · 家庭同步")
                .setContentText(text)
                .setSmallIcon(R.drawable.ic_notif_album)
                .setContentIntent(pi)
                .setOngoing(true)
                .build();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        if (weeklyCheckScheduler != null) weeklyCheckScheduler.shutdownNow();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
