"""
Decodes PDF text typeset in a legacy Lisan al-Dawat desktop-publishing font
(Al-Fatemi, Al-Kanz, Kanz-al-Marjaan, Kanz-al-Yaqoot, Kanz-al-Lulu).

Some PDFs produced by older DTP tools embed a broken ToUnicode table for
these fonts: the Unicode value PyMuPDF reports per character does not match
the letter the glyph actually draws, so plain text extraction returns
unreadable, scrambled output even though the page renders correctly.

A document's actual embedded font is not always declared under one of these
five names, though - a font family can be renamed before it is installed and
typeset with, and real documents do this. Recognizing a font by name is only
a fast path here; `_font_uses_broken_tounicode` also recognizes the same bug
directly from the font's own content (a glyph's subsetter-preserved
PostScript name disagreeing with the PDF's ToUnicode value for it), so a
renamed font still gets decoded.

This module recovers the real text deterministically (no AI/LLM): for each
distinct glyph a PDF actually draws, it renders that glyph's shape from the
PDF's own embedded (sub-setted) copy of the font, and compares it against a
reference atlas of glyph shapes rendered from the *same font family's*
bundled, correctly-mapped copy in frontend/fonts/.

Arabic letters change shape by position in a word (isolated/initial/medial/
final). Many fonts only draw those shapes through contextual substitution
(OpenType GSUB) and never map most of them to a direct Unicode codepoint, so
looking up reference shapes by presentation-form codepoint (as earlier
versions of this module did) leaves many position-variants entirely missing
from the comparison set, forcing wrong matches. Instead, each base letter's
real shapes are obtained by actually shaping short test words through the
reference font with HarfBuzz (uharfbuzz) - the same substitution a real text
renderer performs - and rendering whatever glyph results.
"""

import io
import os
import re
import unicodedata
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

import freetype
import numpy as np
import uharfbuzz as hb
from fontTools import agl
from fontTools.ttLib import TTFont
from PIL import Image

from backend.quran_matcher import match_quran_citation
from backend.word_segmenter import repair_missing_word_breaks

# Font tools also append a dotted suffix to a "uniXXXX" name for a
# stylistic/positional alternate glyph (e.g. "uni062A.tall.init" for a tall
# initial teh) - the base letter is still the right read, so the suffix is
# allowed and ignored rather than making the whole name fail to match.
_UNI_NAME_RE = re.compile(r"^uni([0-9A-Fa-f]{4,6})(?:\..+)?$")

# Some fonts (confirmed for the Al-Fatemi subset embedded in real documents)
# pre-compose a few shapes as their own glyph and give that glyph a private-
# use-area name like "uniE812" - a literal, custom-invented codepoint with no
# standard Unicode meaning, which is why naively decoding it as chr(0xE812)
# renders as an unrelated CJK/box-drawing fallback glyph instead of the
# intended letters. Checked against this exact embedded font's own GSUB
# table (fontTools TTFont(...)["GSUB"]): uniE812/uniE814 are the ligature
# outputs of beh-initial+heh-medial and teh-initial+heh-medial respectively
# (OpenType lookup type 4), and uniE821/uniE822 are single-substitution
# stylistic alternates of damma and sukun (lookup type 8/1). uniE826 did not
# resolve to a Unicode input through GSUB, but renders as the same short
# diagonal stroke shape as fatha and sits in the same alternate-diacritic
# group as uniE821/uniE822, so it is decoded as a fatha alternate too.
_CUSTOM_PUA_LIGATURES = {
    "uniE811": "لمج",  # lam + meem + jeem ("لمج", e.g. in "المجد")
    "uniE812": "به",  # beh + heh ("به")
    "uniE813": "په",  # peh + heh ("په")
    "uniE814": "ته",  # teh + heh ("ته")
    "uniE815": "نه",  # noon + heh ("نه", e.g. in "نهيں")
    "uniE821": "ُ",  # damma (alternate form)
    "uniE822": "ْ",  # sukun (alternate form)
    "uniE824": "",  # repositioned dammatan mark (GSUB 'mset'); not a letter - drop rather than leak as a raw PUA codepoint
    "uniE825": "",  # repositioned shadda mark (GSUB 'mset'); not a letter - drop rather than leak as a raw PUA codepoint
    "uniE826": "َ",  # fatha (alternate form)
}


@lru_cache(maxsize=16)
def _embedded_glyph_order(embedded_font_bytes: bytes) -> Tuple[str, ...]:
    """
    The exact, ground-truth identity of each glyph in a *subsetted* embedded
    font: subsetting tools generally carry a glyph's original PostScript name
    forward untouched even when they renumber its glyph ID and even when the
    PDF's own ToUnicode table (and the font's cmap) is wrong. A name like
    "uniFE91" (or a standard name such as "space") names the letter exactly -
    no comparison or guessing needed, unlike shape-matching. Not every glyph
    in a subset carries such a name (some only ever had an auto-generated
    "glyphNNNNN" placeholder); those fall back to shape-matching instead.

    Returns an empty tuple - rather than raising - when `embedded_font_bytes`
    isn't actually a usable embedded font program. A PDF can reference a
    font by name without embedding it at all (e.g. a plain "ArialMT" used
    for a handful of Latin characters), in which case PyMuPDF's
    extract_font() returns empty bytes for that object; a damaged/partial
    font object is possible too. Such a candidate simply has no real glyph
    data to offer, so every comparison here should treat it as the
    emptiest possible candidate, never abort recovering every other,
    properly embedded legacy font in the same document - real documents
    routinely mix a genuinely embedded Al-Kanz/Kanz-al-Marjaan font with
    an unembedded standard font for a page number or a stray English word.
    """
    if not embedded_font_bytes:
        return ()
    try:
        tt = TTFont(io.BytesIO(embedded_font_bytes), lazy=True)
        return tuple(tt.getGlyphOrder())
    except Exception:
        return ()


def _char_from_glyph_name(name: str) -> Optional[str]:
    override = _CUSTOM_PUA_LIGATURES.get(name)
    if override is not None:
        return override
    m = _UNI_NAME_RE.match(name)
    if m:
        return chr(int(m.group(1), 16))
    cp = agl.AGL2UV.get(name)
    if cp is not None:
        return chr(cp)
    return None

FONTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "fonts")

# font-name substring (letters/digits only, lowercased) -> bundled reference ttf
LEGACY_FONTS = {
    "alfatemi": "Al-Fatemi.ttf",
    "alkanz": "Al-Kanz.ttf",
    "kanzalmarjaan": "Kanz-al-Marjaan.ttf",
    "kanzalyaqoot": "Kanz-al-Yaqoot.ttf",
    "kanzallulu": "Kanz-al-Lulu.ttf",
}

CANVAS = 64
_MIN_MATCH_SCORE = 0.30
_RENDER_PX = 80

# A shape-match whose winning score beats the best *different*-letter
# candidate by less than this is flagged low-confidence (see
# decode_glyph_run's docstring) - evidence-based: scanning every glyph
# actually used in a real document, every genuine ambiguity found (ہ/م, ب/م,
# ن/ذ, ه/غ, ھ/ه, ...) had a gap under 0.04, while ordinary, uncontested
# matches ran well clear of 0.05.
_LOW_CONFIDENCE_GAP = 0.05

# Harakat/diacritics are small, visually simple marks that tie with each
# other constantly (checked directly: flagging every near-tie unfiltered on
# a real document flagged ~1,900 spots, almost all of them a fatha/kasra- or
# sukun/shadda-style tie) - confusing one diacritic for another barely
# changes a word's meaning and swamps the signal that actually matters.
# Confidence flagging is restricted to candidates that involve a genuine
# consonant letter on *both* sides of the tie, which brings it down to the
# real, meaning-changing confusions this exists to catch.

# Sentinel pair marking a low-confidence stretch of decoded text, inserted
# only when a caller opts in (see decode_pdf_with_legacy_fonts's
# `flag_low_confidence`). Chosen from the Unicode Private Use Area, which
# never collides with real text or with this module's own PUA glyph-name
# overrides (those are all in the E8xx block, see _CUSTOM_PUA_LIGATURES) -
# ordinary non-whitespace characters, so they ride unchanged through every
# later text-level step (geometric space insertion, _fix_known_misdecodes,
# NFKC normalization, convert_text's rule substitutions, page joining) and
# are stripped back out, converted to position data, only once the final
# user-facing text is assembled.
_LOW_CONF_START = "\ue050"
_LOW_CONF_END = "\ue051"

# Letters that connect only to a PRECEDING letter (never to the one after):
# they have just an isolated form and a final form, never initial/medial.
NON_JOINING_LETTERS = set("اآأؤإدذرزژڈڑوےۓةں")
# A lone hamza never joins on either side.
ISOLATED_ONLY_LETTERS = set("ء")
# Everything else plausible is a dual-joining consonant with 4 position forms.
JOINING_LETTERS = set("بتثجحخسشصضطظعغفقكلمنهيئپٹچکگھہۂی")

# Harakat / diacritics and punctuation/symbols are not positional in the same
# way; they are looked up directly by codepoint (including presentation-form
# codepoints where a font maps them), as in the earlier version of this file.
#
# The ASCII punctuation/symbol characters in this range (space, comma,
# colon, parentheses, ...) do occasionally turn up as an unnamed glyph in
# these fonts and need a shape reference the same way Arabic punctuation
# does. A-Z, a-z and 0-9 are deliberately left out, though: real Latin
# letters/digits drawn by these fonts always carry their own standard
# PostScript glyph name (e.g. "l", "w", "a", "seven") and are decoded by
# the fast exact-name path in decode_glyph_run, never reaching shape-
# matching at all - so a glyph that *does* reach shape-matching can never
# legitimately be one of them. Rendering them into this atlas anyway once
# let an unnamed Lisan al-Dawat/Urdu ligature glyph with no genuine match
# in the atlas (e.g. a font's own "نا"/"کے"-style combined-letter glyph)
# spuriously best-match a Latin letter's silhouette instead - e.g. Kanz-
# al-Marjaan's glyph01020 scoring 0.608 against "L" while every real
# Arabic candidate scored under 0.52 - stamping a stray Latin letter into
# otherwise pure Lisan al-Dawat prose ("سیدنا" decoding as "سیدL").
_HARAKAT = "ًٌٍَُِّْٰ"
_PUNCT_AND_TATWEEL = "ـ،؛؟" + "".join(
    chr(c) for c in range(0x0020, 0x007F) if not chr(c).isalnum()
)

# Only base letters that actually occur in Arabic/Urdu/Lisan-al-Dawat text.
# Deliberately excludes other Arabic-script languages' extra letters (Sindhi,
# Pashto, Uyghur, Kazakh, Kurdish, ...): those are visually close to plausible
# letters (an extra ring or dot) and, left in, win false-positive matches
# against anti-aliasing noise far more often than they're ever actually used.
_PLAUSIBLE_BASE_LETTERS = set(
    "ءآأؤإئابةتثجحخ"
    "دذرزسشصضطظعغـف"
    "قكلمنهوىي"  # standard Arabic letters + tatweel
    "ًٌٍَُِّْٰ"  # harakat
    "پٹچڈڑژکگںھہۂیےۓ"  # Urdu extensions: peh,tteh,tcheh,ddal,rreh,jeh,keheh,gaf,noon ghunna,heh goal/doachashmee,farsi yeh,yeh barree
    "،؛؟"  # Arabic comma/semicolon/question mark
)
CONSONANT_LETTERS = sorted(_PLAUSIBLE_BASE_LETTERS - set(_HARAKAT) - set(_PUNCT_AND_TATWEEL))
_CONSONANT_SET = frozenset(CONSONANT_LETTERS)

_PLAUSIBLE_CODEPOINTS = set(ord(c) for c in _PLAUSIBLE_BASE_LETTERS) | set(range(0x0020, 0x007F))


def _is_plausible(cp: int) -> bool:
    if cp in _PLAUSIBLE_CODEPOINTS:
        return True
    if cp < 0xFB00:
        return False
    decomposed = unicodedata.normalize("NFKC", chr(cp))
    return all(ord(ch) in _PLAUSIBLE_CODEPOINTS for ch in decomposed)


# Codepoint-lookup reference set, used only for harakat/punctuation/tatweel
# (and as a fallback), same approach as the earlier version of this module.
_SYMBOL_REF_CODEPOINTS = [
    cp for cp in (
        [ord(c) for c in _HARAKAT]
        + [ord(c) for c in _PUNCT_AND_TATWEEL]
        + list(range(0xFB50, 0xFE00))
        + list(range(0xFE70, 0xFF00))
    )
    if _is_plausible(cp)
]


def match_font_key(font_name: str) -> Optional[str]:
    """
    Returns the bundled reference ttf filename if font_name is a known legacy
    font. DTP tools are inconsistent about separators in embedded font names
    - the same font turns up as "Al-Kanz", "AlKanz", "Al_Kanz" or "Al Kanz"
    across different documents - so both sides of the comparison are reduced
    to bare letters/digits before matching, instead of only normalizing
    spaces/underscores to hyphens (which still misses a name with no
    separators at all, e.g. "KanzalLulu").
    """
    name = re.sub(r"[^a-z0-9]", "", (font_name or "").lower())
    for key, filename in LEGACY_FONTS.items():
        if key in name:
            return filename
    return None


def _render_glyph_bitmap(face: "freetype.Face", gid: int) -> np.ndarray:
    """
    Renders glyph `gid`, uniformly scaled (up or down, aspect preserved) so
    its own bounding box fills most of the canvas, and centered on its own
    center of mass rather than its bounding-box center. Two independently
    rendered copies of "the same" glyph shape - from different font files,
    at different native sizes, with slightly different ink spread - land at
    comparable scale and position this way, which a bounding-box-only fit
    does not guarantee.
    """
    canvas = np.zeros((CANVAS, CANVAS), dtype=np.float32)
    try:
        face.load_glyph(gid, freetype.FT_LOAD_RENDER)
    except Exception:
        return canvas
    bm = face.glyph.bitmap
    w, h = bm.width, bm.rows
    if w == 0 or h == 0:
        return canvas
    arr = np.frombuffer(bytes(bm.buffer), dtype=np.uint8).reshape(h, w).astype(np.float32) / 255.0
    pad = 8
    scale = min((CANVAS - pad) / w, (CANVAS - pad) / h)
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    img = Image.fromarray((arr * 255).astype(np.uint8)).resize((nw, nh), Image.LANCZOS)
    arr = np.clip(np.asarray(img).astype(np.float32) / 255.0, 0.0, 1.0)

    total = arr.sum()
    if total <= 0.5:
        return canvas
    ys, xs = np.mgrid[0:nh, 0:nw]
    cy = float((ys * arr).sum() / total)
    cx = float((xs * arr).sum() / total)
    oy = int(round(CANVAS / 2 - cy))
    ox = int(round(CANVAS / 2 - cx))

    y0s, y0d = max(0, -oy), max(0, oy)
    x0s, x0d = max(0, -ox), max(0, ox)
    hh = min(nh - y0s, CANVAS - y0d)
    ww = min(nw - x0s, CANVAS - x0d)
    if hh > 0 and ww > 0:
        canvas[y0d:y0d + hh, x0d:x0d + ww] = arr[y0s:y0s + hh, x0s:x0s + ww]
    return canvas


def _span_is_latinish(chars: list) -> bool:
    """
    True when a span's own PDF-reported codepoints are predominantly ASCII
    Latin letters/digits rather than Arabic/Lisan-al-Dawat script. A DTP
    tool can genuinely draw an auto-inserted field (e.g. a page number) from
    a *different* embedded font object than the hand-typed label text right
    next to it on the very same physical printed line (confirmed on a real
    document: a page-footer line "ص1 من4" where the Arabic label glyphs and
    the Latin-named digit glyphs are each only correctly resolvable against
    one specific one of two same-size candidate font objects, and that
    object differs between the label and the digits) - so a continuity hint
    gathered from one kind of content must never be handed to the other.
    """
    real_chars = [c for c in chars if c[0] and c[0] != 32]
    if not real_chars:
        return False
    latin_count = sum(
        1 for c in real_chars if 0x0041 <= c[0] <= 0x024F or 0x0030 <= c[0] <= 0x0039
    )
    return latin_count / len(real_chars) > 0.5


def _span_is_digit_only(chars: list) -> bool:
    """
    True when every one of this span's own PDF-reported codepoints (space
    aside) is a digit - as opposed to a letter, punctuation, or an
    undecodable sentinel such as the Unicode replacement character.

    A digit glyph's reported codepoint is exactly the one case where
    `_span_is_latinish` above cannot be trusted to mean what it normally
    means: confirmed on a real document where a numbered-list marker's "1."
    is genuinely a Lisan al-Dawat/Arabic-Indic "١." in the font that
    actually drew it, not the literal ASCII "1." its own reported codepoint
    says - so classifying it as "Latin content" and handing it a Latin-text
    anchor (correctly discriminating for actual English prose elsewhere on
    the very same line) picked the wrong one of two font objects that
    otherwise tied. A letter's reported codepoint does not have this
    problem (a reported "x" is never secretly some other letter instead),
    and neither does an undecodable sentinel like the replacement character
    (confirmed on another real document: a dedicated heh-reh ligature glyph
    with no ToUnicode entry at all, reported as exactly that sentinel,
    whose correct font object *is* only findable through this same
    continuity - see `_resolve_xref`'s docstring). Only the digit case is
    excluded here, from being anchor-worthy evidence and from looking one
    up, falling back to this module's plain, pre-existing tie-break either
    way.
    """
    real_chars = [c for c in chars if c[0] and c[0] != 32]
    if not real_chars:
        return False
    return all(unicodedata.category(chr(c[0])) in ("Nd", "No", "Nl") for c in real_chars)


def _shape(font: "hb.Font", word: str) -> List[Tuple[int, int]]:
    """Shapes `word` through HarfBuzz, returns [(glyph_id, source_char_index), ...]."""
    buf = hb.Buffer()
    buf.add_str(word)
    buf.guess_segment_properties()
    hb.shape(font, buf)
    return [(info.codepoint, info.cluster) for info in buf.glyph_infos]


def _position_variants(letter: str, neighbor_a: str, neighbor_b: str) -> Dict[str, str]:
    """Returns {form_name: word} test words that place `letter` in each of its
    real position forms, flanked by generic joining neighbor letters."""
    left = neighbor_b if letter == neighbor_a else neighbor_a
    right = neighbor_a if letter == neighbor_b else neighbor_b
    if letter in ISOLATED_ONLY_LETTERS:
        return {"isolated": letter}
    if letter in NON_JOINING_LETTERS:
        return {"isolated": letter, "final": left + letter}
    return {
        "isolated": letter,
        "initial": letter + right,
        "final": left + letter,
        "medial": left + letter + right,
    }


# A handful of Urdu-extension letters (e.g. noon ghunna, heh goal/
# doachashmee) are missing from this one bundled reference font outright -
# it has no glyph for them at all, not just an unreliable shape - so no
# amount of shape-matching against its own glyphs can ever find them.
# Letters entirely absent from the primary font fall back to this one,
# which is known to cover the full Lisan al-Dawat letter repertoire, so
# the atlas still gets a usable (if slightly less exact) shape for them.
_ATLAS_FALLBACK_FONT = "Al-Fatemi.ttf"


def _build_atlas_entries(font_filename: str, letters: List[str]) -> Tuple[List[str], List[np.ndarray], set]:
    font_path = os.path.join(FONTS_DIR, font_filename)
    with open(font_path, "rb") as f:
        font_bytes = f.read()

    face = freetype.Face(font_path)
    face.set_pixel_sizes(0, _RENDER_PX)

    hb_face = hb.Face(font_bytes)
    hb_font = hb.Font(hb_face)

    labels: List[str] = []
    vectors: List[np.ndarray] = []
    found_letters = set()

    neighbor_a, neighbor_b = "ل", "م"
    for letter in letters:
        variants = _position_variants(letter, neighbor_a, neighbor_b)
        for form, word in variants.items():
            target_index = word.index(letter)
            try:
                shaped = _shape(hb_font, word)
            except Exception:
                continue
            match = next((gid for gid, cluster in shaped if cluster == target_index), None)
            if match is None or match == 0:
                continue
            bmp = _render_glyph_bitmap(face, match)
            if bmp.sum() <= 0.5:
                continue
            labels.append(letter)
            vectors.append(bmp.flatten())
            found_letters.add(letter)
    return labels, vectors, found_letters


# A ligature candidate this similar to a letter that has NO other way to be
# represented at all (see `protect_vectors` below) is treated as almost
# certainly that letter's own real shape under a different, coincidentally-
# matching label, not a genuine second meaning for that glyph - so it is
# left out rather than risk ever outscoring the one candidate a real
# occurrence of that letter depends on. This is deliberately a much tighter
# threshold than `_MIN_MATCH_SCORE`: that threshold decides whether a glyph
# being decoded has *any* usable match at all; this one only ever excludes a
# brand-new candidate, and should fire solely on near-duplicate shapes, not
# ordinary visual similarity between genuinely different letters.
_PROTECTED_MATCH_THRESHOLD = 0.93


def _build_ligature_entries(
    font_filename: str, protect_vectors: Optional[List[np.ndarray]] = None
) -> Tuple[List[str], List[np.ndarray]]:
    """
    These Nastaliq-influenced Lisan al-Dawat fonts draw a great many ordered
    pairs of letters (با، تا، سی، نا، لج، كل، گھ, ...) as one pre-composed
    glyph rather than two separately-joined letters - the same way classic
    "lam-alif" is a single glyph in ordinary Arabic typesetting, just
    extended far beyond that one pair here. An earlier version of this
    function only tested each consonant followed by alif specifically
    (found by tracing one reported bug, "سیدنا" decoding as "سیدL"/"سیدھ"),
    which fixed that exact pair but left every *other* such pair with
    exactly the same underlying problem: the single-consonant atlas built
    above has no entry for a two-letter ligature at all (it only ever tests
    one letter at a time), so a glyph like this has no genuinely correct
    candidate to match and silently lands on whichever unrelated single
    letter or stray symbol happens to score highest by coincidence - a new
    wrong letter for every new ligature pair a fresh document happens to use.

    Rather than patch one more specific pair at a time, every ordered pair
    of plausible letters is tried here. A pair shaping to a single glyph,
    with nothing else involved, is this font's own declaration that it has
    a dedicated combined glyph for exactly that pair - so each hit is added
    to the atlas labeled with the full two-character string, closing the
    whole class of bug at once instead of one reported pair at a time.

    Extending this same sweep to three-letter runs (to catch whole-word
    pre-composed glyphs like Kanz-al-Lulu's "گلا") was tried and reverted:
    a full three-letter sweep (132,651 combinations) does find real
    whole-chunk glyphs, but across the full combination space it also
    reliably turns up combinations that collapse to a single glyph in
    HarfBuzz's output - in isolation, exactly the same test already proven
    safe at two letters - without that being a real, dedicated ligature the
    font's designer intended; it is some other shape (observed: a generic,
    visually nondescript composite) that then coincidentally outscores a
    real, already-correct match elsewhere in an unrelated real document.
    Confirmed by a direct regression diff against known-good sample output
    both with and without flanking the candidate by neighbor letters (to
    test contextual ligatures too): "سحئي" corrupted to "خهـئي", "تمين"
    corrupted to "تميطط", "سبهو" corrupted to "سظظو", among others, none of
    them anywhere near the three-letter chunk the sweep was meant to add.
    `protect_vectors` only guards a newly found candidate against the
    *known* fallback-font stand-ins and (if this were reinstated)
    already-confirmed shorter entries - it cannot anticipate every
    already-correct real single/pair-letter match a brand-new, unvetted
    three-letter candidate might coincidentally outscore, so the blind
    combinatorial sweep that works at length two is not safe to extend to
    length three without some independent way to tell a genuine dedicated
    ligature apart from an incidental one-glyph collapse.

    `protect_vectors`, when given, are reference shapes for letters this
    font cannot represent through HarfBuzz shaping *at all* (e.g. Al-Kanz
    has no reachable glyph for "ے" under any input text, confirmed by
    trying it after every other letter), already filled in from a
    different bundled font as the only available stand-in. Real documents
    draw such a letter constantly despite the gap - a document's own
    glyph for it is simply never reached via this font's own cmap/GSUB -
    so it still needs to win its match every time. A newly found ligature
    candidate whose own rendered shape is a near-duplicate of one of these
    is, in every case actually traced so far, the SAME real glyph the
    document draws for that missing letter, coincidentally also reachable
    by shaping some unrelated two-letter sequence through this font - not
    a second, genuinely different glyph. Adding it anyway would let a
    newer, exact-same-font-rendered entry edge out the one unavoidably
    approximate (cross-font) entry a real, extremely common letter like
    "ے" depends on for every single occurrence (confirmed happening to
    "ے" itself: it lost to a new, coincidentally near-identical "سس"
    candidate, turning "فرماوے" into "فرماوسس" throughout a real document).
    """
    font_path = os.path.join(FONTS_DIR, font_filename)
    with open(font_path, "rb") as f:
        font_bytes = f.read()

    face = freetype.Face(font_path)
    face.set_pixel_sizes(0, _RENDER_PX)
    hb_face = hb.Face(font_bytes)
    hb_font = hb.Font(hb_face)

    protect_matrix = None
    protect_norms = None
    if protect_vectors:
        protect_matrix = np.stack(protect_vectors)
        protect_norms = np.linalg.norm(protect_matrix, axis=1) + 1e-6

    labels: List[str] = []
    vectors: List[np.ndarray] = []
    for first in CONSONANT_LETTERS:
        for second in CONSONANT_LETTERS:
            word = first + second
            try:
                shaped = _shape(hb_font, word)
            except Exception:
                continue
            if len(shaped) != 1:
                continue
            gid = shaped[0][0]
            if gid == 0:
                continue
            bmp = _render_glyph_bitmap(face, gid)
            if bmp.sum() <= 0.5:
                continue
            vec = bmp.flatten()
            if protect_matrix is not None:
                sims = (protect_matrix @ vec) / (protect_norms * (np.linalg.norm(vec) + 1e-6))
                if float(np.max(sims)) >= _PROTECTED_MATCH_THRESHOLD:
                    continue
            labels.append(word)
            vectors.append(vec)
    return labels, vectors


@lru_cache(maxsize=8)
def _reference_atlas(font_filename: str) -> Tuple[Tuple[str, ...], np.ndarray, np.ndarray]:
    labels, vectors, found_letters = _build_atlas_entries(font_filename, CONSONANT_LETTERS)

    missing_letters = [l for l in CONSONANT_LETTERS if l not in found_letters]
    fallback_vectors: List[np.ndarray] = []
    if missing_letters and font_filename != _ATLAS_FALLBACK_FONT:
        fallback_labels, fallback_vectors, _ = _build_atlas_entries(_ATLAS_FALLBACK_FONT, missing_letters)
        labels.extend(fallback_labels)
        vectors.extend(fallback_vectors)

    ligature_labels, ligature_vectors = _build_ligature_entries(font_filename, fallback_vectors)
    labels.extend(ligature_labels)
    vectors.extend(ligature_vectors)

    face = freetype.Face(os.path.join(FONTS_DIR, font_filename))
    face.set_pixel_sizes(0, _RENDER_PX)

    # Harakat, punctuation and tatweel: looked up directly by codepoint, as
    # these are not meaningfully positional the way consonants are.
    for cp in _SYMBOL_REF_CODEPOINTS:
        idx = face.get_char_index(cp)
        if idx == 0:
            continue
        bmp = _render_glyph_bitmap(face, idx)
        if bmp.sum() <= 0.5:
            continue
        labels.append(unicodedata.normalize("NFKC", chr(cp)))
        vectors.append(bmp.flatten())

    matrix = np.stack(vectors)
    norms = np.linalg.norm(matrix, axis=1) + 1e-6
    return tuple(labels), matrix, norms


def decode_glyph_run(
    embedded_font_bytes: bytes,
    font_filename: str,
    glyph_ids: List[int],
    *,
    state: Optional[dict] = None,
    return_segments: bool = False,
):
    """
    glyph_ids: glyph indices as drawn, in reading order, for text sharing one
    embedded (sub-setted) font. Returns decoded, NFKC-normalized text (or,
    with `return_segments=True`, a `(text, segments)` pair - see below).

    Each glyph is decoded by its own embedded PostScript name first (exact,
    not a guess); shape-matching against the reference atlas only covers the
    minority of glyphs whose name was never meaningfully set.

    `state`, if given, is a plain dict the caller keeps and passes back in on
    every call that shares the same embedded font (one dict per PDF xref,
    reused across every span/page that draws from it). A document redraws
    the same few hundred distinct glyphs over and over, so without this a
    multi-page scan rebuilds the FreeType face and redoes every glyph's
    shape-match render+compare from scratch on every single call - the
    actual cost behind this decode occasionally running long enough to hit
    Vercel's function timeout. With `state`, the face is built once and
    each glyph's already-decided character is cached by glyph id, so repeat
    occurrences (the overwhelming majority in real text) are a dict lookup
    instead of a re-render. Output is identical either way; omit `state`
    for a one-off call (e.g. a test) and it behaves exactly as before.

    `return_segments=True` additionally returns `segments`, a list the same
    length as `glyph_ids` giving the (NFKC-normalized) text each individual
    glyph contributed - "" for one that contributed nothing (a ligature's
    skipped second half, or a glyph whose shape never matched). This exists
    so a caller can insert a word-break at a specific glyph boundary
    *without* ever splitting `glyph_ids` itself into separate calls: this
    font represents some single letters (e.g. "ٹ") as more than one
    physical glyph shape that only resolves correctly when matched as one
    contiguous run (confirmed: splitting such a pair into two separate
    decode_glyph_run calls, even with no space inserted at all, silently
    turned "ٹ" into "طط" in a real document) - so the full, real glyph
    sequence a line was actually drawn with must always reach this function
    in one call; `segments` lets a caller recover *where* in the result each
    input glyph's contribution landed, entirely after the fact.

    With `return_segments=True`, also returns `low_confidence`, a list the
    same length as `glyph_ids` of bools: True wherever a glyph was resolved
    by shape-matching (not an exact embedded-name lookup) and the winning
    letter's score beat the best *different*-letter candidate by less than
    `_LOW_CONFIDENCE_GAP` - a real, measured risk, not a hypothetical one:
    scanning every glyph actually used in a real document found several
    genuinely different letters (ہ/م, ب/م, ن/ذ, ه/غ, ھ/ه) scoring this close,
    well above `_MIN_MATCH_SCORE`, so the decoder was confidently printing a
    letter that may well be wrong. Raising the render resolution does not
    fix this (checked directly - some of these pairs flip which one wins at
    higher resolution), so a caller that cares should surface the
    uncertainty rather than trust a close win.
    """
    if state is None:
        state = {}

    if "glyph_order" not in state:
        try:
            state["glyph_order"] = _embedded_glyph_order(embedded_font_bytes)
        except Exception:
            state["glyph_order"] = ()
    glyph_order = state["glyph_order"]
    decode_cache: Dict[int, str] = state.setdefault("decode_cache", {})

    chars: List[str] = []
    segments: List[str] = []
    low_confidence: List[bool] = []
    low_conf_cache: Dict[int, bool] = state.setdefault("low_conf_cache", {})
    for gid in glyph_ids:
        if gid is None or gid < 0:
            # No separate glyph was drawn for this character slot: the
            # preceding glyph was a pre-composed ligature (e.g. "meem+hah"
            # drawn as one shape) and this is its second half, carried only
            # for the text layer. It is never a real space - every such
            # slot in this font has a genuine letter's codepoint, never 0x20 -
            # so skip it rather than splitting the word with a space.
            segments.append("")
            low_confidence.append(False)
            continue

        if 0 <= gid < len(glyph_order):
            ch = _char_from_glyph_name(glyph_order[gid])
            if ch is not None:
                chars.append(ch)
                segments.append(ch)
                low_confidence.append(False)
                continue

        if gid in decode_cache:
            cached = decode_cache[gid]
            if cached:
                chars.append(cached)
            segments.append(cached)
            low_confidence.append(low_conf_cache.get(gid, False))
            continue

        if "face" not in state:
            state["labels"], state["matrix"], state["norms"] = _reference_atlas(font_filename)
            try:
                face = freetype.Face(io.BytesIO(embedded_font_bytes))
                face.set_pixel_sizes(0, _RENDER_PX)
            except Exception:
                # This span's resolved font object has no usable glyph
                # outlines at all (same "named but not really embedded"
                # case _embedded_glyph_order guards against above) - every
                # glyph in this run is undecidable by shape, not a crash.
                face = None
            state["face"] = face
        face = state["face"]
        labels, matrix, norms = state["labels"], state["matrix"], state["norms"]

        if face is None:
            decode_cache[gid] = ""
            low_conf_cache[gid] = False
            segments.append("")
            low_confidence.append(False)
            continue

        bmp = _render_glyph_bitmap(face, gid)
        is_low_conf = False
        if bmp.sum() <= 0.5:
            result = " "  # blank glyph: a real space/kashida spacer the font drew
        else:
            vec = bmp.flatten()
            sims = (matrix @ vec) / (norms * (np.linalg.norm(vec) + 1e-6))
            best = int(np.argmax(sims))
            result = labels[best] if sims[best] >= _MIN_MATCH_SCORE else ""
            if result and any(ch in _CONSONANT_SET for ch in result):
                order = np.argsort(-sims)
                for idx in order:
                    if labels[idx] != result:
                        if (
                            sims[best] - sims[idx] < _LOW_CONFIDENCE_GAP
                            and any(ch in _CONSONANT_SET for ch in labels[idx])
                        ):
                            is_low_conf = True
                        break

        decode_cache[gid] = result
        low_conf_cache[gid] = is_low_conf
        if result:
            chars.append(result)
        segments.append(result)
        low_confidence.append(is_low_conf)

    text = unicodedata.normalize("NFKC", "".join(chars))
    if not return_segments:
        return text
    segments = [unicodedata.normalize("NFKC", s) if s else "" for s in segments]
    return text, segments, low_confidence


_MISDECODE_FIXES = [
    # A noon-ghunna (ں) glyph in some Al-Kanz documents shape-matches, letter
    # by letter, to "ث" then "م" (score just above the match threshold)
    # instead. Real text never spells a standalone "ثم" ("then") glued
    # directly onto the end of the previous word with no space - every
    # glued occurrence actually seen across real documents (چهوثم, هاثم,
    # جهاثم, گيهوثم, ...) reads correctly as that word ending in ں instead
    # (چهوں/ہاں/جہاں/گيهوں). A genuine, separate "ثم" is always preceded by
    # a space, so this only ever touches the mis-decoded, glued case.
    (re.compile(r"(?<=\S)ثم"), "ں"),
]


def strip_low_confidence_markers(text: str) -> "Tuple[str, List[List[int]]]":
    """
    Removes the `_LOW_CONF_START`/`_LOW_CONF_END` sentinel pairs a
    `flag_low_confidence=True` decode leaves in its text (see
    `decode_pdf_with_legacy_fonts`'s docstring), returning the clean text
    plus a list of `[start, end]` character spans - offsets into the
    *clean* text, not the marked-up one - covering what was between each
    pair. A caller applies this once, after every other text-level step
    (space insertion, _fix_known_misdecodes, convert_text's rule
    substitutions, ...) a document's text normally goes through, so the
    spans always land on the actual positions of the final text a reader
    sees, however much those steps changed the text's length along the
    way. A no-op (returns the text unchanged, with no spans) for text with
    no markers in it.
    """
    if _LOW_CONF_START not in text:
        return text, []
    out: List[str] = []
    spans: List[List[int]] = []
    open_start: Optional[int] = None
    for ch in text:
        if ch == _LOW_CONF_START:
            open_start = len(out)
        elif ch == _LOW_CONF_END:
            if open_start is not None:
                spans.append([open_start, len(out)])
                open_start = None
        else:
            out.append(ch)
    return "".join(out), spans


def _fix_known_misdecodes(text: str) -> str:
    """Narrow, evidence-backed corrections for specific glyphs this module's
    shape-matching atlas has been observed to consistently mis-resolve."""
    for pattern, repl in _MISDECODE_FIXES:
        text = pattern.sub(repl, text)
    return text


def _font_uses_broken_tounicode(
    glyph_order: Tuple[str, ...], samples: List[Tuple[int, int]]
) -> bool:
    """
    Content-based (not font-name-based) detection of this module's target
    bug: a PDF whose embedded font draws a glyph whose own identity (its
    subsetter-preserved PostScript glyph name, e.g. "uni0628") disagrees
    with what the PDF's ToUnicode table claims that glyph means.

    Font-family-name matching (`match_font_key`) only recognizes a known
    LSD font under its original name - but anyone can rename a font family
    before installing and typesetting with it, and plenty of real
    documents do. This check instead looks at what the font itself and the
    PDF disagree about, so it finds the exact same bug regardless of what
    the font happens to be called.

    `samples`: (reported_unicode_codepoint, glyph_id) pairs actually drawn
    in the document (deduplicated by glyph id by the caller).
    """
    checked = 0
    mismatched = 0
    for cp, gid in samples:
        if not (0 <= gid < len(glyph_order)):
            continue
        named = _char_from_glyph_name(glyph_order[gid])
        if not named or len(named) != 1 or named.isspace():
            continue  # this glyph's name gives no independent opinion
        checked += 1
        if ord(named) != cp:
            mismatched += 1
        if checked >= 40:
            break
    # Enough real letters have to disagree, not just one stray mark, to
    # call a whole font object broken rather than a one-off PDF quirk.
    return checked >= 6 and mismatched / checked >= 0.4


def _canonical_font_name(raw_name: str, known_names) -> str:
    """
    page.get_texttrace()'s per-span `font` field is silently truncated by
    PyMuPDF for a long font name (observed cut to 24 bytes), while
    page.get_fonts() reports that same font's real, untruncated name. Every
    dict below is keyed by the real name, so a truncated span name is a
    lookup miss - not an error, just a quiet `None`/empty-tuple default -
    which routes every single span drawn in that font past legacy decoding
    entirely, as if the font were never recognized as legacy at all. Recovers
    the real name when the truncated one is an unambiguous prefix of exactly
    one known name; otherwise returns it unchanged (an untruncated name is
    already an exact match and returned immediately above).
    """
    if raw_name in known_names:
        return raw_name
    matches = [n for n in known_names if n.startswith(raw_name)]
    if len(matches) == 1:
        return matches[0]
    return raw_name


def decode_pdf_with_legacy_fonts(
    file_bytes: bytes,
    flag_low_confidence: bool = False,
    return_lines: bool = False,
):
    """
    Reconstructs a PDF's text when any page uses a known legacy LSD font,
    by glyph-shape matching instead of trusting the PDF's own (possibly
    broken) ToUnicode table. Returns None if no legacy font is present, so
    callers can fall back to normal extraction for ordinary documents.

    `flag_low_confidence=True` wraps every low-confidence shape-matched
    stretch of text (see decode_glyph_run's docstring) in a pair of
    sentinel characters (`_LOW_CONF_START`/`_LOW_CONF_END`) instead of
    leaving the returned text exactly as before. These are ordinary,
    non-whitespace Private Use Area characters, chosen so they ride
    unchanged through every later text-level step this module and its
    callers already apply (geometric space insertion above, the
    `_fix_known_misdecodes` regex, NFKC normalization, a rules-based
    find/replace pass such as converter_engine.convert_text, page joining)
    without needing any of those steps to know about them - a caller wants
    this only occasionally (to surface uncertainty to a reader), so this
    defaults to off and costs nothing extra when unused.

    `return_lines=True` additionally returns, alongside the usual flat
    text, a `pages_lines: List[List[dict]]` - one entry per PDF page
    (always, even a blank one, so a caller can zip it 1:1 against its own
    per-page loop), each a list of `{"text", "font_size", "bold",
    "italic", "bbox"}` dicts, one per physical printed line in that page's
    own top-to-bottom order. This lets a caller that needs per-line layout
    metadata (e.g. a "keep original layout" export) pair correctly-decoded
    text with geometry it derives itself, instead of trusting PyMuPDF's
    own (for these fonts, unreliable) per-span text directly. A line whose
    cluster touches Quranic-font text is NOT run through the
    citation-snapping match below (see the comment at its one call site):
    unlike the flat per-page text, a per-line record has no single
    original line to attach a multi-line citation match to, so it keeps
    its own best-effort glyph decode instead.
    """
    import fitz

    doc = fitz.open(stream=file_bytes, filetype="pdf")
    try:
        font_bytes_cache: Dict[int, bytes] = {}

        # --- Pre-scan: for each distinct (subset-tag-stripped) font name
        # actually drawn anywhere in the document, decide whether it needs
        # this module's decoding at all, and which bundled atlas its rare
        # unnamed/custom glyphs should shape-match against - before
        # committing to the (expensive) per-page decode pass below.
        # get_texttrace() is called once per page here and the result kept,
        # rather than recomputed in the decode pass below.
        #
        # A DTP tool can embed several distinct font objects under the same
        # declared name - typically the real, full glyph set plus small
        # dedicated leftover objects (sometimes holding nothing but a lone
        # space glyph, genuinely used just for spacing runs, not unused
        # debris). Classification only needs one representative object per
        # name, so the richest (most glyphs) candidate is used for that;
        # which exact object a given span's own glyph indices actually
        # belong to is instead decided per span in `_resolve_xref` below,
        # since the two real objects behind one name can each be the
        # correct answer for different spans.
        clean_name_to_xrefs: Dict[str, set] = {}
        sample_by_name: Dict[str, List[Tuple[int, int]]] = {}
        page_tt_cache: List[list] = []
        _SAMPLE_CAP = 60

        for page in doc:
            for f in page.get_fonts():
                clean = re.sub(r"^[A-Z]{6}\+", "", f[3])
                clean_name_to_xrefs.setdefault(clean, set()).add(f[0])
            tt = page.get_texttrace()
            page_tt_cache.append(tt)
            for span in tt:
                chars = span.get("chars", [])
                if not chars:
                    continue
                font_name = _canonical_font_name(span.get("font", ""), clean_name_to_xrefs.keys())
                samples = sample_by_name.setdefault(font_name, [])
                if len(samples) < _SAMPLE_CAP:
                    for c in chars:
                        if c[1] is not None and c[1] >= 0 and c[0]:
                            samples.append((c[0], c[1]))
                            if len(samples) >= _SAMPLE_CAP:
                                break

        # font_name -> atlas filename to use, or None if this name is an
        # ordinary (non-legacy) font whose own text should just be trusted.
        font_decision: Dict[str, Optional[str]] = {}
        for font_name, xrefs in clean_name_to_xrefs.items():
            if font_name not in sample_by_name:
                continue  # this font object was never actually drawn on any page
            for x in xrefs:
                if x not in font_bytes_cache:
                    font_bytes_cache[x] = doc.extract_font(x)[3]
            # The richest candidate is the best single representative of
            # "this font family" for classification (a 2-glyph space-only
            # object tells us nothing about whether the family is legacy).
            rep_xref = max(xrefs, key=lambda x: len(_embedded_glyph_order(font_bytes_cache[x])))

            atlas = match_font_key(font_name)
            if atlas:
                font_decision[font_name] = atlas
                continue

            glyph_order = _embedded_glyph_order(font_bytes_cache[rep_xref])
            if _font_uses_broken_tounicode(glyph_order, sample_by_name[font_name]):
                # Recognized as broken by content, not by name (e.g. a known
                # LSD font a user renamed before installing it). Most of its
                # text still decodes exactly via each glyph's own name
                # regardless; only the rare unnamed/custom glyph needs the
                # shape-match fallback, so any bundled atlas is an adequate
                # stand-in since there is no real hint which family this is.
                font_decision[font_name] = next(iter(LEGACY_FONTS.values()))
            else:
                font_decision[font_name] = None  # ordinary font: trust PyMuPDF's own text

        if not any(v is not None for v in font_decision.values()):
            return (None, None) if return_lines else None

        # Defensive self-check against the exact bug class _canonical_font_name
        # fixes: a font drawn with real text (it has samples) but absent from
        # clean_name_to_xrefs (built from page.get_fonts()) means some other
        # name mismatch neither that helper nor the checks below catch is
        # silently routing this font's text past legacy decoding entirely -
        # with no exception, no empty result, nothing a user-facing error
        # could ever surface. Logged so a server log is what catches the next
        # version of this, not a user reporting unreadable output.
        for _fn, _samples in sample_by_name.items():
            if _fn not in clean_name_to_xrefs and len(_samples) >= 5:
                print(
                    f"legacy_font_decoder: font {_fn!r} drawn with "
                    f"{len(_samples)} sampled chars has no matching font "
                    f"object from page.get_fonts() - its text will bypass "
                    f"legacy decoding entirely."
                )

        def _score_xref_candidates(font_name: str, chars: list) -> Tuple[Optional[int], float, List[int], bool]:
            """
            Scores every embedded font object sharing `font_name` against
            this specific span's own glyph indices, without any tie-break -
            `_resolve_xref` below applies the tie-break and is the only
            other caller. Split out so a cluster's spans can be scanned
            once, ahead of resolving any of them, to find one with real,
            *discriminating* positive evidence for that cluster's physical
            line (see `_resolve_xref`'s docstring for why that matters).

            Returns (best_xref, best_score, pool_xrefs, is_unique).
            A candidate whose own glyph table is too small to contain one of
            this span's indices is never right, so only large-enough
            candidates ("pool") are scored at all; best_score is 0.0 (not an
            error) whenever no candidate's glyph *names* agree with the
            PDF's own reported codepoints for this span - the ordinary case
            for the broken-ToUnicode body text this whole module exists to
            decode, not a sign that something failed.

            `is_unique` is only True when exactly one candidate achieves
            best_score and best_score > 0: a plain space or ordinary
            punctuation glyph routinely has the *same* standard glyph name
            (and so the same agreement score) in every one of several font
            objects sharing one font name - real agreement, but no help at
            all telling those objects apart, so it must not get treated as
            if it positively identified one specific object the way a
            letter whose name agrees in only one candidate does.
            """
            candidates = list(clean_name_to_xrefs.get(font_name, ()))
            if not candidates:
                return None, -1.0, [], False
            if len(candidates) == 1:
                return candidates[0], 1.0, candidates, False

            needed = max((c[1] for c in chars if c[1] is not None and c[1] >= 0), default=-1)
            sized = [(x, len(_embedded_glyph_order(font_bytes_cache[x]))) for x in candidates]
            fits = [(x, n) for x, n in sized if n > needed]
            pool = fits if fits else sized

            best_xref, best_score, best_size = None, -1.0, None
            scores: List[float] = []
            for xref, size in pool:
                glyph_order = _embedded_glyph_order(font_bytes_cache[xref])
                agree = total = 0
                for cp, gid in ((c[0], c[1]) for c in chars):
                    if gid is None or gid < 0 or not (0 <= gid < len(glyph_order)) or not cp:
                        continue
                    total += 1
                    named = _char_from_glyph_name(glyph_order[gid])
                    if named and len(named) == 1 and ord(named) == cp:
                        agree += 1
                score = (agree / total) if total else 0.0
                scores.append(score)
                if score > best_score or (score == best_score and (best_size is None or size < best_size)):
                    best_xref, best_score, best_size = xref, score, size
            is_unique = best_score > 0 and scores.count(best_score) == 1
            return best_xref, best_score, [x for x, _ in pool], is_unique

        def _resolve_xref(font_name: str, chars: list, preferred_xref: Optional[int] = None) -> Optional[int]:
            """
            Which single embedded font object this specific span's glyph
            indices actually belong to, when more than one object shares
            `font_name` (see the pre-scan comment above for why that
            happens and why it cannot be decided once for the whole name).

            A glyph index only resolves to a real letter against the exact
            object it was cut from, so a candidate whose own glyph table is
            too small to contain one of this span's indices is never
            right. Among candidates that are big enough, this span's own
            evidence is used to tell them apart: the PDF's ToUnicode value
            is only unreliable for the glyphs this module exists to fix in
            the first place (the body text) - for a plain filler/space run
            it is normally exactly right - so whichever candidate's own
            glyph *names* agree with those reported values most often, for
            this span's actual glyphs, is almost certainly the real one.
            Perfect agreement either way settles it outright.

            With no agreement at all for ANY candidate (as for most of the
            real body text, which is why this module exists), a span this
            short can have no real evidence of its own at all - confirmed
            on a real document (a one-glyph span whose only reported
            codepoint was the Unicode replacement character, for a
            dedicated heh-reh ligature glyph with no ToUnicode entry at
            all): two six-way-ambiguous font objects both "fit" (both
            large enough to contain that glyph index), one by genuine
            coincidence names that same index after a Latin letter ("x")
            while the other leaves it unnamed (correctly falling through to
            shape-matching) - and the previous flat "smallest candidate
            that fits" tie-break, having no real signal to go on either,
            happened to prefer the wrong (Latin-naming) one, stamping a
            stray Latin letter into Lisan al-Dawat prose exactly the way
            the comment on `_SYMBOL_REF_CODEPOINTS` above already documents
            for shape-matching's own atlas. `preferred_xref` - the font
            object a sibling span *on the same physical printed line*
            already resolved with real agreement, if any - is a much
            better-grounded default for this zero-evidence case: a DTP
            tool's per-text-box font subsetting means every span on one
            printed line is overwhelmingly drawn from the very same font
            object, so a line that gives firm evidence anywhere on it is
            good evidence for the rest of that same line too. It is used
            only when every real candidate is tied at zero agreement, never
            to override a candidate that actually has its own evidence.
            """
            best_xref, best_score, pool, _ = _score_xref_candidates(font_name, chars)
            if best_xref is None:
                return None
            if best_score <= 0 and preferred_xref is not None and preferred_xref in pool:
                return preferred_xref
            return best_xref

        # One decode_glyph_run `state` dict per embedded font (xref), reused
        # across every span/page that draws from it - see decode_glyph_run's
        # own docstring for why this matters for documents with many pages.
        font_state_cache: Dict[int, dict] = {}
        pages_text: List[str] = []
        pages_lines: List[List[dict]] = []
        # Counts spans that were classified as legacy (font_decision says so)
        # but whose embedded font object _resolve_xref couldn't pin down, so
        # they fall through to trusting the PDF's own (for these fonts,
        # unreliable) text below instead of ever reaching decode_glyph_run -
        # a second silent-bypass shape, distinct from the one checked above.
        legacy_bypass_counts: Dict[str, int] = {}

        for tt in page_tt_cache:
            page_lines: List[dict] = []
            rows = []  # (y0, x0, font_name, [(unicode_cp, gid, origin), ...], bbox)
            # Some DTP-produced PDFs paint the exact same run of glyphs twice,
            # at the exact same position (e.g. a faux-bold effect done by
            # stamping a span on top of itself rather than using a true bold
            # weight) - PyMuPDF then legitimately reports two separate, fully
            # identical spans for what a reader sees as a single line of
            # text. Taking both at face value doubles that heading or label
            # in the output ("Practical Ways to Prevent AngerPractical Ways
            # to Prevent Anger"), even though nothing about the decode itself
            # is wrong. A span whose bbox, font and glyph sequence exactly
            # match one already seen on this page draws nothing a reader
            # would recognise as new content, so only the first copy is kept.
            seen_spans = set()
            for span in tt:
                chars = span.get("chars", [])
                if not chars:
                    continue
                font_name = _canonical_font_name(span.get("font", ""), clean_name_to_xrefs.keys())
                bbox = span.get("bbox")
                signature = (font_name, bbox, tuple((c[0], c[1]) for c in chars))
                if signature in seen_spans:
                    continue
                seen_spans.add(signature)
                x0 = min(c[2][0] for c in chars)
                y0 = chars[0][2][1]
                rows.append((y0, x0, font_name, chars, bbox, span.get("size", 12.0), span.get("flags", 0)))

            # Group spans into physical lines by vertical position. A fixed
            # bucket size is unsafe: some fonts (e.g. Quranic typesetting
            # fonts such as me_quran) draw almost every single letter and
            # diacritic as its own span, and their baseline origins can
            # legitimately vary by several points within one real printed
            # line (ligatures sit a little higher/lower than a lone
            # diacritic). A bucket too narrow splits one word's letters
            # across two synthetic "lines"; instead, walk spans top-to-
            # bottom and only start a new line when the vertical jump is
            # bigger than a real printed line's own height ever gets.
            rows.sort(key=lambda r: r[0])
            clusters: List[List[tuple]] = []
            cluster_max_y0 = None
            cluster_max_height = 0.0
            for y0, x0, font_name, chars, bbox, size, flags in rows:
                height = (bbox[3] - bbox[1]) if bbox else 0.0
                tolerance = max(10.0, 0.8 * max(cluster_max_height, height))
                if cluster_max_y0 is None or y0 - cluster_max_y0 > tolerance:
                    clusters.append([])
                    cluster_max_height = 0.0
                clusters[-1].append((x0, font_name, chars, bbox, size, flags))
                cluster_max_y0 = y0
                cluster_max_height = max(cluster_max_height, height)

            harakat_set = set(_HARAKAT)
            # Flat, page-wide sequence of (text_fragment, is_quran_font) in
            # reading order, with a ("\n", False) marker between clusters -
            # tracked per *span* rather than per cluster/line, since a single
            # printed line can mix ordinary prose with an inline Quranic
            # citation (e.g. an introductory phrase followed by the ayah).
            flat_fragments: List[Tuple[str, bool]] = []
            for cluster in clusters:
                # Which embedded font object (see _resolve_xref's docstring)
                # a sibling span elsewhere on this same physical line
                # already resolved with real agreement, per font name -
                # computed once per line, ahead of resolving any individual
                # span below, since the anchor span for a given font name
                # can come after the ambiguous one in RTL reading order.
                cluster_font_anchor: Dict[Tuple[str, bool], int] = {}
                for _, _cf_name, _cf_chars, _, _, _ in cluster:
                    if _span_is_digit_only(_cf_chars):
                        continue
                    _cf_key = (_cf_name, _span_is_latinish(_cf_chars))
                    if _cf_key in cluster_font_anchor or font_decision.get(_cf_name) is None:
                        continue
                    _cf_xref, _cf_score, _, _cf_unique = _score_xref_candidates(_cf_name, _cf_chars)
                    if _cf_xref is not None and _cf_score > 0 and _cf_unique:
                        cluster_font_anchor[_cf_key] = _cf_xref

                # Tracks the left edge of the most recent span that drew a real
                # letter (not a bare diacritic), to size-up the horizontal gap
                # before the next one. Some fonts (e.g. Quranic typesetting
                # fonts such as me_quran) give almost every single letter its
                # own span plus a tiny "glue" glyph the PDF reports as a literal
                # space character (0x20), even though the font draws no visible
                # gap there at all - trusting that character directly would
                # split every word into its individual letters. A real
                # word-break instead shows up as a much larger physical gap
                # between consecutive letters than the font's own internal
                # letter-to-letter kerning, so word breaks for these fonts are
                # detected from that gap, not from any particular character code.
                # A cluster (physical printed line) is itself read right-to-
                # left by default, same as the glyphs within each of its
                # spans below - but a line that is predominantly a genuine
                # English sentence or heading needs its *spans* ordered
                # left-to-right too, not only the glyphs inside each one.
                # Otherwise a sentence split across multiple spans (e.g. a
                # capitalized first letter in its own span, such as the "A"
                # of "Always...") still gets its spans stitched back
                # together in right-to-left order, landing the opening word
                # at the end of the line instead of the start.
                cluster_chars = [c for _, _, s_chars, _, _, _ in cluster for c in s_chars]
                cluster_real_chars = [c for c in cluster_chars if c[0] and c[0] != 32]
                cluster_latin_count = sum(
                    1 for c in cluster_real_chars
                    if 0x0041 <= c[0] <= 0x024F or 0x0030 <= c[0] <= 0x0039
                )
                cluster_is_latin = (
                    bool(cluster_real_chars)
                    and cluster_latin_count / len(cluster_real_chars) > 0.5
                )
                prev_letter_edge = None
                cluster_order = sorted(cluster, key=lambda r: r[0] if cluster_is_latin else -r[0])
                _line_start = len(flat_fragments)
                _line_max_size = 0.0
                _line_bold = False
                _line_italic = False
                _line_bbox = None
                for x0, font_name, chars, bbox, size, flags in cluster_order:
                    _line_max_size = max(_line_max_size, size or 0.0)
                    _line_bold = _line_bold or bool(flags & 16)
                    _line_italic = _line_italic or bool(flags & 2)
                    if bbox:
                        if _line_bbox is None:
                            _line_bbox = list(bbox)
                        else:
                            _line_bbox[0] = min(_line_bbox[0], bbox[0])
                            _line_bbox[1] = min(_line_bbox[1], bbox[1])
                            _line_bbox[2] = max(_line_bbox[2], bbox[2])
                            _line_bbox[3] = max(_line_bbox[3], bbox[3])
                    # RTL reading order is right-to-left, i.e. descending x.
                    # Different PDF producers paint a span's glyphs in
                    # different internal orders - some left-to-right
                    # (ascending x), some already right-to-left (descending
                    # x) - so each glyph's own drawn position decides the
                    # order directly instead of assuming (by blindly
                    # reversing the chars PyMuPDF happened to list first)
                    # which one any given document uses.
                    #
                    # That rule only holds for spans that are actually
                    # Lisan al-Dawat/Arabic script, though. A real document
                    # in this script routinely still embeds a genuine
                    # English phrase or quotation - and not necessarily in
                    # an ordinary font like Calibri/Arial either: a bundled
                    # Kanz/Al-Kanz font is a normal OpenType font underneath,
                    # so it carries a full, ordinary Latin alphabet too, and
                    # real documents do set English passages in it. English
                    # is always read left-to-right regardless of which
                    # physical order this particular PDF producer happened
                    # to paint its glyphs in, or which font drew it, so this
                    # check runs for every span, not only non-legacy ones.
                    # The PDF's own reported codepoint for a genuinely broken
                    # legacy font is never seen to land in the Latin block
                    # (its confusions are Arabic-for-Arabic, e.g. ain for
                    # alif) - only real Latin content does - so trusting it
                    # here, same as the rest of this check already does, is
                    # safe even for a legacy-font span. Treating such a span
                    # as RTL reverses every English word and sentence in it
                    # letter by letter, so a predominantly-Latin span is kept
                    # in ascending (natural reading) order instead of forced
                    # into descending/RTL order.
                    real_chars = [c for c in chars if c[0] and c[0] != 32]
                    latin_count = sum(
                        1 for c in real_chars
                        if 0x0041 <= c[0] <= 0x024F or 0x0030 <= c[0] <= 0x0039
                    )
                    if real_chars and latin_count / len(real_chars) > 0.5:
                        chars = sorted(chars, key=lambda c: c[2][0])
                    else:
                        chars = sorted(chars, key=lambda c: -c[2][0])
                    has_letter = any(
                        c[0] and c[0] != 32 and chr(c[0]) not in harakat_set for c in chars
                    )
                    # "QCF" (Quran Complex Font) is the standard family-name
                    # prefix Quran-typesetting tools use for these per-letter
                    # fonts in real documents, at least as often as a name
                    # literally containing "quran" itself.
                    _font_name_lower = (font_name or "").lower()
                    is_quran_span = "quran" in _font_name_lower or "qcf" in _font_name_lower
                    legacy_filename = font_decision.get(font_name)
                    if legacy_filename is not None:
                        preferred_xref = (
                            cluster_font_anchor.get((font_name, _span_is_latinish(chars)))
                            if not _span_is_digit_only(chars) else None
                        )
                        xref = _resolve_xref(font_name, chars, preferred_xref)
                        if xref is not None:
                            # This font embeds no space glyph for body text at
                            # all - a whole printed line is one continuous run
                            # of glyphs with no separator character anywhere,
                            # which is why decode_glyph_run alone never
                            # produces a word break. A dictionary-guessed word
                            # break (tried previously) turned out unreliable on
                            # real text, since Lisan al-Dawat attaches pronoun
                            # suffixes directly with no space and the guess
                            # can't always tell a real attached suffix from a
                            # real word boundary. The typesetter's own real
                            # word gaps are still recoverable without any
                            # guessing, though: measured across thousands of
                            # glyph pairs in a real document, two letters
                            # joined within one word sit with their rendered
                            # ink (bbox, not the glyph's advance origin - a
                            # ligature's own left/right side bearing pollutes
                            # an origin-to-origin gap) within about 0.2pt of
                            # each other, while a real word boundary always
                            # leaves a distinctly larger visual gap (observed
                            # minimum ~0.66pt, typically ~1.6-1.9pt) - the same
                            # kind of geometric signal already used for
                            # Quranic per-letter fonts below, just applied per
                            # *glyph* here since this font draws many letters
                            # as one span instead of one span per letter.
                            #
                            # The full glyph sequence is still decoded in one
                            # single decode_glyph_run call, exactly as before
                            # this gap check existed: some single letters in
                            # this font (e.g. "ٹ") are drawn as more than one
                            # physical glyph shape that only resolves right
                            # when matched together as one contiguous run -
                            # confirmed by a real regression, splitting such a
                            # pair into two separate decode_glyph_run calls
                            # (even with no space inserted at all) silently
                            # turned "ٹ" into "طط". `return_segments` instead
                            # reports, after the fact, which glyph each piece
                            # of the already-decoded text came from, so a word
                            # break can be inserted at the right position
                            # without ever touching what gets decoded.
                            def _forward_edge(cb):
                                return cb[2] if cluster_is_latin else cb[0]

                            def _backward_edge(cb):
                                return cb[0] if cluster_is_latin else cb[2]

                            height = max((bbox[3] - bbox[1]) if bbox else 0.0, 1.0)
                            threshold = max(0.6, 0.05 * height)

                            glyph_ids = [c[1] for c in chars]
                            _text, segments, low_conf = decode_glyph_run(
                                font_bytes_cache[xref], legacy_filename, glyph_ids,
                                state=font_state_cache.setdefault(xref, {}),
                                return_segments=True,
                            )

                            parts: List[str] = []
                            pending_space = False
                            last_forward_edge = None
                            in_low_conf = False
                            for c, seg, seg_low_conf in zip(chars, segments, low_conf):
                                cbbox = c[3]
                                if last_forward_edge is not None and cbbox is not None:
                                    gap = (
                                        _backward_edge(cbbox) - last_forward_edge
                                        if cluster_is_latin
                                        else last_forward_edge - _backward_edge(cbbox)
                                    )
                                    if gap > threshold:
                                        pending_space = True
                                if cbbox is not None:
                                    last_forward_edge = _forward_edge(cbbox)
                                if seg:
                                    # A known mis-decode (see _MISDECODE_FIXES):
                                    # this font's shape-matcher resolves a
                                    # non-joining noon-ghunna (ں) to a single
                                    # glyph whose own atlas label is the
                                    # two-character string "ثم" - fixed up
                                    # below once the whole page's text is
                                    # joined, but only when that glyph's
                                    # output is still glued with no space to
                                    # whatever came before. ں is non-joining
                                    # (it draws with a real, measurable gap to
                                    # its own left) but is still always a
                                    # word-*final* letter glued onto the word
                                    # before it, never a break of its own - so
                                    # a gap measured right before this exact
                                    # glyph is never trusted as a real word
                                    # break, the same evidence this module
                                    # already acts on just downstream.
                                    if seg == "ثم":
                                        pending_space = False
                                    if pending_space and parts:
                                        parts.append(" ")
                                    if flag_low_confidence:
                                        if seg_low_conf and not in_low_conf:
                                            parts.append(_LOW_CONF_START)
                                            in_low_conf = True
                                        elif in_low_conf and not seg_low_conf:
                                            parts.append(_LOW_CONF_END)
                                            in_low_conf = False
                                    parts.append(seg)
                                    pending_space = False
                            if in_low_conf:
                                parts.append(_LOW_CONF_END)
                            decoded = "".join(parts)

                            prefix = ""
                            first_bbox = chars[0][3] if chars else None
                            if has_letter and prev_letter_edge is not None and first_bbox:
                                gap = (
                                    _backward_edge(first_bbox) - prev_letter_edge
                                    if cluster_is_latin
                                    else prev_letter_edge - _backward_edge(first_bbox)
                                )
                                if gap > threshold:
                                    prefix = " "
                            flat_fragments.append((prefix + decoded, is_quran_span))
                            if has_letter and bbox:
                                prev_letter_edge = bbox[2] if cluster_is_latin else bbox[0]
                            continue
                        legacy_bypass_counts[font_name] = legacy_bypass_counts.get(font_name, 0) + 1
                    # Non-legacy font on this line: trust PyMuPDF's own unicode
                    # value for actual letters/diacritics. Its literal space
                    # character (0x20) is trusted too, with one exception: a
                    # dedicated Quranic typesetting font (see the
                    # prev_letter_edge comment above) reports one between
                    # nearly every letter as a non-visible "glue" glyph, never
                    # a real word break, so only that font's own spaces are
                    # dropped in favor of the geometric gap check below. An
                    # ordinary font (Calibri, Aptos, Garamond, ...) routinely
                    # draws a real multi-word phrase as one span with its own
                    # genuine spaces baked in - dropping those unconditionally
                    # used to turn "Improves digestion" into
                    # "Improvesdigestion" and whole English paragraphs into a
                    # single run-on word.
                    if is_quran_span:
                        text = "".join(chr(c[0]) for c in chars if c[0] and c[0] != 32)
                    else:
                        text = "".join(chr(c[0]) for c in chars if c[0])
                    prefix = ""
                    if has_letter and prev_letter_edge is not None and bbox:
                        height = max(bbox[3] - bbox[1], 1.0)
                        threshold = max(0.6, 0.05 * height)
                        gap = (
                            bbox[0] - prev_letter_edge
                            if cluster_is_latin
                            else prev_letter_edge - bbox[2]
                        )
                        if gap > threshold:
                            prefix = " "
                    # This font draws a word (sometimes even a word fragment) as
                    # several adjacent spans rather than one run, with its own
                    # space/kashida glyphs marking real word breaks - so spans
                    # are concatenated directly; a leading space is added only
                    # when the geometric gap check above found a real one.
                    flat_fragments.append((prefix + text, is_quran_span))
                    if has_letter and bbox:
                        prev_letter_edge = bbox[2] if cluster_is_latin else bbox[0]
                flat_fragments.append(("\n", False))
                if return_lines:
                    # One record per physical printed line, for a caller
                    # that needs per-line layout metadata (font size,
                    # bold/italic, position) alongside correctly-decoded
                    # text - e.g. the "keep original layout" Word export,
                    # which used to source its text straight from
                    # PyMuPDF's own (for a legacy font, unreliable)
                    # ToUnicode-based extraction instead of this decoder.
                    # Deliberately NOT run through the Quran-citation
                    # snapping below: that can combine several original
                    # lines into one matched ayah, which has no single
                    # original line/bbox to attach the match to - a line
                    # touching Quranic-font text here keeps its own
                    # best-effort glyph decode instead, same as the
                    # plain-text path falls back to when a citation match
                    # isn't confident.
                    _line_text = "".join(t for t, _ in flat_fragments[_line_start:-1])
                    if _line_text.strip():
                        page_lines.append({
                            "text": _line_text,
                            "font_size": round(_line_max_size, 1) if _line_max_size else 12.0,
                            "bold": _line_bold,
                            "italic": _line_italic,
                            "bbox": tuple(_line_bbox) if _line_bbox else None,
                        })

            # Quranic citations are set in their own dedicated typesetting font
            # (e.g. me_quran) that draws nearly every letter as its own span;
            # letter identity reconstructed that way is usually right, but
            # word spacing/line-wrapping rebuilt from span geometry alone is
            # inherently approximate. The real Quran text is completely fixed,
            # so a run of consecutive Quranic-font fragments (which may span
            # several printed lines, or sit inline after ordinary prose) is
            # instead snapped to its authentic ayah(s) whenever that match is
            # confident; when it isn't, the best-effort glyph decode above is
            # kept unchanged rather than risk ever printing the wrong verse.
            merged_parts: List[str] = []
            quran_buffer: List[str] = []

            def _flush_quran_buffer():
                if not quran_buffer:
                    return
                combined = "".join(quran_buffer)
                matched = match_quran_citation(combined)
                merged_parts.append(matched if matched else combined)
                quran_buffer.clear()

            for text, is_quran in flat_fragments:
                if is_quran:
                    quran_buffer.append(text)
                    continue
                if text == "\n":
                    if quran_buffer:
                        quran_buffer.append(" ")
                    else:
                        merged_parts.append("\n")
                    continue
                _flush_quran_buffer()
                merged_parts.append(text)
            _flush_quran_buffer()

            pages_text.append(_fix_known_misdecodes("".join(merged_parts).strip("\n")))
            if return_lines:
                pages_lines.append(page_lines)

        for _fn, _count in legacy_bypass_counts.items():
            if _count >= 5:
                print(
                    f"legacy_font_decoder: font {_fn!r} is classified as "
                    f"legacy but {_count} of its spans had no resolvable "
                    f"embedded font object, so they bypassed decoding and "
                    f"fell back to the PDF's own (for this font, unreliable) "
                    f"text instead."
                )

        full_text = "\n\n".join(pages_text).strip()
        # Disabled for now: over-fragments real text on real documents worse
        # than validation samples suggested (confirmed live by a tester on
        # the actual Document Converter - whole lines chopped into
        # meaningless 1-3 character pieces). See backend/word_segmenter.py
        # and task #70/#71 for the investigation and planned rework before
        # this is turned back on.
        # return repair_missing_word_breaks(full_text)
        return (full_text, pages_lines) if return_lines else full_text
    finally:
        doc.close()


def build_glyph_gap_replacements(doc: "fitz.Document") -> Dict[str, str]:
    """
    Fixes a narrow PyMuPDF quirk, distinct from the broken-ToUnicode bug the
    rest of this module decodes around: when a PDF's font has *no* ToUnicode
    entry at all for some CID (these legacy fonts' ToUnicode tables are
    often incomplete, not just wrong), page.get_texttrace() honestly reports
    the Unicode replacement character (U+FFFD) for that glyph - but
    page.get_text()/get_text("dict") instead silently substitutes
    chr(glyph_id) as a placeholder. For most glyph ids that renders as an
    invisible control character nobody notices; for others it happens to
    land on an ordinary-looking but completely wrong letter. Confirmed on a
    real document (Muntaza_Akhbar_1.pdf): glyph id 554, a final-form Lisan
    al-Dawat letter with no ToUnicode entry, surfaces in plain-extracted
    text as "Ȫ" (U+022A - 554 in decimal, exactly the glyph id).

    A second, unrelated gap this same plain-text path never corrects for:
    a ToUnicode table that *does* cover a glyph, but (deliberately, by the
    font producer) maps it to a custom private-use-area codepoint for a
    pre-composed ligature - e.g. this same document's ToUnicode table maps
    two glyphs to U+E811/U+E812 for the lam-meem-jeem and beh-heh
    ligatures. decode_glyph_run already knows these exact codepoints (see
    _CUSTOM_PUA_LIGATURES above), but only when actually reached through
    full legacy decoding; plain extraction passes the raw PUA codepoint
    through untouched. Looked up directly by codepoint here - no shape-
    matching needed, since the meaning is already known with certainty.

    This only matters for documents whose plain PyMuPDF extraction is what
    actually gets used (the module-level decode below, which works from
    glyph ids directly rather than any PDF-reported codepoint, never hits
    either bug in the first place). Returns a str.maketrans()-ready
    replacement dict - empty for a document with no legacy font, or whose
    plain extraction never actually hit either gap.
    """
    clean_name_to_xrefs: Dict[str, set] = {}
    for page in doc:
        for f in page.get_fonts():
            clean = re.sub(r"^[A-Z]{6}\+", "", f[3])
            clean_name_to_xrefs.setdefault(clean, set()).add(f[0])

    legacy_names = {n for n in clean_name_to_xrefs if match_font_key(n)}
    if not legacy_names:
        return {}

    gaps: Dict[str, set] = {}
    replacements: Dict[str, str] = {}
    for page in doc:
        for span in page.get_texttrace():
            font_name = _canonical_font_name(span.get("font", ""), clean_name_to_xrefs.keys())
            if font_name not in legacy_names:
                continue
            for c in span.get("chars", []):
                if c[0] == 0xFFFD and c[1] is not None and c[1] >= 0:
                    gaps.setdefault(font_name, set()).add(c[1])
                    continue
                override = _CUSTOM_PUA_LIGATURES.get(f"uni{c[0]:04X}") if c[0] else None
                if override is not None:
                    replacements[chr(c[0])] = override

    if not gaps:
        return replacements

    for font_name, gids in gaps.items():
        xrefs = clean_name_to_xrefs.get(font_name) or set()
        if not xrefs:
            continue
        font_bytes_by_xref = {x: doc.extract_font(x)[3] for x in xrefs}
        # The richest embedded candidate is the one actually drawing real
        # body text (see the pre-scan comment in decode_pdf_with_legacy_fonts
        # above) - a near-empty decoy object sharing the same font name has
        # no real outline data at these high glyph ids to begin with.
        rep_xref = max(xrefs, key=lambda x: len(_embedded_glyph_order(font_bytes_by_xref[x])))
        embedded_bytes = font_bytes_by_xref[rep_xref]
        filename = match_font_key(font_name)
        state: dict = {}
        for gid in sorted(gids):
            resolved = decode_glyph_run(embedded_bytes, filename, [gid], state=state)
            if resolved:
                replacements[chr(gid)] = resolved
    return replacements


def fix_unmapped_glyphs(file_bytes: bytes, text: str) -> str:
    """Convenience wrapper for callers (e.g. doc_parser.py's plain-text
    path) that only have the PDF's bytes, not an already-open fitz
    Document - see build_glyph_gap_replacements for what this actually
    fixes. A no-op (returns `text` unchanged) when there is nothing to fix."""
    import fitz

    doc = fitz.open(stream=file_bytes, filetype="pdf")
    try:
        replacements = build_glyph_gap_replacements(doc)
        return text.translate(str.maketrans(replacements)) if replacements else text
    finally:
        doc.close()
