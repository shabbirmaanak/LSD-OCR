"""
Builds the static phonetic dictionary data for the Phonetic Typing tool from the
user-supplied lisan-words-roman.xlsx export (16,758 words, frequency-ranked).

Produces frontend/js/phonetic-dictionary-data.js:
  window.PHONETIC_DICTIONARY_DATA = { normalizedRomanKey: lisanScriptWord, ... }
  window.PHONETIC_REVERSE_DATA   = { lisanScriptWord: canonicalRomanSpelling, ... }

Normalization (applied identically at build time and at runtime in transliterate.js):
  - lowercase
  - strip anything that isn't a-z
  - collapse doubled letters (chhe -> che is handled separately: 'chh' kept as a unit
    isn't needed here because we normalize AFTER historical digraphs; simple doubling
    collapse: 'aa'->not collapsed by generic rule, handled by explicit vowel folding below)
  - fold long-vowel digraphs down to short: aa->a, ee->i, oo->u
  - collapse any remaining tripled/doubled identical letters (e.g. "jamaaat" -> "jamat")
"""
import json
import re
import openpyxl
from collections import defaultdict

SRC = "/tmp/claude-0/s/010482275449/scratchpad/lisan-words-roman.xlsx"
OUT_JS = "/home/user/LSD-OCR/frontend/js/phonetic-dictionary-data.js"


def normalize(s):
    if not s:
        return ""
    s = s.lower().strip()
    s = re.sub(r"[^a-z]", "", s)
    s = s.replace("aa", "a").replace("ee", "i").replace("oo", "u")
    s = re.sub(r"(.)\1+", r"\1", s)  # collapse any remaining doubled/tripled letters
    return s


def main():
    wb = openpyxl.load_workbook(SRC, read_only=True, data_only=True)
    ws = wb["Transliteration"]
    rows = list(ws.iter_rows(min_row=2, values_only=True))

    # forward: normalized roman key -> best (lisan_word, frequency)
    forward_candidates = defaultdict(list)  # key -> [(lisan_word, freq)]
    # reverse: lisan_word -> best (roman_canonical, frequency)
    reverse_candidates = defaultdict(list)  # lisan_word -> [(roman, freq)]

    total_rows = 0
    for row in rows:
        _idx, lisan, roman, simpler, other, _source, freq = row
        if not lisan:
            continue
        freq = freq or 0
        total_rows += 1

        spellings = set()
        for s in (roman, simpler, other):
            if not s:
                continue
            for part in re.split(r"[,/;]", s):
                part = part.strip()
                if part:
                    spellings.add(part)

        for spelling in spellings:
            key = normalize(spelling)
            if key:
                forward_candidates[key].append((lisan, freq))

        if roman:
            reverse_candidates[lisan].append((roman.strip(), freq))

    # Resolve collisions: pick the highest-frequency lisan word per normalized key.
    forward = {}
    collision_count = 0
    for key, candidates in forward_candidates.items():
        distinct_words = {w for w, _ in candidates}
        if len(distinct_words) > 1:
            collision_count += 1
        best_word, _best_freq = max(candidates, key=lambda c: c[1])
        forward[key] = best_word

    # Resolve reverse: pick the highest-frequency Roman spelling per distinct lisan word.
    reverse = {}
    for lisan, candidates in reverse_candidates.items():
        best_roman, _best_freq = max(candidates, key=lambda c: c[1])
        reverse[lisan] = best_roman

    print(f"source rows: {total_rows}")
    print(f"forward (normalized roman -> lisan) entries: {len(forward)}  (collisions resolved: {collision_count})")
    print(f"reverse (lisan -> roman) entries: {len(reverse)}")

    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write("/**\n")
        f.write(" * Static Lisan al-Dawat phonetic dictionary, generated from the community-\n")
        f.write(" * curated word list (lisan-words-roman.xlsx: 16,758 words, frequency-ranked\n")
        f.write(" * from real books + the Qamoos dictionary + English loanwords). Regenerate\n")
        f.write(" * with scripts/build_phonetic_dictionary.py if the source list changes.\n")
        f.write(" * Do not hand-edit - fix the source list and regenerate instead.\n")
        f.write(" */\n")
        f.write("window.PHONETIC_DICTIONARY_DATA = ")
        f.write(json.dumps(forward, ensure_ascii=False, separators=(",", ":")))
        f.write(";\n")
        f.write("window.PHONETIC_REVERSE_DATA = ")
        f.write(json.dumps(reverse, ensure_ascii=False, separators=(",", ":")))
        f.write(";\n")

    import os
    size_kb = os.path.getsize(OUT_JS) / 1024
    print(f"wrote {OUT_JS} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
