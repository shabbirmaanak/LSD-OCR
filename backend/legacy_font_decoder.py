"""
Decodes PDF text typeset in a legacy Lisan al-Dawat desktop-publishing font
(Al-Fatemi, Al-Kanz, Kanz-al-Marjaan, Kanz-al-Yaqoot, Kanz-al-Lulu).

Some PDFs produced by older DTP tools embed a broken ToUnicode table for
these fonts: the Unicode value PyMuPDF reports per character does not match
the letter the glyph actually draws, so plain text extraction returns
unreadable, scrambled output even though the page renders correctly.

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

_UNI_NAME_RE = re.compile(r"^uni([0-9A-Fa-f]{4,6})$")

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
    """
    tt = TTFont(io.BytesIO(embedded_font_bytes), lazy=True)
    return tuple(tt.getGlyphOrder())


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

# font-name substring (lowercased, spaces/underscores -> '-') -> bundled reference ttf
LEGACY_FONTS = {
    "al-fatemi": "Al-Fatemi.ttf",
    "al-kanz": "Al-Kanz.ttf",
    "kanz-al-marjaan": "Kanz-al-Marjaan.ttf",
    "kanz-al-yaqoot": "Kanz-al-Yaqoot.ttf",
    "kanz-al-lulu": "Kanz-al-Lulu.ttf",
}

CANVAS = 64
_MIN_MATCH_SCORE = 0.30
_RENDER_PX = 80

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
_HARAKAT = "ًٌٍَُِّْٰ"
_PUNCT_AND_TATWEEL = "ـ،؛؟" + "".join(chr(c) for c in range(0x0020, 0x007F))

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
    """Returns the bundled reference ttf filename if font_name is a known legacy font."""
    name = (font_name or "").lower().replace(" ", "-").replace("_", "-")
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


@lru_cache(maxsize=8)
def _reference_atlas(font_filename: str) -> Tuple[Tuple[str, ...], np.ndarray, np.ndarray]:
    labels, vectors, found_letters = _build_atlas_entries(font_filename, CONSONANT_LETTERS)

    missing_letters = [l for l in CONSONANT_LETTERS if l not in found_letters]
    if missing_letters and font_filename != _ATLAS_FALLBACK_FONT:
        fallback_labels, fallback_vectors, _ = _build_atlas_entries(_ATLAS_FALLBACK_FONT, missing_letters)
        labels.extend(fallback_labels)
        vectors.extend(fallback_vectors)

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
) -> str:
    """
    glyph_ids: glyph indices as drawn, in reading order, for text sharing one
    embedded (sub-setted) font. Returns decoded, NFKC-normalized text.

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
    for gid in glyph_ids:
        if gid is None or gid < 0:
            # No separate glyph was drawn for this character slot: the
            # preceding glyph was a pre-composed ligature (e.g. "meem+hah"
            # drawn as one shape) and this is its second half, carried only
            # for the text layer. It is never a real space - every such
            # slot in this font has a genuine letter's codepoint, never 0x20 -
            # so skip it rather than splitting the word with a space.
            continue

        if 0 <= gid < len(glyph_order):
            ch = _char_from_glyph_name(glyph_order[gid])
            if ch is not None:
                chars.append(ch)
                continue

        if gid in decode_cache:
            cached = decode_cache[gid]
            if cached:
                chars.append(cached)
            continue

        if "face" not in state:
            state["labels"], state["matrix"], state["norms"] = _reference_atlas(font_filename)
            face = freetype.Face(io.BytesIO(embedded_font_bytes))
            face.set_pixel_sizes(0, _RENDER_PX)
            state["face"] = face
        face = state["face"]
        labels, matrix, norms = state["labels"], state["matrix"], state["norms"]

        bmp = _render_glyph_bitmap(face, gid)
        if bmp.sum() <= 0.5:
            result = " "  # blank glyph: a real space/kashida spacer the font drew
        else:
            vec = bmp.flatten()
            sims = (matrix @ vec) / (norms * (np.linalg.norm(vec) + 1e-6))
            best = int(np.argmax(sims))
            result = labels[best] if sims[best] >= _MIN_MATCH_SCORE else ""

        decode_cache[gid] = result
        if result:
            chars.append(result)

    text = "".join(chars)
    return unicodedata.normalize("NFKC", text)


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


def _fix_known_misdecodes(text: str) -> str:
    """Narrow, evidence-backed corrections for specific glyphs this module's
    shape-matching atlas has been observed to consistently mis-resolve."""
    for pattern, repl in _MISDECODE_FIXES:
        text = pattern.sub(repl, text)
    return text


def decode_pdf_with_legacy_fonts(file_bytes: bytes) -> Optional[str]:
    """
    Reconstructs a PDF's text when any page uses a known legacy LSD font,
    by glyph-shape matching instead of trusting the PDF's own (possibly
    broken) ToUnicode table. Returns None if no legacy font is present, so
    callers can fall back to normal extraction for ordinary documents.
    """
    import fitz

    doc = fitz.open(stream=file_bytes, filetype="pdf")
    try:
        found_legacy = False
        for page in doc:
            for f in page.get_fonts():
                if match_font_key(f[3]):
                    found_legacy = True
                    break
            if found_legacy:
                break
        if not found_legacy:
            return None

        font_bytes_cache: Dict[int, bytes] = {}
        # One decode_glyph_run `state` dict per embedded font (xref), reused
        # across every span/page that draws from it - see decode_glyph_run's
        # own docstring for why this matters for documents with many pages.
        font_state_cache: Dict[int, dict] = {}
        pages_text: List[str] = []

        for page in doc:
            # get_texttrace() strips the "ABCDE+" subset-tag prefix from font
            # names and truncates long ones, so match by clean-name prefix
            # rather than requiring an exact match against get_fonts().
            clean_name_to_xref = []
            for f in page.get_fonts():
                clean = re.sub(r"^[A-Z]{6}\+", "", f[3])
                clean_name_to_xref.append((clean, f[0]))

            def _resolve_xref(font_name: str) -> Optional[int]:
                for clean, xref in clean_name_to_xref:
                    if clean == font_name or clean.startswith(font_name) or font_name.startswith(clean):
                        return xref
                return None

            tt = page.get_texttrace()

            rows = []  # (y0, x0, font_name, [(unicode_cp, gid, origin), ...], bbox)
            for span in tt:
                chars = span.get("chars", [])
                if not chars:
                    continue
                font_name = span.get("font", "")
                x0 = min(c[2][0] for c in chars)
                y0 = chars[0][2][1]
                rows.append((y0, x0, font_name, chars, span.get("bbox")))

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
            for y0, x0, font_name, chars, bbox in rows:
                height = (bbox[3] - bbox[1]) if bbox else 0.0
                tolerance = max(10.0, 0.8 * max(cluster_max_height, height))
                if cluster_max_y0 is None or y0 - cluster_max_y0 > tolerance:
                    clusters.append([])
                    cluster_max_height = 0.0
                clusters[-1].append((x0, font_name, chars, bbox))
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
                prev_letter_x0 = None
                for x0, font_name, chars, bbox in sorted(cluster, key=lambda r: -r[0]):
                    # get_texttrace lists glyphs in visual (ascending-x, left-to-right)
                    # paint order; RTL text needs them reversed to logical reading order.
                    chars = list(reversed(chars))
                    has_letter = any(
                        c[0] and c[0] != 32 and chr(c[0]) not in harakat_set for c in chars
                    )
                    is_quran_span = "quran" in (font_name or "").lower()
                    legacy_filename = match_font_key(font_name)
                    if legacy_filename:
                        xref = _resolve_xref(font_name)
                        if xref is not None:
                            if xref not in font_bytes_cache:
                                extracted = doc.extract_font(xref)
                                font_bytes_cache[xref] = extracted[3]
                            glyph_ids = [c[1] for c in chars]
                            decoded = decode_glyph_run(
                                font_bytes_cache[xref], legacy_filename, glyph_ids,
                                state=font_state_cache.setdefault(xref, {}),
                            )
                            flat_fragments.append((decoded, is_quran_span))
                            if has_letter and bbox:
                                prev_letter_x0 = bbox[0]
                            continue
                    # Non-legacy font on this line: trust PyMuPDF's own unicode
                    # value for actual letters/diacritics, but never its literal
                    # space character (0x20) - see prev_letter_x0 comment above.
                    text = "".join(chr(c[0]) for c in chars if c[0] and c[0] != 32)
                    prefix = ""
                    if has_letter and prev_letter_x0 is not None and bbox:
                        height = max(bbox[3] - bbox[1], 1.0)
                        threshold = max(0.6, 0.05 * height)
                        if prev_letter_x0 - bbox[2] > threshold:
                            prefix = " "
                    # This font draws a word (sometimes even a word fragment) as
                    # several adjacent spans rather than one run, with its own
                    # space/kashida glyphs marking real word breaks - so spans
                    # are concatenated directly; a leading space is added only
                    # when the geometric gap check above found a real one.
                    flat_fragments.append((prefix + text, is_quran_span))
                    if has_letter and bbox:
                        prev_letter_x0 = bbox[0]
                flat_fragments.append(("\n", False))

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

        return "\n\n".join(pages_text).strip()
    finally:
        doc.close()
