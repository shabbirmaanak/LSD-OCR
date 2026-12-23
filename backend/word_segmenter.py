"""
Recovers word spacing for legacy-font text that was never drawn with a space
glyph at all (see legacy_font_decoder.py's repair_missing_word_breaks): a
max-probability (Viterbi) segmentation of a glued letter-run into real,
known Lisan al-Dawat words, using Lisanly's own word-frequency dictionary
as the language model - the same technique used for scripts without spaces
(Chinese, Thai, ...), since a pixel-position heuristic alone can't reliably
tell a letter-kerning gap from a word-break gap in justified legacy-font
text (confirmed directly: the two overlap too much in real documents).

Degrades to a no-op (returns the input unchanged) whenever the dictionary
can't be loaded, so a converter request never fails or hangs because the
Lisanly database is briefly unreachable.
"""
from __future__ import annotations

import math
import os
import re
import time
from typing import Dict, Optional, Tuple

import requests

# Lisanly's own database (separate from this site's TURSO_DATABASE_URL), the
# same one api/lisanly-check.cjs reads - already configured on this Vercel
# project, so no new secret is needed.
_LISANLY_URL_ENV = "LISANLY_TURSO_DATABASE_URL"
_LISANLY_TOKEN_ENV = "LISANLY_TURSO_AUTH_TOKEN"

_WORDS_CACHE: Dict[str, int] = {}
_WORDS_LOADED_AT: float = 0.0
_WORDS_TTL_SECONDS = 60 * 60  # reload hourly, same as lisanly-check.cjs

MAX_WORD_LEN = 18
# A line is left unchanged rather than partially "fixed" if the dictionary
# doesn't cover enough of it - a confidently wrong guess is worse than the
# plain glued text, which at least visibly signals "not split" rather than
# looking like a real, wrong sentence.
_MAX_UNKNOWN_CHAR_FRACTION = 0.3


def _fetch_lisanly_words() -> Dict[str, int]:
    base = os.environ.get(_LISANLY_URL_ENV, "").strip()
    token = os.environ.get(_LISANLY_TOKEN_ENV, "").strip()
    if not base:
        return {}
    base = base.replace("libsql://", "https://", 1).rstrip("/")
    try:
        resp = requests.post(
            f"{base}/v2/pipeline",
            json={
                "requests": [
                    {"type": "execute", "stmt": {"sql": "SELECT word, freq FROM words"}},
                    {"type": "close"},
                ]
            },
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        result = data["results"][0]
        if result.get("type") != "ok":
            return {}
        rows = result["response"]["result"]["rows"]
        out: Dict[str, int] = {}
        for row in rows:
            word = row[0].get("value") if row[0] else None
            freq_raw = row[1].get("value") if len(row) > 1 and row[1] else None
            if not word:
                continue
            try:
                freq = int(freq_raw) if freq_raw is not None else 0
            except (TypeError, ValueError):
                freq = 0
            out[word] = freq
        return out
    except Exception:
        return {}


def get_word_frequencies(force_reload: bool = False) -> Dict[str, int]:
    """Lisanly's word -> frequency dictionary, cached in memory for
    _WORDS_TTL_SECONDS. Returns {} (never raises) if the dictionary is
    unavailable, so callers can treat an empty result as "skip segmentation"."""
    global _WORDS_CACHE, _WORDS_LOADED_AT
    if not force_reload and _WORDS_CACHE and (time.time() - _WORDS_LOADED_AT) < _WORDS_TTL_SECONDS:
        return _WORDS_CACHE
    words = _fetch_lisanly_words()
    if words:
        _WORDS_CACHE = words
        _WORDS_LOADED_AT = time.time()
        return _WORDS_CACHE
    # Fetch failed (or returned nothing): keep serving the previous cache,
    # if any, rather than discarding a good dictionary over one bad request.
    return _WORDS_CACHE


_INF_COST = (float("inf"), float("inf"), float("inf"))


def segment(text: str, freq: Dict[str, int]) -> Tuple[str, int]:
    """Splits one glued, space-less run of letters into a sequence of words,
    preferring known dictionary words, and returns (result, unknown_chars) -
    the space-joined result and how many characters of it ended up inside a
    chunk that wasn't a recognized word at all. Pure function, no I/O -
    callers fetch `freq` once via get_word_frequencies()).

    Cost is compared lexicographically as (unknown_char_count,
    total_chunk_count, -log-frequency), in that priority order - NOT a
    single weighted score. Two earlier, simpler designs were tried and
    failed on real test text:
    - A single weighted score (frequency contributing directly to a scalar
      total) let several very common short function words out-score the
      one correct, less-common longer word they happen to spell when
      concatenated - a real compound mis-split into frequent short words
      instead of staying as itself.
    - Counting *chunks* (known vs. unknown) rather than *characters* as the
      top priority had the opposite failure: once a line had even one
      genuinely unknown word in it (a name, a rare term), minimizing chunk
      count made it cheapest to swallow large stretches of otherwise
      perfectly good, recognizable words into that one "unknown" chunk
      too, since adding more known-word chunks around it only ever raised
      the chunk count.
    Minimizing unknown *characters* first fixes both: it rewards carving
    out every real word it can find regardless of how many pieces that
    takes, and only once two segmentations recover the same amount of
    real text do chunk count, then frequency, break the tie - which is
    exactly what stops the over-splitting failure above without causing
    this one.
    """
    n = len(text)
    if n == 0:
        return text, 0
    best = [_INF_COST] * (n + 1)
    best[0] = (0, 0, 0.0)
    back = [0] * (n + 1)
    for i in range(1, n + 1):
        start = max(0, i - MAX_WORD_LEN)
        for j in range(start, i):
            if best[j] == _INF_COST:
                continue
            word = text[j:i]
            f = freq.get(word)
            unknown_chars_added = 0 if f is not None else len(word)
            freq_cost = -math.log((f if f is not None else 0) + 1.0)
            candidate = (best[j][0] + unknown_chars_added, best[j][1] + 1, best[j][2] + freq_cost)
            if candidate < best[i]:
                best[i] = candidate
                back[i] = j
    if best[n] == _INF_COST:
        return text, len(text)
    pieces = []
    i = n
    while i > 0:
        j = back[i]
        pieces.append((text[j:i], freq.get(text[j:i]) is None))
        i = j
    pieces.reverse()
    unknown_chars = sum(len(w) for w, unknown in pieces if unknown)
    return " ".join(w for w, _ in pieces), unknown_chars


_ARABIC_RUN_RE = re.compile(r"[\u0600-\u06ff\u0750-\u077f]+")

# A run shorter than this is left alone outright, even if it isn't in the
# dictionary at all - most genuine single Lisan al-Dawat words (without
# harakat) fall at or under this length, so this is what keeps the repair
# safe for a document that's already correctly spaced: a single real short
# word is never a segmentation candidate in the first place. It's set well
# under MAX_WORD_LEN (the longest word `segment` will ever consider as one
# piece) rather than near it, because real multi-word glued runs - e.g. a
# short table-of-contents heading - are often shorter than that ceiling;
# confirmed directly on a real sample document, whose glued chapter
# headings run 12-20 characters for 2-3 words.
_MIN_REPAIR_RUN_LEN = 12


def repair_missing_word_breaks(text: str) -> str:
    """Finds every maximal run of Arabic-range letters in `text` - stopping
    at whitespace, digits, Latin text and punctuation, not just at line
    breaks, so a glued run earlier on an otherwise-normal line (a table-of-
    contents entry's dotted leader and folio marker, for instance) is still
    caught - and, for any run longer than one word could legitimately be
    (_MIN_REPAIR_RUN_LEN), replaces it with `segment`'s best guess at
    putting its spaces back. A run short enough to be one real word, or
    one where the dictionary wasn't enough to produce a confident full
    segmentation (see _MAX_UNKNOWN_CHAR_FRACTION above), is left exactly
    as it was - this never changes already-correct text, it only tries to
    fix a run that could not possibly be a single word as it stands."""
    if not text:
        return text
    freq = get_word_frequencies()
    if not freq:
        return text

    def _repair(match: "re.Match[str]") -> str:
        run = match.group(0)
        if len(run) < _MIN_REPAIR_RUN_LEN:
            return run
        segmented, unknown_chars = segment(run, freq)
        if unknown_chars / len(run) > _MAX_UNKNOWN_CHAR_FRACTION:
            # Too little of this run matched the dictionary to trust the
            # split it came up with - leave it glued rather than show a
            # guess that looks like a real, confident sentence but isn't.
            return run
        return segmented

    return _ARABIC_RUN_RE.sub(_repair, text)
