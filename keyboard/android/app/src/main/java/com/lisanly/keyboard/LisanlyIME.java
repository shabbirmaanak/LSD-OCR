package com.lisanly.keyboard;

import android.content.Context;
import android.graphics.Typeface;
import android.inputmethodservice.InputMethodService;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.text.style.UnderlineSpan;
import android.view.KeyEvent;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputMethodManager;

import java.util.Collections;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** The Lisanly keyboard. */
public class LisanlyIME extends InputMethodService implements KeyboardView.Listener {

    private static final Pattern LISAN_WORD = Pattern.compile("[\\u0621-\\u063A\\u0640-\\u065F\\u0670-\\u06D3\\u06D5\\u06EE\\u06EF\\u06FA-\\u06FF\\u0750-\\u077F]+$");
    private static final Pattern LATIN_WORD = Pattern.compile("[A-Za-z][A-Za-z'\\-]*$");
    private static final Pattern PREV_WORD = Pattern.compile("([\\u0621-\\u063A\\u0640-\\u065F\\u0670-\\u06D3\\u06D5\\u06EE\\u06EF\\u06FA-\\u06FF\\u0750-\\u077F]+|[A-Za-z][A-Za-z'\\-]*) $");

    private KeyboardView view;
    private Layouts.Layout lisan, english, symbols;
    private Layouts.Layout letters; // the letters layer to go back to from symbols
    private final Suggest suggest = new Suggest();
    private final Handler handler = new Handler(Looper.getMainLooper());
    private boolean suggestionsOn = true;
    private Typeface kanz;

    // what the suggestions in the strip are for
    private String target = "";
    private boolean targetIsPrevious;
    private List<Suggest.Item> shown = Collections.emptyList();
    private int fixStart = -1, fixEnd = -1; // a word earlier in the text, picked in the preview line (absolute positions)
    private int cursor = -1;
    private List<int[]> previewIssues = Collections.emptyList();
    private String lastMarked = "";

    // Quran ayat / Qasida bayt / other Lisanly quote being typed
    private List<Suggest.Item> wordItems = Collections.emptyList();
    private Suggest.QuoteResult quote;
    private int quoteBase = -1;
    private boolean quoteShown;
    private String lastQuoteQuery;
    private final Runnable quoteLookup = this::quoteLookupNow;

    @Override
    public void onCreate() {
        super.onCreate();
        try {
            kanz = Typeface.createFromAsset(getAssets(), "fonts/kanz-al-lulu.ttf");
        } catch (Throwable e) {
            LisanlyApp.record(this, e);
            kanz = Typeface.SERIF;
        }
        lisan = Layouts.lisan();
        english = Layouts.english();
        symbols = Layouts.symbols();
        if (Prefs.online(this))
            UpdateCheck.check(Prefs.api(this), BuildConfig.VERSION_CODE, false, r -> { if (r != null) UpdateCheck.notifyIfNew(this, r); });
    }

    @Override
    public View onCreateInputView() {
        try {
            view = new KeyboardView(this, kanz);
            view.setListener(this);
            letters = Prefs.english(this) ? english : lisan;
            view.setLayout(letters);
            return view;
        } catch (Throwable e) { // show the problem instead of an invisible keyboard
            LisanlyApp.record(this, e);
            view = null;
            android.widget.TextView t = new android.widget.TextView(this);
            t.setText("Lisanly keyboard could not start. Open the Lisanly Keyboard app to see why.\n" + e);
            t.setPadding(30, 30, 30, 30);
            t.setBackgroundColor(0xFFFFF4E5);
            return t;
        }
    }

    @Override
    public void onStartInputView(EditorInfo info, boolean restarting) {
        super.onStartInputView(info, restarting);
        if (view == null) return;
        try {
            startView(info, restarting);
        } catch (Throwable e) {
            LisanlyApp.record(this, e);
        }
    }

    private void startView(EditorInfo info, boolean restarting) {
        view.setOptions(Prefs.laptopLetters(this), Prefs.vibrate(this));
        view.setPreviewOn(Prefs.preview(this));
        int cls = info.inputType & InputType.TYPE_MASK_CLASS;
        int var = info.inputType & InputType.TYPE_MASK_VARIATION;
        boolean password = cls == InputType.TYPE_CLASS_TEXT && (var == InputType.TYPE_TEXT_VARIATION_PASSWORD
            || var == InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD || var == InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD);
        boolean noSuggest = (info.inputType & InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS) != 0
            || (info.imeOptions & EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING) != 0;
        // never send passwords, number fields or private (incognito) typing anywhere
        suggestionsOn = Prefs.online(this) && !password && !noSuggest && cls == InputType.TYPE_CLASS_TEXT;
        if (cls == InputType.TYPE_CLASS_NUMBER || cls == InputType.TYPE_CLASS_PHONE || cls == InputType.TYPE_CLASS_DATETIME) {
            view.setLayout(symbols);
        } else if (view.getLayoutData() == symbols || !restarting) {
            letters = Prefs.english(this) ? english : lisan;
            view.setLayout(letters);
        }
        updateLabels(info);
        cursor = info.initialSelEnd;
        lastMarked = "";
        clearStrip();
        refresh(0);
    }

    @Override
    public void onFinishInputView(boolean finishing) {
        super.onFinishInputView(finishing);
        suggest.cancel();
        clearStrip();
        previewText = "";
        if (view != null) view.setPreview("");
    }

    private void updateLabels(EditorInfo info) {
        String enter = "⏎";
        if ((info.imeOptions & EditorInfo.IME_FLAG_NO_ENTER_ACTION) == 0) {
            switch (info.imeOptions & EditorInfo.IME_MASK_ACTION) {
                case EditorInfo.IME_ACTION_SEND: enter = "Send"; break;
                case EditorInfo.IME_ACTION_SEARCH: enter = "Search"; break;
                case EditorInfo.IME_ACTION_GO: enter = "Go"; break;
                case EditorInfo.IME_ACTION_DONE: enter = "Done"; break;
                case EditorInfo.IME_ACTION_NEXT: enter = "Next"; break;
                default: break;
            }
        }
        boolean en = view.getLayoutData() == english;
        view.setLabels(enter, en ? "لسان" : "EN", en ? "English" : "لسان الدعوة");
    }

    // ---------- keys ----------

    @Override
    public void onText(Layouts.Key key, String s) {
        InputConnection ic = getCurrentInputConnection();
        if (ic == null) return;
        boolean onLisan = view.getLayoutData() == lisan;
        boolean wordBreak = s.length() == 1 && !Character.isLetter(s.charAt(0))
            && Character.getType(s.charAt(0)) != Character.NON_SPACING_MARK && s.charAt(0) != 'ـ';
        ic.beginBatchEdit();
        if (wordBreak && Prefs.kanz(this)) Kanz.finishWord(ic);
        if (onLisan && Prefs.kanz(this) && !wordBreak) Kanz.type(ic, s);
        else ic.commitText(s, 1);
        ic.endBatchEdit();
        if (key != null && key.type == Layouts.CHAR) view.releaseOneShotShift();
        if (view.getLayoutData() == symbols && " ".equals(s)) backToLetters();
        refresh(90);
    }

    @Override
    public void onFunction(int type) {
        InputConnection ic = getCurrentInputConnection();
        switch (type) {
            case Layouts.DELETE:
                if (ic == null) return;
                CharSequence sel = ic.getSelectedText(0);
                if (sel != null && sel.length() > 0) ic.commitText("", 1);
                else sendDownUpKeyEvents(KeyEvent.KEYCODE_DEL);
                refresh(120);
                break;
            case Layouts.ENTER:
                if (ic == null) return;
                if (Prefs.kanz(this)) Kanz.finishWord(ic);
                EditorInfo info = getCurrentInputEditorInfo();
                int action = info.imeOptions & EditorInfo.IME_MASK_ACTION;
                if ((info.imeOptions & EditorInfo.IME_FLAG_NO_ENTER_ACTION) == 0 && action != EditorInfo.IME_ACTION_NONE
                    && action != EditorInfo.IME_ACTION_UNSPECIFIED) ic.performEditorAction(action);
                else sendKeyChar('\n');
                clearStrip();
                break;
            case Layouts.SYMBOLS:
                view.setLayout(symbols);
                updateLabels(getCurrentInputEditorInfo());
                break;
            case Layouts.LETTERS:
                backToLetters();
                break;
            case Layouts.LANG:
                letters = view.getLayoutData() == english ? lisan : english;
                Prefs.get(this).edit().putBoolean("english", letters == english).apply();
                view.setLayout(letters);
                updateLabels(getCurrentInputEditorInfo());
                refresh(0);
                break;
            default:
                break;
        }
    }

    private void backToLetters() {
        view.setLayout(letters);
        updateLabels(getCurrentInputEditorInfo());
    }

    @Override
    public void onSpaceLongPress() {
        InputMethodManager imm = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        if (imm != null) imm.showInputMethodPicker();
    }

    @Override
    public void onSuggestion(int index) {
        InputConnection ic = getCurrentInputConnection();
        if (ic == null) return;
        if (quoteShown) { insertQuote(ic, index); return; }
        if (index >= shown.size()) return;
        String pick = shown.get(index).text;
        if (fixStart >= 0) { // replace a word earlier in the text, then go back to where you were typing
            int a = fixStart, b = fixEnd, back = cursor + pick.length() - (b - a);
            ic.beginBatchEdit();
            ic.setComposingRegion(a, b);
            ic.setComposingText(pick, 1);
            ic.finishComposingText();
            ic.setSelection(back, back);
            ic.endBatchEdit();
            clearStrip();
            refresh(150);
            return;
        }
        CharSequence cs = ic.getTextBeforeCursor(target.length() + 1, 0);
        String expect = targetIsPrevious ? target + " " : target;
        if (cs == null || !cs.toString().endsWith(expect)) { refresh(0); return; }
        ic.beginBatchEdit();
        ic.deleteSurroundingText(expect.length(), 0);
        ic.commitText(pick + " ", 1);
        ic.endBatchEdit();
        clearStrip();
        refresh(150);
    }

    /** Puts in the full ayat/bayt text (with its reference) in place of what was typed of it. */
    private void insertQuote(InputConnection ic, int index) {
        if (quote == null || index >= quote.matches.size()) return;
        int a = quoteBase + quote.start, b = quoteBase + quote.end;
        CharSequence before = a >= 0 && cursor >= a ? ic.getTextBeforeCursor(cursor - a, 0) : null;
        if (cursor != b || before == null || !before.toString().equals(quote.typed)) { clearStrip(); refresh(0); return; }
        Suggest.QuoteMatch m = quote.matches.get(index);
        String w = m.insert != null && !m.insert.isEmpty() ? m.insert : m.text;
        ic.beginBatchEdit();
        ic.setComposingRegion(a, b);
        ic.setComposingText(w, 1);
        ic.finishComposingText();
        int end = a + w.length();
        ic.setSelection(end, end);
        ic.endBatchEdit();
        clearStrip();
        refresh(150);
    }

    // ---------- suggestions ----------

    @Override
    public void onUpdateSelection(int oldSelStart, int oldSelEnd, int newSelStart, int newSelEnd, int candStart, int candEnd) {
        super.onUpdateSelection(oldSelStart, oldSelEnd, newSelStart, newSelEnd, candStart, candEnd);
        cursor = newSelEnd;
        if (fixStart >= 0) return; // a fix from the preview line is showing
        refresh(150);
    }

    private final Runnable lookup = this::lookupNow;

    private void refresh(long delay) {
        handler.removeCallbacks(lookup);
        handler.postDelayed(lookup, delay);
    }

    private void clearStrip() {
        fixStart = fixEnd = -1;
        shown = wordItems = Collections.emptyList();
        target = "";
        quote = null; quoteBase = -1; quoteShown = false; lastQuoteQuery = null;
        handler.removeCallbacks(quoteLookup);
        if (view != null) view.setSuggestions(shown);
    }

    /** Chooses what the strip shows: the best Quran ayat / Qasida bayt match, if one is live, else the word suggestions. */
    private void updateStripDisplay() {
        if (quote != null && !quote.matches.isEmpty()) {
            Suggest.QuoteMatch m = quote.matches.get(0);
            String preview = m.text == null ? "" : m.text.trim().replace('\n', ' ');
            if (preview.length() > 44) preview = preview.substring(0, 44).trim() + "…";
            String ref = m.ref == null ? "" : m.ref;
            String label = preview.isEmpty() ? ref : ref + "  —  " + preview;
            shown = Collections.singletonList(new Suggest.Item(label, "quote", null));
            quoteShown = true;
        } else {
            shown = wordItems;
            quoteShown = false;
        }
        if (view != null) view.setSuggestions(shown);
    }

    /** Asks the server, after a pause, whether the text just before the cursor is a known Quran ayat or Qasida bayt. */
    private void scheduleQuote(InputConnection ic) {
        CharSequence cs = ic.getTextBeforeCursor(600, 0);
        String t = cs == null ? "" : cs.toString();
        if (t.equals(lastQuoteQuery)) return;
        lastQuoteQuery = t;
        handler.removeCallbacks(quoteLookup);
        if (t.trim().length() < 8) {
            if (quote != null) { quote = null; quoteBase = -1; updateStripDisplay(); }
            return;
        }
        handler.postDelayed(quoteLookup, 500);
    }

    private void quoteLookupNow() {
        if (view == null) return;
        InputConnection ic = getCurrentInputConnection();
        if (ic == null || !suggestionsOn) return;
        final String t = lastQuoteQuery;
        final int end = cursor;
        suggest.quote(Prefs.api(this), t, r -> {
            if (t == null || !t.equals(lastQuoteQuery)) return; // a newer snippet is already waiting
            if (r == null || r.matches.isEmpty()) {
                if (quote != null) { quote = null; quoteBase = -1; updateStripDisplay(); }
                return;
            }
            quote = r;
            quoteBase = end - t.length();
            updateStripDisplay();
        });
    }

    @Override
    public void onPreviewTap(int offset) {
        String t = previewText;
        for (int[] is : previewIssues) {
            if (offset < is[0] || offset >= is[1] || is[1] > t.length()) continue;
            final String w = t.substring(is[0], is[1]);
            final int a = cursor - t.length() + is[0], b = a + w.length();
            if (cursor < 0 || a < 0) return;
            suggest.lookup(Prefs.api(this), w, true, r -> {
                if (r.items.isEmpty()) return;
                fixStart = a; fixEnd = b;
                target = w; targetIsPrevious = false;
                shown = r.items;
                view.setSuggestions(r.items);
            });
            return;
        }
    }

    /** Puts a red underline (Android's spelling mark) on a wrong word inside the app, with our fixes attached. */
    private void markWrong(InputConnection ic, String w, List<Suggest.Item> items) {
        if (!Prefs.underline(this) || cursor < 0) return;
        String key = cursor + "|" + w;
        if (key.equals(lastMarked)) return;
        CharSequence cs = ic.getTextBeforeCursor(w.length() + 1, 0);
        if (cs == null || !cs.toString().equals(w + " ")) return;
        lastMarked = key;
        String[] sugg = new String[Math.min(5, items.size())];
        for (int i = 0; i < sugg.length; i++) sugg[i] = items.get(i).text;
        android.text.SpannableString sp = new android.text.SpannableString(w);
        sp.setSpan(new android.text.style.SuggestionSpan(this, sugg, android.text.style.SuggestionSpan.FLAG_MISSPELLED),
            0, w.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        int a = cursor - 1 - w.length(), end = cursor;
        ic.beginBatchEdit();
        ic.setComposingRegion(a, a + w.length());
        ic.setComposingText(sp, 1);
        ic.finishComposingText();
        ic.setSelection(end, end);
        ic.endBatchEdit();
    }

    // ---------- preview line ----------

    private String previewText = "";
    private final Runnable checkLine = this::checkLineNow;

    private void updatePreview(InputConnection ic) {
        if (!Prefs.preview(this)) return;
        CharSequence cs = ic == null ? null : ic.getTextBeforeCursor(120, 0);
        String t = cs == null ? "" : cs.toString();
        int nl = t.lastIndexOf('\n');
        if (nl >= 0) t = t.substring(nl + 1);
        boolean secret = !suggestionsOn && isPassword();
        if (secret) t = "";
        if (!t.equals(previewText)) {
            previewText = t;
            previewIssues = Collections.emptyList();
            SpannableString plain = new SpannableString(t);
            fallbackSigns(plain);
            view.setPreview(plain);
            handler.removeCallbacks(checkLine);
            if (suggestionsOn && hasArabic(t)) handler.postDelayed(checkLine, 700);
        }
    }

    /** ﷺ ؑ ؓ: Kanz al-Lulu has no good glyph for these, so the preview draws them in the phone's font. */
    private static void fallbackSigns(SpannableString sp) {
        for (int i = 0; i < sp.length(); i++) {
            char c = sp.charAt(i);
            if (c == '\uFDFA' || c == '\u0611' || c == '\u0613')
                sp.setSpan(new android.text.style.MetricAffectingSpan() {
                    @Override public void updateMeasureState(android.text.TextPaint p) { p.setTypeface(android.graphics.Typeface.SERIF); }
                    @Override public void updateDrawState(android.text.TextPaint p) { p.setTypeface(android.graphics.Typeface.SERIF); }
                }, i, i + 1, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        }
    }

    private boolean isPassword() {
        EditorInfo info = getCurrentInputEditorInfo();
        if (info == null) return false;
        int var = info.inputType & InputType.TYPE_MASK_VARIATION;
        return (info.inputType & InputType.TYPE_MASK_CLASS) == InputType.TYPE_CLASS_TEXT && (var == InputType.TYPE_TEXT_VARIATION_PASSWORD
            || var == InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD || var == InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD);
    }

    private static boolean hasArabic(String t) {
        for (int i = 0; i < t.length(); i++) { char c = t.charAt(i); if (c >= 0x0600 && c <= 0x06FF) return true; }
        return false;
    }

    private void checkLineNow() {
        final String t = previewText;
        suggest.check(Prefs.api(this), t, (text, issues) -> {
            if (!text.equals(previewText) || view == null) return;
            previewIssues = issues;
            SpannableString sp = new SpannableString(text);
            for (int[] is : issues) {
                if (is[0] < 0 || is[1] > text.length() || is[0] >= is[1]) continue;
                sp.setSpan(new UnderlineSpan(), is[0], is[1], Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                sp.setSpan(new ForegroundColorSpan(is[2] == 1 ? 0xFF1D3F8F : 0xFFB3261E), is[0], is[1], Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            }
            fallbackSigns(sp);
            view.setPreview(sp);
        });
    }

    private void lookupNow() {
        if (view == null) return;
        InputConnection ic = getCurrentInputConnection();
        updatePreview(ic);
        if (!suggestionsOn || ic == null) { clearStrip(); return; }
        scheduleQuote(ic);
        CharSequence sel = ic.getSelectedText(0);
        if (sel != null && sel.length() > 0) { clearStrip(); return; }
        CharSequence cs = ic.getTextBeforeCursor(64, 0);
        String before = cs == null ? "" : cs.toString();
        Matcher m = LISAN_WORD.matcher(before);
        String word = null;
        boolean previous = false;
        if (m.find()) word = m.group();
        else {
            Matcher l = LATIN_WORD.matcher(before);
            if (l.find()) word = l.group();
            else {
                Matcher p = PREV_WORD.matcher(before);
                if (p.find()) { word = p.group(1); previous = true; } // just finished a word: is it right?
            }
        }
        if (word == null || word.isEmpty() || word.length() > 40) {
            target = "";
            fixStart = fixEnd = -1;
            wordItems = Collections.emptyList();
            updateStripDisplay();
            return;
        }
        final String w = word;
        final boolean prev = previous;
        suggest.lookup(Prefs.api(this), w, prev, r -> {
            if (!r.word.equals(w)) return;
            List<Suggest.Item> items = r.items;
            if (prev) { // after a space, only show something if the word needs fixing
                boolean useful = false;
                for (Suggest.Item it : items) if (!"complete".equals(it.kind)) useful = true;
                if (!useful) items = Collections.emptyList();
                else if (!"english".equals(r.status)) {
                    InputConnection ic2 = getCurrentInputConnection();
                    if (ic2 != null) markWrong(ic2, w, items);
                }
            }
            target = w;
            targetIsPrevious = prev;
            wordItems = items;
            updateStripDisplay();
        });
    }
}
