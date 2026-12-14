package com.lisanly.keyboard;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.Editable;
import android.text.TextWatcher;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.InputMethodInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

/** Opens from the app icon: turn the keyboard on, pick it, try it, and settings. */
public class SetupActivity extends Activity {

    private static final int ACCENT = 0xFF1D3F8F;
    private TextView status;
    private Button enableBtn, pickBtn;
    private EditText box;
    private Typeface kanz;
    private float dp;
    private LinearLayout updateBanner;
    private TextView updateText;
    private UpdateCheck.Release pendingRelease;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        dp = getResources().getDisplayMetrics().density;
        kanz = Typeface.createFromAsset(getAssets(), "fonts/kanz-al-lulu.ttf");
        getWindow().setStatusBarColor(ACCENT);
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
            != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[] { android.Manifest.permission.POST_NOTIFICATIONS }, 1);
        }

        // test builds only: point the keyboard at a test server (used by the screenshot script)
        if (BuildConfig.DEBUG && getIntent().hasExtra("api")) {
            Prefs.get(this).edit().putString("api", getIntent().getStringExtra("api")).commit();
        }

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        int p = (int) (20 * dp);
        col.setPadding(p, p, p, p);

        TextView title = text("Lisanly Keyboard", 26, true);
        title.setTextColor(ACCENT);
        col.addView(title);
        col.addView(text("Type Lisan al-Dawat on your phone with the same keys as your laptop.", 15, false));

        updateBanner = new LinearLayout(this);
        updateBanner.setOrientation(LinearLayout.VERTICAL);
        updateBanner.setVisibility(View.GONE);
        int bp = (int) (14 * dp);
        updateBanner.setPadding(bp, bp, bp, bp);
        GradientDrawable bannerBg = new GradientDrawable();
        bannerBg.setColor(0xFFEEF4FB);
        bannerBg.setCornerRadius(10 * dp);
        updateBanner.setBackground(bannerBg);
        updateText = text("", 14, true);
        updateText.setTextColor(ACCENT);
        updateText.setPadding(0, 0, 0, (int) (8 * dp));
        updateBanner.addView(updateText);
        updateBanner.addView(button("Download update", v -> { if (pendingRelease != null) UpdateCheck.openDownload(this, pendingRelease); }));
        LinearLayout.LayoutParams bannerLp = new LinearLayout.LayoutParams(-1, -2);
        bannerLp.topMargin = (int) (14 * dp);
        col.addView(updateBanner, bannerLp);

        status = text("", 14, true);
        status.setPadding(0, (int) (14 * dp), 0, (int) (6 * dp));
        col.addView(status);

        enableBtn = button("1. Turn on Lisanly keyboard", v -> startActivity(new Intent(Settings.ACTION_INPUT_METHOD_SETTINGS)));
        col.addView(enableBtn);
        pickBtn = button("2. Switch to Lisanly", v -> {
            InputMethodManager imm = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
            imm.showInputMethodPicker();
        });
        col.addView(pickBtn);

        final String err = LisanlyApp.read(this);
        if (err != null) {
            TextView e = text("The keyboard had a problem. Please send a screenshot of this to the Lisanly team:\n\n" + err, 12, false);
            e.setTextColor(0xFFB3261E);
            e.setTextIsSelectable(true);
            col.addView(e);
            col.addView(button("Clear this message", v -> { LisanlyApp.clear(this); recreate(); }));
        }

        col.addView(heading("Try it"));
        box = new EditText(this);
        box.setTypeface(kanz);
        box.setTextSize(TypedValue.COMPLEX_UNIT_SP, 26);
        box.setHint("Type here");
        box.setMinLines(3);
        box.setGravity(Gravity.TOP | Gravity.START);
        box.setTextDirection(View.TEXT_DIRECTION_ANY_RTL);
        // text pasted from old Kanz documents (ثث for پ) is turned into real letters
        box.addTextChangedListener(new TextWatcher() {
            boolean busy;
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) {}
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) {}
            @Override public void afterTextChanged(Editable e) {
                if (busy || e.length() < 2 || e.length() > 5000) return;
                // only convert pastes (many letters at once); live typing is handled by the keyboard
                if (Math.abs(e.length() - lastLen) < 3) { lastLen = e.length(); return; }
                String fixed = Kanz.convert(e.toString());
                if (!fixed.equals(e.toString())) { busy = true; e.replace(0, e.length(), fixed); busy = false; }
                lastLen = e.length();
            }
        });
        col.addView(box, new LinearLayout.LayoutParams(-1, -2));

        col.addView(heading("Lisan letters"));
        col.addView(text("Type them like on your laptop with the Kanz fonts, or hold the key:", 14, false));
        // letter, how to type it (Kanz way), laptop keys, note
        String[][] rows = {
            {"پ", "ث ث", "E E", ""}, {"چ", "ح ح", "P P", ""}, {"گ", "ك ك", "; ;", ""}, {"ٹ", "ض ض", "Q Q", ""},
            {"ے", "س س", "S S", "end of word"}, {"ں", "ط ط", "' '", "end of word"},
            {"ڈ", "د ٌ", "] then Shift R", ""}, {"ڑ", "ر ٌ", "V then Shift R", ""},
            {"ھ", "ه", "hold I", ""}, {"اْ", "ا ْ", "H then Shift X", ""},
            {"چهے", "؛", "Shift P", ""}, {"ﷺ", "ص ع", "after a name", ""}, {"ؑ", "ع م", "after a name", ""},
            {"ؓ", "رض", "after a name", ""}, {"(ط ع)", "ط ع", "after a name", ""},
        };
        for (String[] r : rows) col.addView(letterRow(r[0], r[1], r[2], r[3]));

        col.addView(heading("Settings"));
        col.addView(toggle("Kanz double keys (ث ث = پ)", "kanz", true));
        col.addView(toggle("Word suggestions and spelling help (sends only the word you are typing)", "online", true));
        col.addView(toggle("Red underline on wrong words in the app you type in", "underline", true));
        col.addView(toggle("Preview line in Kanz al-Lulu above the keys (tap a red word to fix it)", "preview", true));
        col.addView(toggle("Show laptop letters on keys", "laptop_letters", true));
        col.addView(toggle("Vibrate on key press", "vibrate", true));
        TextView note = text("Passwords, numbers and private (incognito) typing are never sent.", 13, false);
        note.setTextColor(0xFF6B7280);
        col.addView(note);

        ScrollView sv = new ScrollView(this);
        sv.setBackgroundColor(0xFFF6F7FA);
        sv.addView(col);
        setContentView(sv);

        if (getIntent().getBooleanExtra("focus", false)) {
            box.requestFocus();
            box.postDelayed(() -> {
                InputMethodManager imm = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
                imm.showSoftInput(box, InputMethodManager.SHOW_IMPLICIT);
            }, 400);
        }
    }

    private int lastLen;

    @Override
    protected void onResume() {
        super.onResume();
        updateStatus();
        UpdateCheck.check(Prefs.api(this), BuildConfig.VERSION_CODE, true, r -> {
            pendingRelease = r;
            if (r == null) { updateBanner.setVisibility(View.GONE); return; }
            updateText.setText("Update available: version " + r.versionName + (r.notes.isEmpty() ? "" : " — " + r.notes));
            updateBanner.setVisibility(View.VISIBLE);
        });
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) updateStatus(); // the keyboard picker closed
    }

    private void updateStatus() {
        InputMethodManager imm = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        boolean enabled = false;
        for (InputMethodInfo i : imm.getEnabledInputMethodList()) if (i.getPackageName().equals(getPackageName())) enabled = true;
        String cur = Settings.Secure.getString(getContentResolver(), Settings.Secure.DEFAULT_INPUT_METHOD);
        boolean current = cur != null && cur.startsWith(getPackageName() + "/");
        if (current) { status.setText("✓ Lisanly is your keyboard. Try it below."); status.setTextColor(0xFF15803D); }
        else if (enabled) { status.setText("Step 2: switch to Lisanly."); status.setTextColor(ACCENT); }
        else { status.setText("Step 1: turn on the Lisanly keyboard."); status.setTextColor(ACCENT); }
        enableBtn.setAlpha(enabled ? 0.5f : 1f);
        pickBtn.setAlpha(current ? 0.5f : 1f);
    }

    private TextView text(String s, int sp, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(0xFF1F2937);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(0, (int) (4 * dp), 0, (int) (4 * dp));
        return t;
    }

    private TextView heading(String s) {
        TextView t = text(s, 18, true);
        t.setPadding(0, (int) (22 * dp), 0, (int) (6 * dp));
        return t;
    }

    private Button button(String s, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(s);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(ACCENT);
        bg.setCornerRadius(10 * dp);
        b.setBackground(bg);
        b.setOnClickListener(l);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, (int) (52 * dp));
        lp.topMargin = (int) (8 * dp);
        b.setLayoutParams(lp);
        return b;
    }

    private View letterRow(String letter, String kanzWay, String keys, String note) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setLayoutDirection(View.LAYOUT_DIRECTION_LTR);
        row.addView(cell(letter, kanz, 30, ACCENT), new LinearLayout.LayoutParams((int) (56 * dp), -2));
        row.addView(cell(kanzWay, kanz, 24, 0xFF1F2937), new LinearLayout.LayoutParams((int) (80 * dp), -2));
        TextView k = cell(keys + (note.isEmpty() ? "" : "  (" + note + ")"), Typeface.DEFAULT, 14, 0xFF4B5563);
        k.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        k.setTextDirection(View.TEXT_DIRECTION_LTR);
        row.addView(k, new LinearLayout.LayoutParams(0, -2, 1));
        return row;
    }

    private TextView cell(String s, Typeface tf, int sp, int color) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTypeface(tf);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        t.setGravity(Gravity.CENTER);
        return t;
    }

    private View toggle(String label, final String key, boolean def) {
        Switch s = new Switch(this);
        s.setText(label);
        s.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        s.setChecked(Prefs.get(this).getBoolean(key, def));
        s.setPadding(0, (int) (10 * dp), 0, (int) (10 * dp));
        s.setOnCheckedChangeListener((CompoundButton b, boolean on) -> Prefs.get(this).edit().putBoolean(key, on).apply());
        return s;
    }
}
