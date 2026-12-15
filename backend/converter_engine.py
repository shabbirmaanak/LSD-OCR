"""
Non-AI Deterministic Rule Engine for Lisan al Dawat (Alkanz / Kanzmarjan / Unicode) Conversion.
Replaces legacy double-character keyboard codes and Bohra extended codepoints with proper Unicode Lisan al Dawat characters.
100% Deterministic - Zero line mangling or automatic flow heuristics.
"""

import re
import unicodedata
from typing import Dict, Tuple, Optional

# Preset 1: Alkanz Normal Keyboard Layout + Bohra Extended Codepoint Mappings
ALKANZ_NORMAL_RULES: Dict[str, str] = {
    # Double Arabic character codes -> Unicode LSD
    "كك": "گ",
    "سس": "ے",
    "ثث": "پ",
    "حح": "چ",
    "جج": "چ",
    "طط": "ٹ",
    "نن": "ں",
    "صص": "ژ",
    "ضض": "ڈ",
    "ظظ": "ڑ",
    "؛": "چهے",
    
    # All Bohra / Alkanz extended Latin T variants -> ے (Bari Ye)
    "Ţ": "ے", "ţ": "ے", "Ț": "ے", "ț": "ے", "Ṭ": "ے", "ṭ": "ے",
    "T\u0327": "ے", "t\u0327": "ے", "T\u0326": "ے", "t\u0326": "ے", "T\u0323": "ے", "t\u0323": "ے",
    "T": "ے", "t": "ے",
    
    # All Bohra / Alkanz extended Latin S variants -> گ (Gaf)
    "Ṣ": "گ", "ṣ": "گ", "Ş": "گ", "ş": "گ", "Ș": "گ", "ș": "گ",
    "S\u0327": "گ", "s\u0327": "گ", "S\u0326": "گ", "s\u0326": "گ", "S\u0323": "گ", "s\u0323": "گ",
    
    # Bohra special ligatures
    "善": "هو", "善": "هو", "啣": "هو", "叱": "هو",
    "周": "الله", "呈": "رضي الله عنه", "吸": "رحمة الله عليه", "咞": "عليه السلام", "吆": "صلعم",
    
    # QWERTY double-key codes -> Unicode LSD
    ";;": "گ",
    "ss": "ے",
    "ee": "پ",
    "pp": "چ",
    "qq": "ٹ",
    "ww": "ں",
    "//": "ء",
    "''": "،",
    "\"\"": "؛"
}

ALKANZ_URDU_RULES: Dict[str, str] = {
    "ثث": "پ", "حح": "چ", "كك": "گ", "طط": "ٹ", "نن": "ں",
    "صص": "ژ", "ضض": "ڈ", "ظظ": "ڑ", "سس": "ے",
    "Ţ": "ے", "ţ": "ے", "Ț": "ے", "ț": "ے", "Ṭ": "ے", "ṭ": "ے", "T": "ے", "t": "ے",
    "Ṣ": "گ", "ṣ": "گ", "Ş": "گ", "ş": "گ", "Ș": "گ", "ș": "گ",
    "善": "هو", "善": "هو", "啣": "هو", "叱": "هو"
}

KANZMARJAN_RULES: Dict[str, str] = {
    "كك": "گ", "سس": "ے", "ثث": "پ", "حح": "چ", "طط": "ٹ", "نن": "ں",
    "Ţ": "ے", "ţ": "ے", "Ț": "ے", "ț": "ے", "Ṭ": "ے", "ṭ": "ے", "T": "ے", "t": "ے",
    "Ṣ": "گ", "ṣ": "گ", "Ş": "گ", "ş": "گ", "Ș": "گ", "ș": "گ",
    "善": "هو", "善": "هو", "啣": "هو", "叱": "هو",
    ";;": "گ", "ss": "ے", "ee": "پ", "pp": "چ", "qq": "ٹ", "ww": "ں"
}

AMIRI_URDU_RULES: Dict[str, str] = {
    "گ": "گ", "پ": "پ", "چ": "چ", "ٹ": "ٹ", "ے": "ے", "ں": "ں", "ڈ": "ڈ", "ڑ": "ڑ", "ژ": "ژ",
    "Ţ": "ے", "ţ": "ے", "Ț": "ے", "ț": "ے", "Ṭ": "ے", "ṭ": "ے", "T": "ے", "t": "ے",
    "Ṣ": "گ", "ṣ": "گ", "Ş": "گ", "ş": "گ", "Ș": "گ", "ș": "گ",
    "善": "هو", "善": "هو", "啣": "هو", "叱": "هو"
}


# Double-tap legacy keyboard code -> Unicode Lisan al-Dawat.
#
# Standard Arabic keyboards have no dedicated key for the six letters Lisan
# al-Dawat borrows from Urdu (گ ٹ چ ں ے پ), so typists on older Alkanz /
# Kanzmarjan keyboards press the nearest plain Arabic key twice to get them.
# The six two-letter -> target pairs below are read directly off the
# "Alkanz normal" and "Kanzmarjan normal" keyboard-layout reference sheets'
# own bottom legend row (identical on both), which spells out, key by key,
# what doubling that key produces - so these are not a guess or a port of
# the old Document Converter presets, which had two of these wrong
# (ضض was mapped to ڈ, صص to ژ; the keyboard sheets confirm ٹ and ں).
DOUBLETAP_RULES: Dict[str, str] = {
    "سس": "ے",
    "ثث": "پ",
    "كك": "گ",
    "جج": "چ",
    "ضض": "ٹ",
    "صص": "ں",
    # Alternate doubled letters some typists use for the same two targets
    # (harmless: they resolve to a target already confirmed above).
    "حح": "چ",
    "نن": "ں",
    "طط": "ں",
    # Same six, spelled by the Latin key's letter instead of the Arabic output
    # (some typists/old docs reference the key name rather than the glyph).
    "ss": "ے",
    "ee": "پ",
    ";;": "گ",
    "pp": "چ",
    "qq": "ٹ",
    "ww": "ں",
    "oo": "چ",
    "kk": "ں",
}

PRESETS = {
    "alkanz_normal": {"name": "Alkanz Normal", "rules": ALKANZ_NORMAL_RULES},
    "alkanz_urdu": {"name": "Alkanz Urdu", "rules": ALKANZ_URDU_RULES},
    "kanzmarjan": {"name": "Kanzmarjan Normal", "rules": KANZMARJAN_RULES},
    "amiri_urdu": {"name": "Amiri Urdu", "rules": AMIRI_URDU_RULES},
    "doubletap": {"name": "Double-Tap Letter Fix", "rules": DOUBLETAP_RULES},
}

PUNCTUATION_CHARS = {'،', '؛', '.', ':', '!', '؟', '"', '(', ')', '[', ']', '•'}

def sanitize_text(text: str) -> str:
    """
    Strips invisible Unicode control characters, normalizes carriage returns,
    and collapses Arabic Presentation Forms (pre-shaped initial/medial/final/
    isolated glyph codepoints and ligatures, e.g. U+FB50-FDFF, U+FE70-FEFF)
    back into base Arabic letters via NFKC. Many legacy Lisan al-Dawat fonts
    (e.g. Kanz-al-Marjaan) embed PDF text using these presentation-form
    codepoints instead of plain Arabic letters; without this step the raw
    extracted text looks like disconnected, garbled glyphs even though the
    underlying letters and word order are already correct.
    """
    if not text:
        return ""
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[\u200e\u200f\ufeff\u202a-\u202e\xa0]', '', text)
    return unicodedata.normalize('NFKC', text)


def reverse_word_flow(line: str) -> str:
    """Reverses word sequence for LTR word-reversed PDF streams."""
    if not line or not line.strip():
        return ""

    tokens = line.strip().split()
    if len(tokens) <= 1:
        return line.strip()

    tokens.reverse()

    cleaned = []
    for tok in tokens:
        leading = ""
        core = tok
        while len(core) > 1 and core[0] in PUNCTUATION_CHARS:
            leading += core[0]
            core = core[1:]
        cleaned.append(core + leading)

    res = " ".join(cleaned)
    res = re.sub(r'\s+([،؛.:!?])', r'\1', res)
    return re.sub(r'\s+', ' ', res).strip()


def reverse_line_order(text: str) -> str:
    """Reverses line sequence top-to-bottom for bottom-to-top PDF streams."""
    if not text:
        return ""
    lines = text.split('\n')
    lines.reverse()
    return "\n".join(lines)


def rejoin_spaced_arabic_letters(text: str) -> str:
    """Rejoins isolated Arabic single letters separated by spaces (e.g. 'ت س ل س ل' -> 'تسلسل')."""
    if not text:
        return ""
    lines = text.split('\n')
    fixed = []
    for line in lines:
        if not line.strip():
            fixed.append("")
            continue
        tokens = line.strip().split()
        merged = []
        buffer = ""
        for tok in tokens:
            clean_t = re.sub(r'[^\w]', '', tok)
            has_arabic = any('\u0600' <= c <= '\u06ff' for c in clean_t)
            is_single_letter = has_arabic and len(clean_t) <= 1
            if is_single_letter:
                buffer += tok
            else:
                if buffer:
                    merged.append(buffer)
                    buffer = ""
                merged.append(tok)
        if buffer:
            merged.append(buffer)
        fixed.append(" ".join(merged))
    return "\n".join(fixed)


def convert_text(
    text: str,
    rules: Optional[Dict[str, str]] = None,
    preset_key: str = "alkanz_normal"
) -> Tuple[str, int]:
    """Pure deterministic conversion replacing legacy keys with Unicode LSD."""
    if not text:
        return "", 0

    sanitized = sanitize_text(text)
    if rules is not None and isinstance(rules, dict) and len(rules) > 0:
        mapping_dict = rules
    elif preset_key in PRESETS:
        preset_val = PRESETS[preset_key]
        if isinstance(preset_val, dict) and "rules" in preset_val:
            mapping_dict = preset_val["rules"]
        else:
            mapping_dict = preset_val
    else:
        mapping_dict = ALKANZ_NORMAL_RULES

    sorted_patterns = sorted(mapping_dict.keys(), key=lambda k: len(k), reverse=True)

    converted_text = sanitized
    total_replacements = 0

    for source_pat in sorted_patterns:
        target_pat = mapping_dict[source_pat]
        if not source_pat:
            continue

        if source_pat.isascii() and source_pat.isalpha():
            # A bare Latin letter or letter-pair (e.g. "T"/"t" -> "ے", or the
            # QWERTY double-key codes "ss"/"ee"/"pp"/"qq"/"ww") exists only
            # because an old Alkanz-keyboard typist pressed that key (once or
            # twice), standing in for a Lisan al-Dawat letter with no
            # dedicated key of its own. A real document in this script
            # routinely also contains genuine English prose (a translated
            # quotation, a practical-tips list) in the very same text, and
            # that English text legitimately contains the same letters -
            # including these exact pairs, which are ordinary English
            # ("needs", "issues", "happy", "between", "class") - as ordinary
            # multi-letter words. Blindly replacing every bare occurrence
            # turns "needs" into "nپds" and "issues" into "iےues". Matching
            # only where the pattern is NOT next to another ASCII letter
            # still catches the genuine isolated legacy-keyboard case
            # (surrounded by Arabic script, spaces or punctuation) without
            # touching it inside a real English word.
            pattern = re.compile(
                r'(?<![A-Za-z])' + re.escape(source_pat) + r'(?![A-Za-z])'
            )
            count = len(pattern.findall(converted_text))
            if count > 0:
                converted_text = pattern.sub(target_pat, converted_text)
                total_replacements += count
            continue

        count = converted_text.count(source_pat)
        if count > 0:
            converted_text = converted_text.replace(source_pat, target_pat)
            total_replacements += count

    return converted_text, total_replacements
