package com.lisanly.keyboard;

import android.content.Context;
import android.content.SharedPreferences;

/** Keyboard settings, changed from the Lisanly Keyboard app. */
final class Prefs {
    static final String DEFAULT_API = "https://tools.iqrapedia.in";

    static SharedPreferences get(Context c) { return c.getSharedPreferences("lisanly", Context.MODE_PRIVATE); }

    static boolean kanz(Context c) { return get(c).getBoolean("kanz", true); }
    static boolean online(Context c) { return get(c).getBoolean("online", true); }
    static boolean laptopLetters(Context c) { return get(c).getBoolean("laptop_letters", true); }
    static boolean underline(Context c) { return get(c).getBoolean("underline", true); }
    static boolean preview(Context c) { return get(c).getBoolean("preview", true); }
    static boolean vibrate(Context c) { return get(c).getBoolean("vibrate", true); }
    static String api(Context c) { return get(c).getString("api", DEFAULT_API); }
    static boolean english(Context c) { return get(c).getBoolean("english", false); }

    // the newest versionCode we have already told the user about, so the update notification fires once per release
    static int notifiedVersion(Context c) { return get(c).getInt("notified_version", 0); }
    static void setNotifiedVersion(Context c, int v) { get(c).edit().putInt("notified_version", v).apply(); }

    private Prefs() {}
}
