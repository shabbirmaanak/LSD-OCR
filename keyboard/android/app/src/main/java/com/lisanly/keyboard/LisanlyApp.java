package com.lisanly.keyboard;

import android.app.Application;
import android.content.Context;
import android.os.Build;

import java.io.File;
import java.io.FileOutputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;

/** Keeps the last crash in a small file so the Lisanly app can show it (no data leaves the phone). */
public class LisanlyApp extends Application {

    @Override
    public void onCreate() {
        super.onCreate();
        final Thread.UncaughtExceptionHandler prev = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((t, e) -> {
            record(this, e);
            if (prev != null) prev.uncaughtException(t, e);
        });
    }

    static File file(Context c) {
        Context d = Build.VERSION.SDK_INT >= 24 ? c.createDeviceProtectedStorageContext() : c;
        return new File(d.getFilesDir(), "last-error.txt");
    }

    static void record(Context c, Throwable e) {
        try {
            StringWriter sw = new StringWriter();
            e.printStackTrace(new PrintWriter(sw));
            String s = "Lisanly " + BuildConfig.VERSION_NAME + " on " + Build.MANUFACTURER + " " + Build.MODEL
                + ", Android " + Build.VERSION.RELEASE + " (SDK " + Build.VERSION.SDK_INT + ")\n" + sw;
            try (FileOutputStream o = new FileOutputStream(file(c))) { o.write(s.getBytes(StandardCharsets.UTF_8)); }
        } catch (Throwable ignored) {
        }
    }

    static String read(Context c) {
        try {
            File f = file(c);
            if (!f.exists()) return null;
            return new String(java.nio.file.Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8);
        } catch (Throwable e) {
            return null;
        }
    }

    static void clear(Context c) { file(c).delete(); }
}
