"""
Guesses one plausible English-letter spelling for a Lisan al-Dawat word, written in
the Arabic-derived script (plus the Urdu-style extra letters پ چ ٹ ڈ ڑ ھ ں ے).

This is a rule-based letter map, not a trained model and not AI: every rule below is a
simple "this letter usually sounds like this" choice, the same idea as the printed
transliteration keys inside the Lisanly keyboard's own settings screen. It will not be
right for every word - Lisan al-Dawat text is normally written without the short-vowel
marks, so guessing where an "a"/"i"/"u" sound goes is inherently a guess - and that is
fine here: the phonetic dictionary marks every guess it stores as "community" (not yet
reviewed), not as if it were certain. The normalize_key() step downstream already folds
away common variation (aa/a, ee/i, oo/u, doubled letters), so this only needs to produce
ONE reasonable guess per word, not every way someone might type it.
"""
import re

# Long-vowel letters: at a position after a consonant, these usually mean "there is
# already a vowel sound here", so no separate default vowel is inserted before them.
_LONG_VOWELS = set("اوي")

# Letters that always map to one Roman letter or digraph, regardless of position.
_FIXED = {
    "ب": "b", "پ": "p", "ت": "t", "ٹ": "t", "ث": "s", "ج": "j", "چ": "ch",
    "ح": "h", "خ": "kh", "د": "d", "ڈ": "d", "ذ": "z", "ر": "r", "ڑ": "r",
    "ز": "z", "ژ": "zh", "س": "s", "ش": "sh", "ص": "s", "ض": "z", "ط": "t",
    "ظ": "z", "غ": "gh", "ف": "f", "ق": "q", "ك": "k", "ک": "k", "گ": "g",
    "ل": "l", "م": "m", "ن": "n", "ں": "n", "ه": "h", "ہ": "h", "ة": "h",
}

# Letters whose sound depends on where they sit in the word.
_HAMZA = set("ءأإؤئٱ")
_HAMZA_ON_WOW = "ؤ"  # the hamza's "seat" letter hints at the vowel it is carrying
_HAMZA_ON_YEH = "ئ"
_AYN = "ع"
_ALEF = set("اآ")
_WOW = "و"
_YEH_SHORT = set("يیى")  # ee/i sound
_YEH_BARI = "ے"  # Urdu bari ye: a distinct e/ay sound, not ee/i - word-final in most LD text
_YEH = _YEH_SHORT | {_YEH_BARI}
_HEH_ASPIRATE = "ھ"  # after a consonant, bh/ph/th/kh-style aspiration; elsewhere, just h
_TASHKEEL = re.compile(r"[ً-ٰٟۖ-ۭ]")  # harakat/tanween/sukun etc, if present
_FATHA, _KASRA, _DAMMA, _SUKUN = "َ", "ِ", "ُ", "ْ"
_SHADDA = "ّ"
_NON_LETTERS = re.compile(r"[^ء-ۿ]")


def _base_letters(word: str):
    """[(letter, harakat_after_it_or_'')], skipping tatweel and non-Arabic characters."""
    out, i, n = [], 0, len(word)
    while i < n:
        c = word[i]
        if c == "ـ" or _NON_LETTERS.match(c):  # tatweel / stray punctuation
            i += 1
            continue
        mark = ""
        j = i + 1
        while j < n and _TASHKEEL.match(word[j]):
            mark += word[j]
            j += 1
        out.append((c, mark))
        i = j
    return out


def candidate(word: str) -> str:
    """One guessed English-letter spelling for a Lisan al-Dawat word, or "" if the
    word has no Arabic-script letters at all."""
    letters = _base_letters(word)
    if not letters:
        return ""

    out = []
    n = len(letters)
    for idx, (c, marks) in enumerate(letters):
        prev_c = letters[idx - 1][0] if idx > 0 else ""
        next_c = letters[idx + 1][0] if idx + 1 < n else ""
        has_vowel_mark = any(m in marks for m in (_FATHA, _KASRA, _DAMMA))

        if c in _ALEF:
            # alef after nothing (word start) with no vowel mark is the "ا" of al- or a bare
            # opener: still reads as "a". As a long vowel after a consonant, also "a" - the
            # aa/a folding downstream means we never need to choose long vs short here.
            out.append("a")
            continue

        if c == _AYN:
            # in everyday speech ain usually carries a vowel colour rather than reading as a
            # glottal stop, so even with no diacritic to go on, "a" is the better default.
            if _FATHA in marks: out.append("a")
            elif _KASRA in marks: out.append("i")
            elif _DAMMA in marks: out.append("u")
            else: out.append("a")
            continue

        if c in _HAMZA:
            if _FATHA in marks: out.append("a")
            elif _KASRA in marks: out.append("i")
            elif _DAMMA in marks: out.append("u")
            # no diacritic: the hamza's own "seat" letter hints at which vowel it carries,
            # unless the next letter is that same long vowel - then it already supplies the
            # sound and repeating it would double up (e.g. hamza-on-yeh then yeh itself).
            elif c == _HAMZA_ON_WOW and next_c != _WOW: out.append("u")
            elif c == _HAMZA_ON_YEH and next_c not in _YEH: out.append("i")
            elif c not in (_HAMZA_ON_WOW, _HAMZA_ON_YEH): out.append("a")
            continue

        if c == _HEH_ASPIRATE:
            # بھ/پھ/تھ/ٹھ/جھ/چھ/کھ/گھ/ڈھ/ڑھ: an aspirated consonant written as two letters.
            # The previous letter already added its own sound; just add the "h", then the
            # same default-vowel rule as any other consonant, since this pair behaves as one.
            out.append("h")
            if next_c and next_c not in _LONG_VOWELS and next_c not in _HAMZA \
                    and next_c != _AYN and next_c != _HEH_ASPIRATE and next_c != prev_c:
                out.append("a")
            continue

        if c == _WOW:
            if idx == 0 and next_c not in _LONG_VOWELS and not has_vowel_mark:
                out.append("w")  # word-initial consonant wow, e.g. "waqt"
            elif _FATHA in marks:
                out.append("o")
            elif _KASRA in marks:
                out.append("wi")
            else:
                out.append("u")  # the common case: damma, or no mark at all
            continue

        if c in _YEH:
            if idx == 0 and next_c not in _LONG_VOWELS and not has_vowel_mark:
                out.append("y")  # word-initial consonant yeh, e.g. "yaqeen"
            elif _FATHA in marks:
                out.append("ai")
            elif _DAMMA in marks:
                out.append("yu")
            elif c == _YEH_BARI and not has_vowel_mark:
                out.append("e")  # bari ye: a distinct e/ay sound, not ee/i - e.g. word-final ے
            else:
                out.append("i")  # the common case: kasra, or no mark at all (ي/ی/ى)
            continue

        roman = _FIXED.get(c)
        if roman is None:
            continue  # an unexpected character: skip it rather than guess wrong
        out.append(roman)

        # Insert a default "a" after this consonant when nothing already supplies a vowel:
        # no harakat was given, and what follows is not a long-vowel letter or end of word
        # (end of word often has no vowel at all in how people actually type, e.g. "kitab").
        # Two identical letters back to back (no marks) are almost always a doubled/geminated
        # consonant - e.g. "allah", "ammi" - which people type with the letter doubled, not
        # with a vowel wedged in between ("alalah"), so skip the default vowel there too.
        if not marks and next_c and next_c not in _LONG_VOWELS and next_c not in _HAMZA \
                and next_c != _AYN and next_c != _HEH_ASPIRATE and next_c != c:
            # avoid inserting a vowel that fights with the harakat already decided for ع/ء,
            # and never double up when the next letter is itself a vowel-like one
            out.append("a")
        elif _FATHA in marks:
            if not out or out[-1] != "a":
                out.append("a")
        elif _KASRA in marks:
            out.append("i")
        elif _DAMMA in marks:
            out.append("u")
        elif _SHADDA in marks:
            out.append(roman)  # doubled letter; normalize_key collapses this back down anyway

    guess = "".join(out)
    guess = re.sub(r"[^a-z]", "", guess.lower())
    return guess
