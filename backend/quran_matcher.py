"""
Matches a noisy, glyph-reconstructed Quranic citation against the authentic
Quran text bundled in backend/data/quran_simple.txt, and returns the exact,
correctly-vocalized ayah text when a confident match is found.

This is deterministic string matching only (k-mer seeding + difflib
alignment) - no AI/LLM, and the reference text never leaves the server.
Quranic citations in legacy LSD documents are typeset with a dedicated
font (e.g. me_quran) that draws nearly every letter as its own tiny span;
letter *identity* reconstructed from that font is usually right, but word
spacing/line-wrapping reconstructed from span geometry is inherently
approximate. Since the real Quran text is completely fixed, snapping a
recognized citation to its authentic ayah(s) is strictly more reliable
than any amount of further glyph-level guessing.
"""

import bisect
import difflib
import os
import re
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

_DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "quran_simple.txt")

_HARAKAT_RE = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭࣔ-ࣣ࣡-ࣿ]")
_NON_LETTER_RE = re.compile(r"[^ء-ي]")

_MIN_QUERY_LETTERS = 8
_MIN_MATCH_RATIO = 0.72
_KMER_LEN = 10
_KMER_STRIDE = 1


def _strip(text: str) -> str:
    """Letters-only, diacritic-free, variant-normalized form used for matching."""
    t = _HARAKAT_RE.sub("", text or "")
    t = _NON_LETTER_RE.sub("", t)
    # Fold letter variants a font's own glyph-name decode commonly disagrees
    # with the reference text on, so those differences don't cost match score.
    t = t.replace("آ", "ا").replace("أ", "ا").replace("إ", "ا")
    t = t.replace("ى", "ي")
    t = t.replace("ة", "ه")
    return t


class _QuranIndex:
    def __init__(self, ayahs: List[Tuple[int, int, str, str]]):
        self.ayahs = ayahs  # (sura, aya, raw_text, stripped_text)
        self.ayah_offsets: List[int] = []
        corpus_parts = []
        offset = 0
        for _, _, _, stripped in ayahs:
            self.ayah_offsets.append(offset)
            corpus_parts.append(stripped)
            offset += len(stripped)
        self.ayah_offsets.append(offset)
        self.corpus = "".join(corpus_parts)
        self._offset_to_ayah: Dict[int, int] = {off: i for i, off in enumerate(self.ayah_offsets[:-1])}

        index: Dict[str, List[int]] = {}
        k = _KMER_LEN
        for pos in range(0, max(0, len(self.corpus) - k + 1), _KMER_STRIDE):
            kmer = self.corpus[pos:pos + k]
            index.setdefault(kmer, []).append(pos)
        self._kmer_index = index

    def _ayah_at(self, corpus_pos: int) -> int:
        i = bisect.bisect_right(self.ayah_offsets, corpus_pos) - 1
        return max(0, min(i, len(self.ayahs) - 1))

    def match(self, noisy_stripped: str, min_ratio: float = _MIN_MATCH_RATIO) -> Optional[str]:
        n = len(noisy_stripped)
        if n < _MIN_QUERY_LETTERS:
            return None
        k = _KMER_LEN
        step = max(k, n // 6)
        candidate_starts = set()
        for start in range(0, max(1, n - k + 1), step):
            seed = noisy_stripped[start:start + k]
            if len(seed) < k:
                continue
            for pos in self._kmer_index.get(seed, []):
                candidate_starts.add(max(0, pos - start))

        if not candidate_starts:
            return None

        # Refine each rough candidate to the exact start offset that best
        # aligns a same-length window: two ayahs can share a long common
        # refrain (e.g. a repeated closing phrase), which can otherwise pull
        # the match a whole ayah early/late even though the core content
        # differs - comparing same-length windows resolves that directly.
        best_start = None
        best_ratio = 0.0
        for rough_start in sorted(candidate_starts):
            for offset in range(-n // 3, n // 3 + 1, max(1, n // 12)):
                window_start = max(0, rough_start + offset)
                window = self.corpus[window_start:window_start + n]
                ratio = difflib.SequenceMatcher(None, noisy_stripped, window, autojunk=False).ratio()
                if ratio > best_ratio:
                    best_ratio = ratio
                    best_start = window_start

        if best_start is None or best_ratio < min_ratio:
            return None

        # One more local hill-climb at single-character resolution around
        # the best coarse offset, to land exactly on the true ayah boundary.
        for window_start in range(max(0, best_start - 4), best_start + 5):
            window = self.corpus[window_start:window_start + n]
            ratio = difflib.SequenceMatcher(None, noisy_stripped, window, autojunk=False).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_start = window_start

        # A citation in these documents is always one or more *whole* ayahs,
        # never a partial one, but best_start/best_start+n are raw corpus
        # offsets from a fixed-length window - with insertions/deletions in
        # the noisy query (e.g. a duplicated glyph run), that window can
        # land a few characters into the ayah before or after the real
        # quoted text. Snap both edges to the nearest actual ayah boundary
        # instead of trusting the raw offsets, and verify the snapped,
        # whole-ayah text still matches well before using it.
        tol = max(10, n // 4)
        start_boundaries = [off for off in self.ayah_offsets if abs(off - best_start) <= tol]
        end_boundaries = [off for off in self.ayah_offsets if abs(off - (best_start + n)) <= tol]
        best_snap = None
        best_snap_ratio = -1.0
        for s in start_boundaries:
            if s not in self._offset_to_ayah:
                continue
            for e in end_boundaries:
                if e <= s:
                    continue
                window = self.corpus[s:e]
                ratio = difflib.SequenceMatcher(None, noisy_stripped, window, autojunk=False).ratio()
                if ratio > best_snap_ratio:
                    best_snap_ratio = ratio
                    best_snap = (s, e)

        if best_snap is not None and best_snap_ratio >= min_ratio:
            start_ayah = self._offset_to_ayah[best_snap[0]]
            end_ayah = self._ayah_at(best_snap[1] - 1)
        else:
            start_ayah = self._ayah_at(best_start)
            end_ayah = self._ayah_at(best_start + n - 1)
        texts = [self.ayahs[i][2] for i in range(start_ayah, end_ayah + 1)]
        return " ".join(texts)


@lru_cache(maxsize=1)
def _get_index() -> Optional[_QuranIndex]:
    if not os.path.exists(_DATA_PATH):
        return None
    ayahs: List[Tuple[int, int, str, str]] = []
    with open(_DATA_PATH, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("|")
            if len(parts) != 3:
                continue
            sura, aya, text = parts
            try:
                sura_i, aya_i = int(sura), int(aya)
            except ValueError:
                continue
            ayahs.append((sura_i, aya_i, text, _strip(text)))
    if not ayahs:
        return None
    return _QuranIndex(ayahs)


def match_quran_citation(noisy_text: str) -> Optional[str]:
    """
    Given noisy, glyph-reconstructed text believed to be a Quranic citation,
    returns the authentic, fully-vocalized Quran text when a confident match
    is found in the bundled reference; otherwise None, so the caller keeps
    its own best-effort decode unchanged rather than risk a wrong verse.
    """
    idx = _get_index()
    if idx is None:
        return None
    stripped = _strip(noisy_text)
    return idx.match(stripped)
