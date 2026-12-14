package com.lisanly.keyboard;

import java.util.ArrayList;
import java.util.List;

/**
 * The key layouts. The Lisan layer copies the Windows "Arabic (101)" keyboard that people
 * already use on their laptops with the Kanz fonts: same letter on the same key, and the
 * same Shift layer (harakat). Lisan-only letters are typed like on the laptop (ث twice = پ)
 * or by holding the key.
 */
final class Layouts {

    static final int CHAR = 0, SHIFT = 1, DELETE = 2, ENTER = 3, SPACE = 4, SYMBOLS = 5, LANG = 6, LETTERS = 7;

    static final class Key {
        final int type;
        final String id;       // the laptop key (q, w, e...): shown small on the key, used by tests
        final String out;      // what the key types
        final String shiftOut; // what it types with Shift
        final String hint;     // the Lisan letter you get by holding the key (shown small)
        final String[] alts;   // letters offered when the key is held
        final float weight;
        // set when laid out
        float x, y, w, h;

        Key(int type, String id, String out, String shiftOut, String hint, String[] alts, float weight) {
            this.type = type; this.id = id; this.out = out; this.shiftOut = shiftOut;
            this.hint = hint; this.alts = alts; this.weight = weight;
        }

        String label(boolean shift) {
            return shift && shiftOut != null ? shiftOut : out;
        }
    }

    static final class Layout {
        final String name;
        final List<List<Key>> rows = new ArrayList<>();
        Layout(String name) { this.name = name; }
    }

    private static Key c(String id, String out, String shiftOut, String... alts) {
        String hint = alts.length > 0 && LISAN_HINT.contains(id) ? alts[0] : null;
        return new Key(CHAR, id, out, shiftOut, hint, alts.length > 0 ? alts : null, 1f);
    }

    private static Key fn(int type, String label, float weight) {
        return new Key(type, null, label, null, null, null, weight);
    }

    // keys that show their Lisan letter in the corner (the ones typed twice on the laptop)
    private static final String LISAN_HINT = "q e p ; s ' ] v i";

    static Layout lisan() {
        Layout l = new Layout("lisan");
        List<Key> r0 = new ArrayList<>();
        r0.add(c("`", "ذ", "ّ"));
        String[] digitsShift = {"!", "@", "#", "$", "%", "^", "&", "*", "(", ")"};
        for (int i = 1; i <= 10; i++) {
            String d = String.valueOf(i % 10);
            r0.add(c(d, d, digitsShift[i - 1], String.valueOf((char) (0x0660 + i % 10)), String.valueOf((char) (0x06F0 + i % 10))));
        }
        l.rows.add(r0);

        List<Key> r1 = new ArrayList<>();
        r1.add(c("q", "ض", "َ", "ٹ"));
        r1.add(c("w", "ص", "ً"));
        r1.add(c("e", "ث", "ُ", "پ"));
        r1.add(c("r", "ق", "ٌ"));
        r1.add(c("t", "ف", "لإ"));
        r1.add(c("y", "غ", "إ"));
        r1.add(c("u", "ع", "‘"));
        r1.add(c("i", "ه", "÷", "ھ", "ة"));
        r1.add(c("o", "خ", "×"));
        r1.add(c("p", "ح", "؛", "چ"));
        r1.add(c("[", "ج", "<", "چ"));
        r1.add(c("]", "د", ">", "ڈ"));
        l.rows.add(r1);

        List<Key> r2 = new ArrayList<>();
        r2.add(c("a", "ش", "ِ"));
        r2.add(c("s", "س", "ٍ", "ے"));
        r2.add(c("d", "ي", "]", "ے", "ى", "ئ"));
        r2.add(c("f", "ب", "[", "پ"));
        r2.add(c("g", "ل", "لأ"));
        r2.add(c("h", "ا", "أ", "اْ", "آ", "أ", "إ"));
        r2.add(c("j", "ت", "ـ", "ٹ"));
        r2.add(c("k", "ن", "،", "ں"));
        r2.add(c("l", "م", "/"));
        r2.add(c(";", "ك", ":", "گ"));
        r2.add(c("'", "ط", "\"", "ں"));
        l.rows.add(r2);

        List<Key> r3 = new ArrayList<>();
        r3.add(fn(SHIFT, "⇧", 1.5f));
        r3.add(c("z", "ئ", "~"));
        r3.add(c("x", "ء", "ْ", "أ", "ؤ", "ئ"));
        r3.add(c("c", "ؤ", "}"));
        r3.add(c("v", "ر", "{", "ڑ", "ژ"));
        r3.add(c("b", "لا", "لآ"));
        r3.add(c("n", "ى", "آ", "ے"));
        r3.add(c("m", "ة", "’"));
        r3.add(c(",", "و", ","));
        r3.add(c(".", "ز", ".", "ژ"));
        r3.add(c("/", "ظ", "؟"));
        r3.add(fn(DELETE, "⌫", 1.5f));
        l.rows.add(r3);

        l.rows.add(bottom("،", "."));
        return l;
    }

    static Layout english() {
        Layout l = new Layout("english");
        List<Key> r0 = new ArrayList<>();
        String[] digitsShift = {"!", "@", "#", "$", "%", "^", "&", "*", "(", ")"};
        for (int i = 1; i <= 10; i++) {
            String d = String.valueOf(i % 10);
            r0.add(c(d, d, digitsShift[i - 1]));
        }
        l.rows.add(r0);
        String[] letters = {"qwertyuiop", "asdfghjkl", "zxcvbnm"};
        for (int r = 0; r < 3; r++) {
            List<Key> row = new ArrayList<>();
            if (r == 2) row.add(fn(SHIFT, "⇧", 1.5f));
            for (char ch : letters[r].toCharArray()) {
                String s = String.valueOf(ch);
                row.add(new Key(CHAR, s, s, s.toUpperCase(), null, null, 1f));
            }
            if (r == 2) row.add(fn(DELETE, "⌫", 1.5f));
            l.rows.add(row);
        }
        l.rows.add(bottom(",", "."));
        return l;
    }

    static Layout symbols() {
        Layout l = new Layout("symbols");
        String[][] rows = {
            {"1", "2", "3", "4", "5", "6", "7", "8", "9", "0"},
            {"@", "#", "$", "%", "&", "-", "+", "(", ")", "/"},
            {"=", "*", "\"", "'", ":", "؛", "!", "؟", "?"},
            {"_", "\\", "<", ">", "[", "]", "{", "}", "~"},
        };
        for (int r = 0; r < rows.length; r++) {
            List<Key> row = new ArrayList<>();
            for (String s : rows[r]) row.add(new Key(CHAR, s, s, null, null, null, 1f));
            if (r == 3) row.add(fn(DELETE, "⌫", 1.5f));
            l.rows.add(row);
        }
        List<Key> b = new ArrayList<>();
        b.add(fn(LETTERS, "ABC", 1.5f));
        b.add(fn(LANG, "", 1.1f));
        b.add(new Key(CHAR, null, "،", null, null, null, 1f));
        b.add(fn(SPACE, "", 4.2f));
        b.add(new Key(CHAR, null, ".", null, null, null, 1f));
        b.add(fn(ENTER, "⏎", 1.7f));
        l.rows.add(b);
        return l;
    }

    private static List<Key> bottom(String comma, String period) {
        List<Key> b = new ArrayList<>();
        b.add(fn(SYMBOLS, "?123", 1.5f));
        b.add(fn(LANG, "", 1.1f));
        b.add(new Key(CHAR, null, comma, null, null, null, 1f));
        b.add(fn(SPACE, "", 4.2f));
        b.add(new Key(CHAR, null, period, null, null, null, 1f));
        b.add(fn(ENTER, "⏎", 1.7f));
        return b;
    }

    private Layouts() {}
}
