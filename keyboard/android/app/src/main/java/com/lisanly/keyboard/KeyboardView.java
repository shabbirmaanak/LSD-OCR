package com.lisanly.keyboard;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.text.Layout;
import android.text.StaticLayout;
import android.text.TextDirectionHeuristics;
import android.text.TextPaint;
import android.text.TextUtils;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.util.TypedValue;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Draws the keys and the suggestion strip, and turns touches into key presses. */
final class KeyboardView extends View {

    interface Listener {
        void onText(Layouts.Key key, String text);
        void onFunction(int type);
        void onSuggestion(int index);
        void onSpaceLongPress();
        void onPreviewTap(int offset);
    }

    private static final int BG = 0xFFE4E7ED, KEY = 0xFFFFFFFF, FN_KEY = 0xFFC7CDD8, PRESSED = 0xFFB9C3D6,
        TEXT = 0xFF15181E, MUTED = 0xFF7A8292, ACCENT = 0xFF1D3F8F, FIX = 0xFFB3261E, SHADOW = 0xFF9AA2B1;

    private final float dp;
    private final Typeface kanz;
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final RectF r = new RectF();

    private Listener listener;
    private Layouts.Layout layout;
    private boolean shift, capsLock, laptopLetters = true, vibrate = true;
    private String enterLabel = "⏎", langLabel = "EN", spaceLabel = "";
    private List<Suggest.Item> suggestions = Collections.emptyList();

    private float stripH, rowH, numRowH, gap, previewH, top;
    private boolean previewOn = true;
    private CharSequence preview = "";
    private final TextPaint previewPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private StaticLayout previewLayout;
    private final RectF[] slots = { new RectF(), new RectF(), new RectF() };
    private final int[] slotItem = { 1, 0, 2 }; // left, middle, right: best word in the middle

    // touch state
    private Layouts.Key down;
    private int downSlot = -1;
    private boolean longShown, repeated;
    private List<String> popup;
    private int popupSel;
    private float popupX, popupY, popupCell;
    private long lastShiftTap;
    private final Set<String> logged = new HashSet<>();

    KeyboardView(Context c, Typeface kanz) {
        super(c);
        this.kanz = kanz;
        dp = getResources().getDisplayMetrics().density;
        stripH = 46 * dp;
        numRowH = 44 * dp;
        rowH = 54 * dp;
        gap = 5 * dp;
        previewH = 40 * dp;
        top = previewH;
        text.setTextAlign(Paint.Align.CENTER);
        previewPaint.setTypeface(kanz);
        previewPaint.setColor(TEXT);
    }

    void setListener(Listener l) { listener = l; }

    private float sp(float v) { return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, v, getResources().getDisplayMetrics()); }

    void setLayout(Layouts.Layout l) {
        layout = l;
        shift = false;
        capsLock = false;
        placeKeys();
        requestLayout();
        invalidate();
    }

    Layouts.Layout getLayoutData() { return layout; }

    boolean isShifted() { return shift || capsLock; }

    void releaseOneShotShift() {
        if (shift && !capsLock) { shift = false; invalidate(); }
    }

    void setOptions(boolean laptopLetters, boolean vibrate) {
        this.laptopLetters = laptopLetters;
        this.vibrate = vibrate;
        invalidate();
    }

    void setLabels(String enter, String lang, String space) {
        enterLabel = enter;
        langLabel = lang;
        spaceLabel = space;
        invalidate();
    }

    /** The line above the suggestions: what you are writing, in Kanz al-Lulu (with the title shapes). */
    void setPreviewOn(boolean on) {
        if (on == previewOn) return;
        previewOn = on;
        top = on ? previewH : 0;
        placeKeys();
        requestLayout();
        invalidate();
    }

    void setPreview(CharSequence t) {
        preview = t == null ? "" : t;
        invalidate();
    }

    void setSuggestions(List<Suggest.Item> items) {
        suggestions = items == null ? Collections.<Suggest.Item>emptyList() : items;
        invalidate();
    }

    @Override
    protected void onMeasure(int wSpec, int hSpec) {
        int w = MeasureSpec.getSize(wSpec);
        // some phones measure the keyboard with no width given: use the screen width then
        if (MeasureSpec.getMode(wSpec) == MeasureSpec.UNSPECIFIED || w == 0) w = getResources().getDisplayMetrics().widthPixels;
        float h = top + stripH + gap;
        if (layout != null) {
            for (int i = 0; i < layout.rows.size(); i++) h += isNumberRow(i) ? numRowH : rowH;
        }
        h += 4 * dp;
        setMeasuredDimension(w, (int) h);
    }

    private boolean isNumberRow(int i) {
        return i == 0 && layout != null && !"symbols".equals(layout.name);
    }

    @Override
    protected void onSizeChanged(int w, int h, int ow, int oh) { placeKeys(); }

    private void placeKeys() {
        if (layout == null || getWidth() == 0) return;
        float W = getWidth(), pad = 3 * dp, max = 0;
        for (List<Layouts.Key> row : layout.rows) {
            if (hasSpace(row)) continue;
            float s = 0;
            for (Layouts.Key k : row) s += k.weight;
            max = Math.max(max, s);
        }
        float unit = (W - 2 * pad) / max;
        float y = top + stripH + gap;
        for (int i = 0; i < layout.rows.size(); i++) {
            List<Layouts.Key> row = layout.rows.get(i);
            float h = isNumberRow(i) ? numRowH : rowH, s = 0;
            for (Layouts.Key k : row) s += k.weight;
            float u = hasSpace(row) ? (W - 2 * pad) / s : unit;
            float x = pad + (W - 2 * pad - s * u) / 2;
            // Arabic rows read right to left: the first key of the row ("q") sits on the left like on a laptop
            for (Layouts.Key k : row) {
                k.x = x; k.y = y; k.w = k.weight * u; k.h = h;
                x += k.w;
            }
            y += h;
        }
        logged.clear();
    }

    private static boolean hasSpace(List<Layouts.Key> row) {
        for (Layouts.Key k : row) if (k.type == Layouts.SPACE) return true;
        return false;
    }

    private boolean isArabic(String s) {
        for (int i = 0; i < s.length(); i++) { char c = s.charAt(i); if (c >= 0x0600 && c <= 0x06FF) return true; }
        return false;
    }

    private void font(String s, float sp) {
        boolean ar = isArabic(s);
        text.setTypeface(ar ? kanz : Typeface.DEFAULT);
        text.setTextSize(sp(ar ? sp * 1.25f : sp));
    }

    private void drawCentered(Canvas c, String s, float cx, float cy) {
        Paint.FontMetrics fm = text.getFontMetrics();
        c.drawText(s, cx, cy - (fm.ascent + fm.descent) / 2, text);
    }

    @Override
    protected void onDraw(Canvas c) {
        c.drawColor(BG);
        if (layout == null) return;
        if (layout.rows.get(0).get(0).w == 0) placeKeys();
        drawPreviewLine(c);
        drawStrip(c);
        boolean sh = isShifted();
        float inset = 2.5f * dp, rad = 6 * dp;
        for (List<Layouts.Key> row : layout.rows) {
            for (Layouts.Key k : row) {
                boolean fn = k.type != Layouts.CHAR && k.type != Layouts.SPACE;
                r.set(k.x + inset, k.y + inset, k.x + k.w - inset, k.y + k.h - inset);
                RectF sr = new RectF(r);
                sr.offset(0, 1.2f * dp);
                fill.setColor(SHADOW);
                c.drawRoundRect(sr, rad, rad, fill);
                boolean active = k == down || (k.type == Layouts.SHIFT && sh);
                fill.setColor(active ? PRESSED : fn ? FN_KEY : KEY);
                if (k.type == Layouts.SHIFT && capsLock) fill.setColor(0xFF9FB2D9);
                c.drawRoundRect(r, rad, rad, fill);
                drawKeyLabel(c, k, sh);
            }
        }
        if (down != null && down.type == Layouts.CHAR && popup == null) drawPreview(c, down, sh);
        if (popup != null) drawPopup(c);
        logKeys();
    }

    private void drawKeyLabel(Canvas c, Layouts.Key k, boolean sh) {
        float cx = k.x + k.w / 2, cy = k.y + k.h / 2;
        text.setColor(TEXT);
        String label;
        switch (k.type) {
            case Layouts.ENTER: label = enterLabel; break;
            case Layouts.LANG: label = langLabel; break;
            case Layouts.SPACE: label = spaceLabel; break;
            case Layouts.CHAR:
                label = k.label(sh);
                if ("english".equals(layout.name) && sh && k.shiftOut != null) label = k.shiftOut;
                break;
            default: label = k.out;
        }
        if (label == null || label.isEmpty()) return;
        if (k.type == Layouts.CHAR) {
            boolean mark = label.length() == 1 && Character.getType(label.charAt(0)) == Character.NON_SPACING_MARK;
            if (mark) label = "◌" + label; // show harakat on a dotted circle
            font(label, k.h < 50 * dp ? 17 : 21);
            if (!isArabic(label)) text.setTextSize(sp(label.length() > 1 ? 15 : 20));
            drawCentered(c, label, cx, cy + 1 * dp);
            // laptop key (top left) and the Lisan letter you get by holding the key (top right)
            if (laptopLetters && k.id != null && "lisan".equals(layout.name) && Character.isLetter(k.id.charAt(0))) {
                text.setTypeface(Typeface.DEFAULT);
                text.setTextSize(sp(9));
                text.setColor(MUTED);
                c.drawText(k.id.toUpperCase(), k.x + 9 * dp, k.y + 14 * dp, text);
            }
            if (k.hint != null && !sh) {
                text.setTypeface(kanz);
                text.setTextSize(sp(13));
                text.setColor(ACCENT);
                c.drawText(k.hint, k.x + k.w - 10 * dp, k.y + 17 * dp, text);
            }
        } else {
            font(label, k.type == Layouts.SPACE ? 13 : 16);
            if (k.type == Layouts.SPACE) text.setColor(MUTED);
            if (k.type == Layouts.SHIFT && capsLock) label = "⇪";
            drawCentered(c, label, cx, cy);
        }
    }

    private void drawPreview(Canvas c, Layouts.Key k, boolean sh) {
        String label = k.label(sh);
        if ("english".equals(layout.name) && sh && k.shiftOut != null) label = k.shiftOut;
        float w = Math.max(k.w * 1.3f, 48 * dp), h = k.h * 1.25f;
        float x = Math.max(2 * dp, Math.min(getWidth() - w - 2 * dp, k.x + k.w / 2 - w / 2));
        float y = Math.max(0, k.y - h - 2 * dp);
        r.set(x, y, x + w, y + h);
        fill.setColor(0x33000000);
        c.drawRoundRect(new RectF(x, y + 2 * dp, x + w, y + h + 2 * dp), 10 * dp, 10 * dp, fill);
        fill.setColor(KEY);
        c.drawRoundRect(r, 10 * dp, 10 * dp, fill);
        if (label.length() == 1 && Character.getType(label.charAt(0)) == Character.NON_SPACING_MARK) label = "◌" + label;
        text.setColor(TEXT);
        font(label, 28);
        drawCentered(c, label, x + w / 2, y + h / 2);
    }

    private void drawPopup(Canvas c) {
        float h = rowH * 1.1f;
        r.set(popupX, popupY, popupX + popupCell * popup.size(), popupY + h);
        fill.setColor(0x44000000);
        c.drawRoundRect(new RectF(r.left, r.top + 3 * dp, r.right, r.bottom + 3 * dp), 10 * dp, 10 * dp, fill);
        fill.setColor(KEY);
        c.drawRoundRect(r, 10 * dp, 10 * dp, fill);
        for (int i = 0; i < popup.size(); i++) {
            float x = popupX + i * popupCell;
            if (i == popupSel) {
                fill.setColor(ACCENT);
                c.drawRoundRect(new RectF(x + 3 * dp, popupY + 3 * dp, x + popupCell - 3 * dp, popupY + h - 3 * dp), 8 * dp, 8 * dp, fill);
            }
            String s = popup.get(i);
            if (s.length() == 1 && Character.getType(s.charAt(0)) == Character.NON_SPACING_MARK) s = "◌" + s;
            text.setColor(i == popupSel ? 0xFFFFFFFF : TEXT);
            font(s, 24);
            drawCentered(c, s, x + popupCell / 2, popupY + h / 2);
        }
    }

    private void drawPreviewLine(Canvas c) {
        if (!previewOn) return;
        fill.setColor(0xFFF7F8FB);
        c.drawRect(0, 0, getWidth(), previewH, fill);
        fill.setColor(0xFFD5DAE3);
        c.drawRect(0, previewH - 1 * dp, getWidth(), previewH, fill);
        if (preview.length() == 0) return;
        previewPaint.setTextSize(sp(22));
        int w = (int) (getWidth() - 24 * dp);
        StaticLayout l = StaticLayout.Builder.obtain(preview, 0, preview.length(), previewPaint, w)
            .setAlignment(Layout.Alignment.ALIGN_NORMAL)
            .setTextDirection(TextDirectionHeuristics.FIRSTSTRONG_RTL)
            .setMaxLines(1)
            .setEllipsize(TextUtils.TruncateAt.START)
            .setIncludePad(false)
            .build();
        previewLayout = l;
        if (BuildConfig.DEBUG && preview instanceof android.text.Spanned) { // test builds: where the first red word is
            android.text.Spanned sp = (android.text.Spanned) preview;
            android.text.style.UnderlineSpan[] us = sp.getSpans(0, sp.length(), android.text.style.UnderlineSpan.class);
            if (us.length > 0) {
                int mid = (sp.getSpanStart(us[0]) + sp.getSpanEnd(us[0])) / 2;
                int[] loc = new int[2];
                getLocationOnScreen(loc);
                Log.d("LisanlyKeys", "LKEY preview red " + (int) (loc[0] + 12 * dp + l.getPrimaryHorizontal(mid)) + " " + (int) (loc[1] + previewH / 2));
            }
        }
        c.save();
        c.translate(12 * dp, (previewH - l.getHeight()) / 2);
        l.draw(c);
        c.restore();
    }

    private void drawStrip(Canvas c) {
        float W = getWidth(), third = W / 3;
        c.save();
        c.translate(0, top);
        try { drawStripInner(c, W, third); } finally { c.restore(); }
    }

    private void drawStripInner(Canvas c, float W, float third) {
        for (int i = 0; i < 3; i++) slots[i].set(i * third, 0, (i + 1) * third, stripH);
        if (suggestions.isEmpty()) {
            text.setTypeface(Typeface.DEFAULT_BOLD);
            text.setTextSize(sp(13));
            text.setColor(0xFFA7AFBD);
            drawCentered(c, "Lisanly", W / 2, stripH / 2);
            return;
        }
        if (suggestions.size() == 1 && "quote".equals(suggestions.get(0).kind)) {
            drawQuoteBanner(c, W, suggestions.get(0));
            return;
        }
        for (int s = 0; s < 3; s++) {
            int idx = slotItem[s];
            if (idx >= suggestions.size()) continue;
            Suggest.Item it = suggestions.get(idx);
            RectF sl = slots[s];
            if (s == downSlot) {
                fill.setColor(PRESSED);
                c.drawRoundRect(new RectF(sl.left + 4 * dp, 4 * dp, sl.right - 4 * dp, stripH - 4 * dp), 8 * dp, 8 * dp, fill);
            }
            int color = "fix".equals(it.kind) ? FIX : "english".equals(it.kind) || "quote".equals(it.kind) ? ACCENT : TEXT;
            text.setColor(color);
            font(it.text, idx == 0 ? 18 : 16);
            float tw = text.measureText(it.text), maxW = sl.width() - 12 * dp;
            if (tw > maxW) text.setTextSize(text.getTextSize() * maxW / tw);
            drawCentered(c, it.text, sl.centerX(), stripH / 2);
            if ("fix".equals(it.kind)) { // a short red line under fixes, like a spell checker
                fill.setColor(FIX);
                c.drawRect(sl.centerX() - 10 * dp, stripH - 8 * dp, sl.centerX() + 10 * dp, stripH - 6 * dp, fill);
            }
        }
        fill.setColor(0xFFCBD1DB);
        c.drawRect(third, 12 * dp, third + 1 * dp, stripH - 12 * dp, fill);
        c.drawRect(2 * third, 12 * dp, 2 * third + 1 * dp, stripH - 12 * dp, fill);
    }

    /** A Quran ayat / Qasida bayt match: shown across the full strip, in a bigger size, so it is easy to read. */
    private void drawQuoteBanner(Canvas c, float W, Suggest.Item it) {
        if (downSlot >= 0) {
            fill.setColor(PRESSED);
            c.drawRoundRect(new RectF(4 * dp, 4 * dp, W - 4 * dp, stripH - 4 * dp), 8 * dp, 8 * dp, fill);
        }
        text.setColor(ACCENT);
        font(it.text, 19);
        float tw = text.measureText(it.text), maxW = W - 20 * dp;
        if (tw > maxW) text.setTextSize(text.getTextSize() * maxW / tw);
        drawCentered(c, it.text, W / 2, stripH / 2);
    }

    // ---------- touch ----------

    private Layouts.Key keyAt(float x, float y) {
        if (layout == null) return null;
        Layouts.Key best = null;
        float bd = Float.MAX_VALUE;
        for (List<Layouts.Key> row : layout.rows) {
            for (Layouts.Key k : row) {
                if (y >= k.y && y < k.y + k.h && x >= k.x && x < k.x + k.w) return k;
                if (y >= k.y && y < k.y + k.h) {
                    float d = Math.min(Math.abs(x - k.x), Math.abs(x - k.x - k.w));
                    if (d < bd) { bd = d; best = k; }
                }
            }
        }
        return best;
    }

    private final Runnable longPress = new Runnable() {
        @Override public void run() {
            if (down == null) return;
            if (down.type == Layouts.DELETE) {
                repeated = true;
                listener.onFunction(Layouts.DELETE);
                handler.postDelayed(this, 55);
                return;
            }
            if (down.type == Layouts.SPACE) {
                longShown = true;
                listener.onSpaceLongPress();
                return;
            }
            List<String> alts = altsFor(down);
            if (alts.isEmpty()) return;
            longShown = true;
            popup = alts;
            popupSel = 0;
            popupCell = Math.max(down.w, 44 * dp);
            float total = popupCell * alts.size();
            popupX = Math.max(2 * dp, Math.min(getWidth() - total - 2 * dp, down.x + down.w / 2 - popupCell / 2));
            popupY = Math.max(0, down.y - rowH * 1.1f - 4 * dp);
            tap();
            invalidate();
        }
    };

    private List<String> altsFor(Layouts.Key k) {
        List<String> out = new ArrayList<>();
        if (k.type != Layouts.CHAR) return out;
        if (k.alts != null) Collections.addAll(out, k.alts);
        boolean sh = isShifted();
        String other = sh ? k.out : k.shiftOut;
        if (other != null && !out.contains(other) && !"english".equals(layout.name)) out.add(other);
        return out;
    }

    private void tap() {
        if (vibrate) performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
    }

    @Override
    public boolean onTouchEvent(MotionEvent e) {
        float x = e.getX(), y = e.getY();
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN: {
                handler.removeCallbacks(longPress);
                longShown = false;
                repeated = false;
                popup = null;
                if (y < top) { // the preview line: tap a red word to fix it
                    if (previewLayout != null && preview.length() > 0) {
                        int off = previewLayout.getOffsetForHorizontal(0, x - 12 * dp);
                        listener.onPreviewTap(Math.max(0, Math.min(preview.length() - 1, off)));
                    }
                    return true;
                }
                if (y < top + stripH) {
                    downSlot = (int) (x / (getWidth() / 3f));
                    down = null;
                    invalidate();
                    return true;
                }
                downSlot = -1;
                down = keyAt(x, y);
                if (down == null) return true;
                tap();
                if (down.type == Layouts.DELETE) {
                    listener.onFunction(Layouts.DELETE);
                    handler.postDelayed(longPress, 400);
                } else {
                    handler.postDelayed(longPress, down.type == Layouts.SPACE ? 600 : 380);
                }
                invalidate();
                return true;
            }
            case MotionEvent.ACTION_MOVE: {
                if (popup != null) {
                    int sel = (int) Math.floor((x - popupX) / popupCell);
                    sel = Math.max(0, Math.min(popup.size() - 1, sel));
                    if (sel != popupSel) { popupSel = sel; invalidate(); }
                } else if (down != null && down.type == Layouts.CHAR && !longShown) {
                    Layouts.Key k = keyAt(x, y);
                    if (k != null && k != down && k.type == Layouts.CHAR) {
                        down = k;
                        handler.removeCallbacks(longPress);
                        handler.postDelayed(longPress, 380);
                        invalidate();
                    }
                }
                return true;
            }
            case MotionEvent.ACTION_UP: {
                handler.removeCallbacks(longPress);
                if (downSlot >= 0) {
                    int s = downSlot;
                    downSlot = -1;
                    invalidate();
                    if (y < top + stripH + 10 * dp) {
                        if (suggestions.size() == 1 && "quote".equals(suggestions.get(0).kind)) listener.onSuggestion(0);
                        else if (slotItem[s] < suggestions.size()) listener.onSuggestion(slotItem[s]);
                    }
                    return true;
                }
                Layouts.Key k = down;
                down = null;
                if (popup != null) {
                    String s = popup.get(popupSel);
                    popup = null;
                    invalidate();
                    listener.onText(k, s);
                    return true;
                }
                invalidate();
                if (k == null || longShown || repeated) return true;
                press(k);
                return true;
            }
            case MotionEvent.ACTION_CANCEL:
                handler.removeCallbacks(longPress);
                down = null;
                popup = null;
                downSlot = -1;
                invalidate();
                return true;
        }
        return true;
    }

    private void press(Layouts.Key k) {
        switch (k.type) {
            case Layouts.CHAR: {
                String s = k.label(isShifted());
                listener.onText(k, s);
                break;
            }
            case Layouts.SHIFT: {
                long now = System.currentTimeMillis();
                if (capsLock) { capsLock = false; shift = false; }
                else if (shift && now - lastShiftTap < 350) capsLock = true;
                else shift = !shift;
                lastShiftTap = now;
                invalidate();
                break;
            }
            case Layouts.DELETE:
                break; // already deleted on touch down
            case Layouts.SPACE:
                listener.onText(k, " ");
                break;
            default:
                listener.onFunction(k.type);
        }
    }

    /** Test builds write where each key is on screen, so screenshot scripts can tap real keys. */
    private void logKeys() {
        if (!BuildConfig.DEBUG || layout == null || logged.contains(layout.name)) return;
        logged.add(layout.name);
        int[] loc = new int[2];
        getLocationOnScreen(loc);
        for (List<Layouts.Key> row : layout.rows) {
            for (Layouts.Key k : row) {
                String id = k.id != null ? k.id : "fn" + k.type;
                if (k.type == Layouts.CHAR && k.id == null) id = "punct" + (k.out.equals(".") ? "dot" : "comma");
                Log.d("LisanlyKeys", "LKEY " + layout.name + " " + id + " " + (int) (loc[0] + k.x + k.w / 2) + " " + (int) (loc[1] + k.y + k.h / 2));
            }
        }
        for (int s = 0; s < 3; s++) {
            Log.d("LisanlyKeys", "LKEY " + layout.name + " slot" + slotItem[s] + " " + (int) (loc[0] + (s + 0.5f) * getWidth() / 3f) + " " + (int) (loc[1] + top + stripH / 2));
        }
    }
}
