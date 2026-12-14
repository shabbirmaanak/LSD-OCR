package com.lisanly.keyboard;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Checks tools.iqrapedia.in for a newer keyboard release than the one installed, since a
 * sideloaded app cannot update itself silently: the best we can do is ask, then hand the
 * download to the browser so Android's own "install unknown app" approval still applies.
 */
final class UpdateCheck {

    static final String CHANNEL_ID = "lisanly_update";

    static final class Release {
        final int versionCode; final String versionName, url, notes;
        Release(int versionCode, String versionName, String url, String notes) {
            this.versionCode = versionCode; this.versionName = versionName; this.url = url; this.notes = notes;
        }
    }

    /** r is null when already up to date, offline, or checked too recently. */
    interface Callback { void onRelease(Release r); }

    private static final ExecutorService pool = Executors.newSingleThreadExecutor();
    private static final Handler main = new Handler(Looper.getMainLooper());
    private static volatile long lastCheck = 0;
    private static final long MIN_INTERVAL = 6 * 60 * 60 * 1000; // don't ask the server more than every 6 hours

    static void check(final String base, final int currentVersionCode, final boolean force, final Callback cb) {
        long now = System.currentTimeMillis();
        if (!force && now - lastCheck < MIN_INTERVAL) { cb.onRelease(null); return; }
        lastCheck = now;
        pool.execute(() -> {
            Release r = fetch(base);
            main.post(() -> cb.onRelease(r != null && r.versionCode > currentVersionCode ? r : null));
        });
    }

    private static Release fetch(String base) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(base + "/static/downloads/lisanly-keyboard-version.json").openConnection();
            c.setConnectTimeout(4000);
            c.setReadTimeout(5000);
            if (c.getResponseCode() != 200) return null;
            StringBuilder sb = new StringBuilder();
            try (BufferedReader r = new BufferedReader(new InputStreamReader(c.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = r.readLine()) != null) sb.append(line);
            }
            JSONObject j = new JSONObject(sb.toString());
            return new Release(j.getInt("versionCode"), j.optString("versionName", ""), j.getString("url"), j.optString("notes", ""));
        } catch (Exception e) {
            return null; // offline, or the server has no release info yet
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /** Posts a system notification for this release, once per versionCode, if the user has allowed notifications. */
    static void notifyIfNew(Context c, Release r) {
        if (r.versionCode <= Prefs.notifiedVersion(c)) return;
        if (Build.VERSION.SDK_INT >= 33 && c.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
            != android.content.pm.PackageManager.PERMISSION_GRANTED) return;
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;
        if (Build.VERSION.SDK_INT >= 26 && nm.getNotificationChannel(CHANNEL_ID) == null) {
            NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "Keyboard updates", NotificationManager.IMPORTANCE_DEFAULT);
            ch.setDescription("Tells you when a new Lisanly keyboard version is ready to install.");
            nm.createNotificationChannel(ch);
        }
        Intent view = new Intent(Intent.ACTION_VIEW, Uri.parse(r.url));
        PendingIntent pi = PendingIntent.getActivity(c, 0, view, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(c, CHANNEL_ID) : new Notification.Builder(c);
        b.setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setContentTitle("Lisanly keyboard update available")
            .setContentText("Version " + r.versionName + " is ready. Tap to download and install.")
            .setContentIntent(pi)
            .setAutoCancel(true);
        nm.notify(1, b.build());
        Prefs.setNotifiedVersion(c, r.versionCode);
    }

    /** Opens the download in the browser; Android then asks to install it, same as any sideloaded app. */
    static void openDownload(Context c, Release r) {
        c.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(r.url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }

    private UpdateCheck() {}
}
