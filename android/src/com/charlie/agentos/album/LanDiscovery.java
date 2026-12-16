package com.charlie.agentos.album;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.wifi.WifiManager;
import android.util.Log;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * Zero-config LAN Mac discovery + VPN-safe physical Wi-Fi HTTP connector.
 * 1. Broadcasts UDP 48793 AGENTOS_ALBUM_DISCOVER so any home router finds Mac automatically.
 * 2. Binds private LAN HTTP traffic directly to physical Wi-Fi (bypasses Clash/VPN TUN).
 */
public final class LanDiscovery {
    public static final int DISCOVERY_UDP_PORT = 48793;
    public static volatile boolean lastReachable = false;
    public static volatile String activeUrl = "";
    public static volatile String activeHost = "";
    public static volatile String activeArchiveRoot = "";
    public static volatile String lastError = "";

    private LanDiscovery() {}

    public static boolean isPrivateHost(String host) {
        if (host == null) return false;
        String h = host.trim().toLowerCase(Locale.US);
        if (h.equals("localhost") || h.startsWith("127.") || h.startsWith("10.") || h.startsWith("192.168.")) {
            return true;
        }
        String[] parts = h.split("\\.");
        if (parts.length == 4) {
            try {
                int a = Integer.parseInt(parts[0]);
                int b = Integer.parseInt(parts[1]);
                if (a == 172 && b >= 16 && b <= 31) return true;
                if (a == 100 && b >= 64 && b <= 127) return true;
            } catch (NumberFormatException ignored) {}
        }
        return false;
    }

    public static boolean isOnWifi(Context ctx) {
        try {
            ConnectivityManager cm = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return false;
            Network active = cm.getActiveNetwork();
            if (active != null) {
                NetworkCapabilities caps = cm.getNetworkCapabilities(active);
                if (caps != null && caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) return true;
            }
            Network[] all = cm.getAllNetworks();
            if (all != null) {
                for (Network n : all) {
                    if (n == null) continue;
                    NetworkCapabilities c = cm.getNetworkCapabilities(n);
                    if (c != null && c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) return true;
                }
            }
        } catch (Throwable e) {
            Log.w("LanDiscovery", "isOnWifi check failed: " + e.getMessage());
        }
        return false;
    }

    private static Network findPhysicalWifi(Context ctx) {
        if (ctx == null) return null;
        try {
            ConnectivityManager cm = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return null;
            Network[] all = cm.getAllNetworks();
            if (all != null) {
                for (Network n : all) {
                    if (n == null) continue;
                    NetworkCapabilities c = cm.getNetworkCapabilities(n);
                    if (c != null && c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                            && !c.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) {
                        return n;
                    }
                }
            }
        } catch (Throwable e) {
            Log.w("LanDiscovery", "findPhysicalWifi failed: " + e.getMessage());
        }
        return null;
    }

    public static HttpURLConnection openConnection(Context ctx, String urlStr) throws Exception {
        URL u = new URL(urlStr);
        String host = u.getHost();
        if (isPrivateHost(host)) {
            Network wifi = findPhysicalWifi(ctx);
            if (wifi != null) {
                try {
                    return (HttpURLConnection) wifi.openConnection(u, Proxy.NO_PROXY);
                } catch (Throwable e) {
                    Log.w("LanDiscovery", "Bound Wi-Fi socket fallback to NO_PROXY: " + e.getMessage());
                }
            }
            return (HttpURLConnection) u.openConnection(Proxy.NO_PROXY);
        }
        return (HttpURLConnection) u.openConnection();
    }

    public static JSONObject probeHealth(Context ctx, String baseUrl, int timeoutMs) {
        if (baseUrl == null || baseUrl.trim().isEmpty()) return null;
        HttpURLConnection conn = null;
        try {
            conn = openConnection(ctx, baseUrl.replaceAll("/+$", "") + "/health");
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(timeoutMs);
            conn.setReadTimeout(timeoutMs);
            int code = conn.getResponseCode();
            if (code >= 200 && code < 300) {
                String raw = readStream(conn.getInputStream(), 16384);
                JSONObject j = new JSONObject(raw);
                if ("agentos-album-mac".equals(j.optString("service"))) {
                    return j;
                }
            }
        } catch (Throwable e) {
            lastError = e.getMessage() != null ? e.getMessage() : e.getClass().getSimpleName();
        } finally {
            if (conn != null) conn.disconnect();
        }
        return null;
    }

    public static String discoverViaUdp(Context ctx) {
        WifiManager.MulticastLock lock = null;
        DatagramSocket sock = null;
        try {
            WifiManager wm = (WifiManager) ctx.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            if (wm != null) {
                lock = wm.createMulticastLock("agentos_album_udp");
                lock.setReferenceCounted(false);
                lock.acquire();
            }
            sock = new DatagramSocket();
            sock.setBroadcast(true);
            sock.setSoTimeout(1600);
            byte[] payload = "AGENTOS_ALBUM_DISCOVER".getBytes(StandardCharsets.UTF_8);
            DatagramPacket req = new DatagramPacket(
                    payload,
                    payload.length,
                    InetAddress.getByName("255.255.255.255"),
                    DISCOVERY_UDP_PORT
            );
            sock.send(req);
            byte[] buf = new byte[1024];
            DatagramPacket resp = new DatagramPacket(buf, buf.length);
            sock.receive(resp);
            String txt = new String(resp.getData(), 0, resp.getLength(), StandardCharsets.UTF_8).trim();
            JSONObject obj = new JSONObject(txt);
            if ("agentos-album-mac".equals(obj.optString("service"))) {
                String url = obj.optString("url", "");
                if (!url.isEmpty()) return url;
                String ip = obj.optString("ip", resp.getAddress().getHostAddress());
                int port = obj.optInt("port", 8793);
                return "http://" + ip + ":" + port;
            }
        } catch (Throwable ignored) {
        } finally {
            if (sock != null) try { sock.close(); } catch (Throwable ignored) {}
            if (lock != null && lock.isHeld()) try { lock.release(); } catch (Throwable ignored) {}
        }
        return "";
    }

    public static String resolveReachableServer(Context ctx, boolean forceUdp) {
        Set<String> candidates = new LinkedHashSet<>();
        String saved = PrefsStore.getServerUrl(ctx);
        if (!saved.isEmpty()) candidates.add(saved);
        if (!activeUrl.isEmpty()) candidates.add(activeUrl);
        candidates.add(PrefsStore.DEFAULT_SERVER_URL);

        if (!forceUdp) {
            for (String cand : candidates) {
                JSONObject h = probeHealth(ctx, cand, 1400);
                if (h != null) {
                    applyHealthy(ctx, cand, h);
                    return cand;
                }
            }
        }

        // Try UDP LAN auto-discovery (handles new router subnets at hometown!)
        String udpUrl = discoverViaUdp(ctx);
        if (!udpUrl.isEmpty()) {
            JSONObject h = probeHealth(ctx, udpUrl, 2000);
            if (h != null) {
                applyHealthy(ctx, udpUrl, h);
                return udpUrl;
            }
        }

        // Final fallback through saved candidates if forceUdp was true
        if (forceUdp) {
            for (String cand : candidates) {
                JSONObject h = probeHealth(ctx, cand, 1600);
                if (h != null) {
                    applyHealthy(ctx, cand, h);
                    return cand;
                }
            }
        }

        lastReachable = false;
        if (lastError.isEmpty()) {
            lastError = "未搜到 Mac 电脑，请确认手机和 Mac 连在同一个 Wi-Fi";
        }
        return "";
    }

    private static void applyHealthy(Context ctx, String url, JSONObject h) {
        lastReachable = true;
        activeUrl = url;
        activeHost = h.optString("host", "Mac");
        activeArchiveRoot = h.optString("archiveRoot", "");
        lastError = "";
        PrefsStore.setServerUrl(ctx, url);
    }

    public static String readStream(InputStream is, int maxBytes) {
        if (is == null) return "";
        try {
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n;
            int total = 0;
            while ((n = is.read(buf)) != -1 && total < maxBytes) {
                baos.write(buf, 0, n);
                total += n;
            }
            return baos.toString("UTF-8");
        } catch (Throwable e) {
            return "";
        }
    }
}
