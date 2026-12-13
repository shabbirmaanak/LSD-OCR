"""
Server-side Phonetic English <-> Lisan al-Dawat (LSD) transliteration engine.
Everything the Phonetic Typing tool needs - the 16,758-word base dictionary plus
any community/reviewed additions - lives only in the Turso database (see db.py's
get_phonetic_dictionary_bulk); none of it is ever shipped to the browser as a
static file or sent to the client in bulk. The frontend sends the text being
typed to /api/phonetic/convert and gets back only the converted result.

Word-dictionary only: a word not found is returned exactly as typed (unchanged),
not guessed at with letter-by-letter rules - a wrong guess reads as a real
answer, while the original word makes it obvious nothing matched and invites a
correction.
"""
import html
import re
from typing import Dict, Tuple

from backend import db
from backend.phonetic_normalize import normalize_key

FORWARD_PRESET = "phonetic_forward"
REVERSE_PRESET = "phonetic_reverse"


def preload() -> None:
    """Warms db.py's in-process cache at server startup, so the first real
    request doesn't have to wait on a full dictionary fetch from Turso."""
    db.get_phonetic_dictionary_bulk(FORWARD_PRESET)
    db.get_phonetic_dictionary_bulk(REVERSE_PRESET)


def invalidate_cache() -> None:
    db._invalidate_phonetic_cache()


def transliterate_word(word: str) -> Tuple[str, str]:
    """Forward direction: English phonetic -> LSD script. Returns (text, trust)
    where trust is 'dictionary' (base dictionary or admin-reviewed - fully
    trusted), 'community' (added by someone, live immediately, not yet admin-
    reviewed) or 'none' (not found - returned unchanged)."""
    key = normalize_key(word)
    if not key:
        return word, "none"
    forward = db.get_phonetic_dictionary_bulk(FORWARD_PRESET)
    entry = forward.get(key)
    if entry is None:
        return word, "none"
    target, trust_level = entry
    trust = "community" if trust_level == "community" else "dictionary"
    return target, trust


def transliterate_word_reverse(word: str) -> Tuple[str, str]:
    """Reverse direction: LSD script -> English phonetic spelling. Same trust
    values as transliterate_word."""
    reverse = db.get_phonetic_dictionary_bulk(REVERSE_PRESET)
    entry = reverse.get(word)
    if entry is None:
        return word, "none"
    target, trust_level = entry
    trust = "community" if trust_level == "community" else "dictionary"
    return target, trust


def _escape(s: str) -> str:
    return html.escape(s, quote=False)


# English word core: letters, apostrophes, hyphens - matches transliterate.js's
# former client-side regex exactly (ASCII \w, to mirror JS's default \w semantics).
_WORD_RE = re.compile(r"^([^\w]*)([\w'\-]*)([^\w]*)$", re.ASCII)

# LSD word core: the Arabic Unicode block (U+0600-U+06FF), everything else (incl.
# ASCII word chars) is leading/trailing punctuation to pass through untouched.
_LSD_RE = re.compile(r"^([^؀-ۿ\w]*)([؀-ۿ]*)([^؀-ۿ\w]*)$")


def _split_core(tok: str, pattern: "re.Pattern") -> Tuple[str, str, str]:
    m = pattern.match(tok)
    if m and m.group(2):
        return m.group(1), m.group(2), m.group(3)
    return "", "", tok


def convert_text(text: str) -> Dict[str, str]:
    """Forward direction over a full phrase, preserving whitespace/punctuation.
    Returns {"html": ..., "plainText": ...}."""
    if not text:
        return {"html": "", "plainText": ""}

    tokens = re.split(r"(\s+)", text)
    out_html = []
    out_plain = []

    for tok in tokens:
        if tok == "" or tok.isspace():
            out_html.append(tok)
            out_plain.append(tok)
            continue

        lead, core, trail = _split_core(tok, _WORD_RE)
        if not core:
            out_html.append(_escape(tok))
            out_plain.append(tok)
            continue

        converted, trust = transliterate_word(core)
        out_plain.append(lead + converted + trail)

        if trust == "dictionary":
            out_html.append(_escape(lead) + _escape(converted) + _escape(trail))
        elif trust == "community":
            out_html.append(
                _escape(lead)
                + f'<span class="phonetic-community" data-word="{_escape(core)}" '
                  f'title="\'{_escape(core)}\' was added by the community, not yet reviewed - click to confirm or correct it">'
                  f'{_escape(converted)}</span>'
                + _escape(trail)
            )
        else:
            out_html.append(
                _escape(lead)
                + f'<span class="phonetic-unverified" data-word="{_escape(core)}" '
                  f'title="\'{_escape(core)}\' isn\'t in the dictionary yet - click to suggest the correct spelling">'
                  f'{_escape(converted)}</span>'
                + _escape(trail)
            )

    return {"html": "".join(out_html), "plainText": "".join(out_plain)}


def convert_text_reverse(text: str) -> Dict[str, str]:
    """Reverse direction over a full phrase, preserving whitespace/punctuation.
    Returns {"html": ..., "plainText": ...}."""
    if not text:
        return {"html": "", "plainText": ""}

    tokens = re.split(r"(\s+)", text)
    out_html = []
    out_plain = []

    for tok in tokens:
        if tok == "" or tok.isspace():
            out_html.append(tok)
            out_plain.append(tok)
            continue

        lead, core, trail = _split_core(tok, _LSD_RE)
        if not core:
            out_html.append(_escape(tok))
            out_plain.append(tok)
            continue

        converted, trust = transliterate_word_reverse(core)
        out_plain.append(lead + converted + trail)

        if trust == "dictionary":
            out_html.append(_escape(lead) + _escape(converted) + _escape(trail))
        elif trust == "community":
            out_html.append(
                _escape(lead)
                + f'<span class="phonetic-community" data-word="{_escape(converted)}" data-lsd-word="{_escape(core)}" '
                  f'title="Added by the community, not yet reviewed - click to confirm or correct it">'
                  f'{_escape(converted)}</span>'
                + _escape(trail)
            )
        else:
            out_html.append(
                _escape(lead)
                + f'<span class="phonetic-unverified" data-word="{_escape(converted)}" data-lsd-word="{_escape(core)}" '
                  f'title="Not in the dictionary yet - click to add the correct spelling">'
                  f'{_escape(converted)}</span>'
                + _escape(trail)
            )

    return {"html": "".join(out_html), "plainText": "".join(out_plain)}
