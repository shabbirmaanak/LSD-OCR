package com.lisanly.keyboard;

import android.view.inputmethod.InputConnection;

/**
 * Kanz typing habits. With the old Kanz fonts people typed Lisan letters by pressing a key twice
 * (ث ث = پ). The keyboard turns those into the real Unicode letters, same as the Lisanly browser
 * extension, so the text is correct in every app and font.
 */
final class Kanz {
    static final String PAIR_FROM = "ثحكضظسط"; // ث ح ك ض ظ س ط
    static final String PAIR_TO   = "پچگٹهےں"; // پ چ گ ٹ ه ے ں
    /** ے and ں only end a word, so سس inside a word (سستي) is left alone until the word ends. */
    static final String FINAL_ONLY = "سط";

    static boolean isLetter(char ch) {
        return (ch >= 0x0621 && ch <= 0x064A) || (ch >= 0x066E && ch <= 0x06D3) || ch == 0x06D5
            || (ch >= 0x06EE && ch <= 0x06FF) || (ch >= 0x0750 && ch <= 0x077F);
    }

    /** د + tanween = ڈ, ر + tanween = ڑ, ى + sukun = ى (Kanz codes). */
    static String mark(char before, String typed) {
        if (typed.length() != 1) return null;
        char t = typed.charAt(0);
        if (t == 'ٌ' && before == 'د') return "ڈ";
        if (t == 'ٌ' && before == 'ر') return "ڑ";
        if (t == 'ْ' && before == 'ى') return "ى";
        return null;
    }

    /** Types one key's text, turning a doubled key into its Lisan letter. */
    static void type(InputConnection ic, String typed) {
        CharSequence cs = ic.getTextBeforeCursor(2, 0);
        String before = cs == null ? "" : cs.toString();
        char last = before.isEmpty() ? 0 : before.charAt(before.length() - 1);
        String m = last == 0 ? null : mark(last, typed);
        if (m != null) {
            ic.deleteSurroundingText(1, 0);
            ic.commitText(m, 1);
            return;
        }
        if ("\u061B".equals(typed)) { ic.commitText("\u0686\u0647\u06D2", 1); return; } // ؛ (Shift+P) = چهے, like Kanz
        if (("{".equals(typed) || "}".equals(typed)) && isLetter(last)) { // small noon / small jeem over the letter
            ic.commitText("{".equals(typed) ? "\u06E8" : "\u06DA", 1);
            return;
        }
        if (typed.length() == 1 && last == typed.charAt(0)) {
            int i = PAIR_FROM.indexOf(last);
            if (i >= 0 && FINAL_ONLY.indexOf(last) < 0) {
                ic.deleteSurroundingText(1, 0);
                ic.commitText(String.valueOf(PAIR_TO.charAt(i)), 1);
                return;
            }
        }
        ic.commitText(typed, 1);
    }

    /** Called when a word ends (space, punctuation, Enter): سس at the end becomes ے, طط becomes ں. */
    /** Kanz honorifics typed as spaced letters after a name (محمد ص ع), as in the Lisanly extension. */
    static final String[][] HON = {
        {"\u0635 \u0639", " \uFDFA"}, {"\u0635\u0644\u0639", " \uFDFA"},   // ص ع, صلع -> ﷺ
        {"\u0639 \u0645", "\u0611"}, {"\u0631\u0636", "\u0613"},             // ع م -> ؑ, رض -> ؓ
        // no Unicode sign for these: written in brackets so every font shows an honorific
        {"\u0637 \u0639", " (\u0637 \u0639)"}, {"\u0642\u0633", " (\u0642\u0633)"}, {"\u062F \u0645", " (\u062F \u0645)"},
    };

    static String honorific(String before) {
        for (String[] h : HON) {
            String k = " " + h[0];
            if (before.endsWith(k) && before.length() > k.length()) {
                char p = before.charAt(before.length() - k.length() - 1);
                if (isLetter(p)) { // right after a name
                    return h[1] + "|" + k.length();
                }
            }
        }
        return null;
    }

    static void finishWord(InputConnection ic) {
        CharSequence hc = ic.getTextBeforeCursor(16, 0);
        if (hc != null) {
            String r = honorific(hc.toString());
            if (r != null) {
                int bar = r.lastIndexOf('|');
                ic.deleteSurroundingText(Integer.parseInt(r.substring(bar + 1)), 0);
                ic.commitText(r.substring(0, bar), 1);
                return;
            }
        }
        CharSequence cs = ic.getTextBeforeCursor(12, 0);
        if (cs == null || cs.length() < 2) return;
        String b = cs.toString();
        char L = b.charAt(b.length() - 1);
        if (FINAL_ONLY.indexOf(L) < 0) return;
        int k = b.length() - 1;
        while (k > 0 && b.charAt(k - 1) == L) k--;
        int run = b.length() - k;
        if (run < 2) return;
        StringBuilder fix = new StringBuilder();
        for (int i = 0; i < run - 2; i++) fix.append(L); // سسس = سے
        fix.append(PAIR_TO.charAt(PAIR_FROM.indexOf(L)));
        ic.deleteSurroundingText(run, 0);
        ic.commitText(fix.toString(), 1);
    }

    /** Converts old Kanz codes in a whole text (used for the test box and pasted text). */
    static String convert(String t) {
        t = t.replace("\u061B", "\u0686\u0647\u06D2");
        for (String[] h : HON) {
            t = t.replaceAll("(?<=[\\u0621-\\u064A\\u066E-\\u06D3]) " + java.util.regex.Pattern.quote(h[0]) + "(?=\\s|$)", java.util.regex.Matcher.quoteReplacement(h[1]));
        }
        t = t.replaceAll("(?<=[\\u0621-\\u064A\\u066E-\\u06D3])\\{", "\u06E8").replaceAll("(?<=[\\u0621-\\u064A\\u066E-\\u06D3])\\}", "\u06DA");
        StringBuilder out = new StringBuilder();
        int n = t.length();
        for (int i = 0; i < n; i++) {
            char ch = t.charAt(i);
            if (i + 1 < n) {
                String m = mark(ch, String.valueOf(t.charAt(i + 1)));
                if (m != null) { out.append(m); i++; continue; }
            }
            int p = PAIR_FROM.indexOf(ch);
            if (p < 0) { out.append(ch); continue; }
            int j = i;
            while (j < n && t.charAt(j) == ch) j++;
            int run = j - i;
            if (run < 2) { out.append(ch); continue; }
            boolean end = j >= n || !isLetter(t.charAt(j));
            if (FINAL_ONLY.indexOf(ch) >= 0) {
                if (!end) { for (int r = 0; r < run; r++) out.append(ch); }
                else { for (int r = 0; r < run - 2; r++) out.append(ch); out.append(PAIR_TO.charAt(p)); }
            } else {
                if (run % 2 == 1) out.append(ch);
                for (int r = 0; r < run / 2; r++) out.append(PAIR_TO.charAt(p));
            }
            i = j - 1;
        }
        return out.toString();
    }

    private Kanz() {}
}
