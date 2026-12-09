"""
decode_glyph_run's optional `state` dict lets a caller reuse the FreeType
face, the glyph-name table and each glyph's already-decided character
across many calls that share one embedded font (see legacy_font_decoder.py
for why - the same decode without it was slow enough to hit Vercel's
function timeout on large documents). These tests lock in that caching
changes nothing about the decoded output.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.legacy_font_decoder import _embedded_glyph_order, _char_from_glyph_name, decode_glyph_run

FONT_PATH = os.path.join(os.path.dirname(__file__), "..", "frontend", "fonts", "Al-Kanz.ttf")
FONT_FILENAME = "Al-Kanz.ttf"

with open(FONT_PATH, "rb") as _f:
    FONT_BYTES = _f.read()

# Glyph ids whose own PostScript name doesn't resolve to a character, so
# decoding them is forced through the shape-matching fallback path (the one
# `state` caches) rather than the cheap exact glyph-name lookup.
_ORDER = _embedded_glyph_order(FONT_BYTES)
FALLBACK_GIDS = [gid for gid, name in enumerate(_ORDER) if _char_from_glyph_name(name) is None][:10]


def test_state_caching_matches_uncached_output():
    glyph_ids = FALLBACK_GIDS * 3  # repeats, as real text does
    uncached = decode_glyph_run(FONT_BYTES, FONT_FILENAME, glyph_ids)
    cached = decode_glyph_run(FONT_BYTES, FONT_FILENAME, glyph_ids, state={})
    assert cached == uncached


def test_shared_state_reused_across_calls_matches_single_call():
    glyph_ids = FALLBACK_GIDS
    single_call = decode_glyph_run(FONT_BYTES, FONT_FILENAME, glyph_ids * 2)

    state = {}
    first = decode_glyph_run(FONT_BYTES, FONT_FILENAME, glyph_ids, state=state)
    second = decode_glyph_run(FONT_BYTES, FONT_FILENAME, glyph_ids, state=state)
    assert first + second == single_call

    # The whole point: repeat glyphs were served from the cache this
    # `state` dict built up on the first call, not re-rendered.
    assert set(FALLBACK_GIDS) <= set(state["decode_cache"].keys())


def test_shared_state_handles_distinct_glyph_subsets_without_cross_contamination():
    state = {}
    half_a, half_b = FALLBACK_GIDS[:5], FALLBACK_GIDS[5:]
    out_a = decode_glyph_run(FONT_BYTES, FONT_FILENAME, half_a, state=state)
    out_b = decode_glyph_run(FONT_BYTES, FONT_FILENAME, half_b, state=state)

    fresh_a = decode_glyph_run(FONT_BYTES, FONT_FILENAME, half_a)
    fresh_b = decode_glyph_run(FONT_BYTES, FONT_FILENAME, half_b)
    assert out_a == fresh_a
    assert out_b == fresh_b
