package com.charlie.agentos.album;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.provider.Settings;

import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.Locale;

/**
 * Persists phone identity, Mac connection settings, and weekly Wi-Fi auto-sync schedule.
 */
public final class PrefsStore {
    private static final String PREF_FILE = "agentos_album_prefs";
    public static final String DEFAULT_SERVER_URL = "http://192.168.1.100:8793";
    public static final String DEFAULT_TOKEN = BuildConfigToken.FAMILY_TOKEN;
    public static final int DEFAULT_WEEKLY_DAY = Calendar.SUNDAY; // 1=Sun, 2=Mon .. 7=Sat

    private PrefsStore() {}

    private static SharedPreferences prefs(Context ctx) {
        if (ctx == null) {
            throw new IllegalArgumentException("Context must not be null when reading PrefsStore");
        }
        return ctx.getApplicationContext().getSharedPreferences(PREF_FILE, Context.MODE_PRIVATE);
    }

    public static String getDeviceModel() {
        String manufacturer = Build.MANUFACTURER != null ? Build.MANUFACTURER.trim() : "";
        String model = Build.MODEL != null ? Build.MODEL.trim() : "Android";
        if (!manufacturer.isEmpty() && !model.toLowerCase(Locale.US).startsWith(manufacturer.toLowerCase(Locale.US))) {
            return (manufacturer + " " + model).trim();
        }
        return model;
    }

    public static String getDeviceId(Context ctx) {
        String saved = prefs(ctx).getString("device_id", "");
        if (saved != null && !saved.isEmpty()) return saved;
        String androidId = Settings.Secure.getString(ctx.getContentResolver(), Settings.Secure.ANDROID_ID);
        if (androidId == null || androidId.trim().isEmpty()) {
            androidId = "dev_" + Long.toHexString(System.currentTimeMillis());
        }
        String sanitized = androidId.replaceAll("[^a-zA-Z0-9_-]", "");
        if (sanitized.length() > 16) sanitized = sanitized.substring(0, 16);
        prefs(ctx).edit().putString("device_id", sanitized).apply();
        return sanitized;
    }

    public static String getDeviceLabel(Context ctx) {
        String saved = prefs(ctx).getString("device_label", "");
        return (saved == null || saved.trim().isEmpty()) ? getDeviceModel() : saved.trim();
    }

    public static void setDeviceLabel(Context ctx, String label) {
        String clean = label != null ? label.trim() : "";
        if (clean.length() > 32) clean = clean.substring(0, 32);
        prefs(ctx).edit().putString("device_label", clean).apply();
    }

    public static String getServerUrl(Context ctx) {
        String saved = prefs(ctx).getString("server_url", DEFAULT_SERVER_URL);
        return (saved == null || saved.trim().isEmpty()) ? DEFAULT_SERVER_URL : normalizeUrl(saved);
    }

    public static void setServerUrl(Context ctx, String url) {
        String normalized = normalizeUrl(url);
        if (normalized.isEmpty()) {
            throw new IllegalArgumentException("Invalid server URL: empty after normalization");
        }
        prefs(ctx).edit().putString("server_url", normalized).apply();
    }

    public static String getToken(Context ctx) {
        String saved = prefs(ctx).getString("token", DEFAULT_TOKEN);
        return (saved == null || saved.trim().isEmpty()) ? DEFAULT_TOKEN : saved.trim();
    }

    public static void setToken(Context ctx, String token) {
        prefs(ctx).edit().putString("token", token != null ? token.trim() : "").apply();
    }

    public static boolean isAutoSyncEnabled(Context ctx) {
        return prefs(ctx).getBoolean("auto_sync", true);
    }

    public static void setAutoSyncEnabled(Context ctx, boolean enabled) {
        prefs(ctx).edit().putBoolean("auto_sync", enabled).apply();
    }

    public static int getWeeklySyncDay(Context ctx) {
        int day = prefs(ctx).getInt("weekly_sync_day", DEFAULT_WEEKLY_DAY);
        return (day >= Calendar.SUNDAY && day <= Calendar.SATURDAY) ? day : DEFAULT_WEEKLY_DAY;
    }

    public static void setWeeklySyncDay(Context ctx, int calendarDayOfWeek) {
        if (calendarDayOfWeek < Calendar.SUNDAY || calendarDayOfWeek > Calendar.SATURDAY) {
            throw new IllegalArgumentException("weeklySyncDay must be Calendar.SUNDAY(1)..Calendar.SATURDAY(7), got: " + calendarDayOfWeek);
        }
        prefs(ctx).edit().putInt("weekly_sync_day", calendarDayOfWeek).apply();
    }

    public static String getLastWeeklySyncedKey(Context ctx) {
        return prefs(ctx).getString("last_weekly_synced_key", "");
    }

    public static void markWeeklySyncDoneForCurrentWeek(Context ctx) {
        prefs(ctx).edit().putString("last_weekly_synced_key", currentIsoWeekKey()).apply();
    }

    public static String currentIsoWeekKey() {
        Calendar cal = Calendar.getInstance();
        return cal.get(Calendar.YEAR) + "-W" + cal.get(Calendar.WEEK_OF_YEAR);
    }

    public static boolean isWeeklySyncDueToday(Context ctx) {
        if (!isAutoSyncEnabled(ctx)) return false;
        int today = Calendar.getInstance().get(Calendar.DAY_OF_WEEK);
        if (today != getWeeklySyncDay(ctx)) return false;
        return !currentIsoWeekKey().equals(getLastWeeklySyncedKey(ctx));
    }

    public static String weekdayLabelZh(int calendarDayOfWeek) {
        switch (calendarDayOfWeek) {
            case Calendar.MONDAY: return "每周一";
            case Calendar.TUESDAY: return "每周二";
            case Calendar.WEDNESDAY: return "每周三";
            case Calendar.THURSDAY: return "每周四";
            case Calendar.FRIDAY: return "每周五";
            case Calendar.SATURDAY: return "每周六";
            case Calendar.SUNDAY:
            default: return "每周日";
        }
    }

    public static boolean isIncludeAllFolders(Context ctx) {
        return prefs(ctx).getBoolean("include_all_folders", true);
    }

    public static void setIncludeAllFolders(Context ctx, boolean enabled) {
        prefs(ctx).edit().putBoolean("include_all_folders", enabled).apply();
    }

    public static String normalizeUrl(String raw) {
        if (raw == null) return "";
        String cleaned = raw.trim().replaceAll("/+$", "");
        if (cleaned.isEmpty()) return "";
        if (!cleaned.startsWith("http://") && !cleaned.startsWith("https://")) {
            cleaned = "http://" + cleaned;
        }
        return cleaned;
    }

    public static String nowStr() {
        return new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(new Date());
    }

    public static JSONObject toJson(Context ctx) {
        JSONObject out = new JSONObject();
        try {
            int syncDay = getWeeklySyncDay(ctx);
            out.put("deviceId", getDeviceId(ctx));
            out.put("deviceModel", getDeviceModel());
            out.put("deviceLabel", getDeviceLabel(ctx));
            out.put("serverUrl", getServerUrl(ctx));
            out.put("token", getToken(ctx));
            out.put("autoSync", isAutoSyncEnabled(ctx));
            out.put("weeklySyncDay", syncDay);
            out.put("weeklySyncDayLabel", weekdayLabelZh(syncDay));
            out.put("lastWeeklySyncedKey", getLastWeeklySyncedKey(ctx));
            out.put("includeAllFolders", isIncludeAllFolders(ctx));
        } catch (Throwable e) {
            throw new IllegalStateException("Failed to serialize PrefsStore JSON: " + e.getMessage(), e);
        }
        return out;
    }
}
