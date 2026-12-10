"""
"Insert Page Numbers" pagination engine.

Dispatches an uploaded file to the right format-specific pagination
routine, driven by the same dialog options (format, start-from, margin,
text size, alignment, odd/even placement, custom text pattern,
skip-first-page, overwrite, digit style, font).

- .docx  -> live Word PAGE/NUMPAGES fields in the header/footer (reflows
            with the document; see docx_generator.add_page_numbers_to_docx).
- images -> a single stamp burned onto the page (multi-frame TIFF/GIF treated
            as one "page" per frame) using Pillow.
- .pdf   -> a single stamp burned onto each page, rendered with the same
            Pillow/raqm path as the image case and composited on with
            PyMuPDF (fitz) -- see paginate_pdf.

PPTX pagination (which needs python-pptx) is intentionally NOT included
here: python-pptx (and the lxml it pulls in) was previously removed from
this exact backend because it pushed the Vercel serverless function over
its 500MB Lambda limit (533MB, confirmed failed deploy -- see the "Relay
every conversion direction" commit). PDF support above needed no new
dependency: fitz is already bundled in this same function for Awraq and
legacy-font decoding. If PPTX pagination is wanted later, it should run on
a separate relay service, the same pattern already used for Office
conversion (OFFICE_CONVERT_RELAY_URL in app.py) and OCR (render.yaml's
lsd-ocr-service), not bundled into this function.
"""

import io
import os
import re
from typing import Any, Dict, Optional, Tuple

import fitz  # PyMuPDF -- already a dependency (awraq_engine.py, doc_parser.py)
from PIL import Image, ImageDraw, ImageFont
from PIL import features as _pil_features

# Whether this Pillow build actually has libraqm (Arabic shaping + bidi
# reordering). Some platforms -- notably Vercel's Python Lambda runtime --
# ship a Pillow wheel without it: passing layout_engine=RAQM to
# ImageFont.truetype() there doesn't raise, it just silently falls back to
# basic layout, and then calling textbbox()/text() with direction= raises
# "setting text direction, language or font features is not supported
# without libraqm". So direction/shaping is only ever requested when this
# check is actually True; otherwise text still draws, just without Arabic
# shaping/bidi reordering.
try:
    _HAS_RAQM = bool(_pil_features.check("raqm"))
except Exception:
    _HAS_RAQM = False

from backend.docx_generator import add_page_numbers_to_docx

_TOKEN_RE = re.compile(r'(\*pages\*|\*page\*)', re.IGNORECASE)

# Bundled Lisan al Dawat / Arabic script fonts (frontend/fonts). These are
# full Unicode faces, verified to carry both Eastern Arabic-Indic
# (U+0660-0669) and Persian/Urdu-Indic (U+06F0-06F9) digit glyphs, so a
# selected font also controls what the digit *style* option actually looks
# like once stamped.
FONTS_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend", "fonts")
FONT_FILES = {
    "Amiri": "Amiri-Regular.ttf",
    "Al Kanz": "Al-Kanz.ttf",
    "Al Fatemi": "Al-Fatemi.ttf",
    "Kanz al Marjaan": "Kanz-al-Marjaan.ttf",
    "Kanz al Yaqoot": "Kanz-al-Yaqoot.ttf",
    "Kanz al Lulu": "Kanz-al-Lulu.ttf",
}

# Digit scripts: Western (plain ASCII 0-9), Eastern Arabic-Indic (used in most
# Arabic-speaking countries), and the Persian/Urdu-Indic variant (Iran,
# Pakistan, Urdu). "1" and "١" are genuinely different glyphs/code points --
# this table is what actually converts one into the other.
_DIGIT_TRANSLATIONS = {
    "eastern_arabic": str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"),
    "persian": str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"),
}


def resolve_font_path(font_name: Optional[str]) -> Optional[str]:
    """Maps a dialog font name to a bundled .ttf path, if one exists."""
    if not font_name:
        return None
    filename = FONT_FILES.get(font_name)
    if not filename:
        return None
    path = os.path.join(FONTS_DIR, filename)
    return path if os.path.exists(path) else None


MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "bmp": "image/bmp",
    "tiff": "image/tiff",
    "tif": "image/tiff",
}

SUPPORTED_EXTENSIONS = set(MEDIA_TYPES.keys())


def format_page_number(n: int, fmt: str, digit_style: str = "western") -> str:
    """Renders a page index as '1'/'01' (Western), then maps the digits to
    the chosen script, e.g. '12' -> '١٢' for digit_style='eastern_arabic'."""
    n = max(1, int(n))
    s = str(n).zfill(2) if fmt == "01" else str(n)
    translation = _DIGIT_TRANSLATIONS.get(digit_style)
    return s.translate(translation) if translation else s


def render_pattern(pattern: str, page_label: str, pages_label: str) -> str:
    """Substitutes *page*/*pages* tokens (case-insensitive) in a text pattern."""
    def _sub(match):
        return pages_label if match.group(0).lower() == '*pages*' else page_label
    return _TOKEN_RE.sub(_sub, pattern or "*page*")


def _points_from(value: float, unit: str) -> float:
    """Converts a margin value + unit into points (1/72 inch)."""
    unit = (unit or "mm").strip().lower()
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 5.0
    if unit in ("in", "inch", "inches"):
        return value * 72.0
    if unit == "cm":
        return value * 28.346456693
    if unit == "pt":
        return value
    return value * 2.8346456693  # mm


def _px_from(value: float, unit: str, dpi: float = 96.0) -> int:
    """Converts a margin value + unit into pixels at a given DPI (for raster images)."""
    points = _points_from(value, unit)
    return int(points / 72.0 * dpi)


def _common_fields(options: Dict[str, Any]) -> Dict[str, Any]:
    digit_style = str(options.get("digit_style", "western")).lower()
    if digit_style not in ("western", "eastern_arabic", "persian"):
        digit_style = "western"
    return {
        "number_format": "01" if str(options.get("format")) == "01" else "1",
        "digit_style": digit_style,
        "start_from": int(options.get("start_from", 1) or 1),
        "text_size": int(options.get("text_size", 12) or 12),
        "align": str(options.get("align", "center")).lower(),
        "odd_placement": str(options.get("odd_placement", "bottom")).lower(),
        "even_placement": str(options.get("even_placement", "bottom")).lower(),
        "text_pattern": options.get("text") or "*page*",
        "skip_first_page": bool(options.get("skip_first_page", False)),
        "overwrite": bool(options.get("overwrite", True)),
        "margin_value": options.get("margin", 5),
        "margin_unit": options.get("margin_unit", "mm"),
        "font_name": (options.get("font_name") or "").strip() or None,
    }


# ---------------------------------------------------------------------------
# Raster images (single page, or one stamp per frame for multi-frame TIFF/GIF)
# ---------------------------------------------------------------------------

_ARABIC_SCRIPT_RE = re.compile(
    r'[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]'
)


def _text_direction(content: str) -> str:
    """Picks 'rtl' when the stamped text contains Arabic script or
    Arabic-Indic/Urdu digits, so Pillow's raqm layout shapes and reorders it
    correctly instead of drawing isolated, left-to-right glyphs."""
    return "rtl" if _ARABIC_SCRIPT_RE.search(content or "") else "ltr"


def _load_pil_font(font_name: Optional[str], size_px: int):
    """Loads a bundled TTF -- the dialog's selected Arabic font, or (for
    "Default (Latin)", font_name == None) Amiri, which covers Latin as well
    as Arabic. Always a scalable TrueType face: Pillow's bitmap
    load_default() can't take the direction/language kwargs paginate_image
    passes when raqm shaping is available (see _HAS_RAQM above)."""
    path = resolve_font_path(font_name) or resolve_font_path("Amiri")
    if path:
        try:
            if _HAS_RAQM:
                return ImageFont.truetype(path, size_px, layout_engine=ImageFont.Layout.RAQM)
            return ImageFont.truetype(path, size_px)
        except Exception:
            pass
    return ImageFont.load_default(size=size_px)


def paginate_image(file_bytes: bytes, ext: str, options: Dict[str, Any]) -> bytes:
    f = _common_fields(options)
    source = Image.open(io.BytesIO(file_bytes))

    try:
        n_frames = getattr(source, "n_frames", 1)
    except Exception:
        n_frames = 1

    dpi = 96.0
    try:
        dpi_info = source.info.get("dpi")
        if dpi_info:
            dpi = float(dpi_info[0]) or 96.0
    except Exception:
        pass

    margin_px = _px_from(f["margin_value"], f["margin_unit"], dpi)
    font = _load_pil_font(f["font_name"], max(8, f["text_size"] * 2))
    pages_label = format_page_number(f["start_from"] + n_frames - 1, f["number_format"], f["digit_style"])

    output_frames = []
    for i in range(n_frames):
        if n_frames > 1:
            source.seek(i)
        frame = source.convert("RGB")

        is_first = (i == 0)
        if not (f["skip_first_page"] and is_first):
            draw = ImageDraw.Draw(frame)
            page_label = format_page_number(f["start_from"] + i, f["number_format"], f["digit_style"])
            content = render_pattern(f["text_pattern"], page_label, pages_label)
            placement = f["odd_placement"] if (i + 1) % 2 == 1 else f["even_placement"]

            shaping_kwargs = {"direction": _text_direction(content)} if _HAS_RAQM else {}

            bbox = draw.textbbox((0, 0), content, font=font, **shaping_kwargs)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]

            if f["align"] == "left":
                x = margin_px
            elif f["align"] == "right":
                x = frame.width - margin_px - text_w
            else:
                x = (frame.width - text_w) / 2.0

            y = margin_px if placement == "top" else frame.height - margin_px - text_h - bbox[1]

            draw.text((x, y), content, fill=(0, 0, 0), font=font, **shaping_kwargs)

        output_frames.append(frame)

    out = io.BytesIO()
    save_format = "JPEG" if ext in ("jpg", "jpeg") else ext.upper()
    if n_frames > 1 and save_format in ("TIFF", "GIF"):
        output_frames[0].save(out, format=save_format, save_all=True, append_images=output_frames[1:])
    else:
        output_frames[0].save(out, format=save_format)
    out.seek(0)
    return out.getvalue()


# ---------------------------------------------------------------------------
# PDF (same per-page stamp as paginate_image, rendered once via Pillow/raqm
# for identical shaping/positioning, then composited onto each page with
# PyMuPDF -- no new dependency, since fitz is already bundled here)
# ---------------------------------------------------------------------------

# Text is rendered into the stamp image at this many pixels per PDF point,
# then placed into a same-sized (in points) rect on the page -- i.e. at
# ~4x72 = 288 "dpi" -- so it stays crisp at normal zoom/print without the
# per-page stamp image itself getting unreasonably large.
_PDF_STAMP_RENDER_SCALE = 4


def _render_stamp_rgba(content: str, font) -> Image.Image:
    """Renders `content` to a tightly-cropped transparent RGBA image using
    the same font + raqm shaping/direction as paginate_image, so PDF output
    matches the image path for the same options."""
    shaping_kwargs = {"direction": _text_direction(content)} if _HAS_RAQM else {}
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    bbox = probe.textbbox((0, 0), content, font=font, **shaping_kwargs)
    pad = 4
    w = max(1, int(bbox[2] - bbox[0]) + pad * 2)
    h = max(1, int(bbox[3] - bbox[1]) + pad * 2)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.text((pad - bbox[0], pad - bbox[1]), content, fill=(0, 0, 0, 255), font=font, **shaping_kwargs)
    return img


def paginate_pdf(file_bytes: bytes, options: Dict[str, Any]) -> bytes:
    f = _common_fields(options)
    src = fitz.open(stream=file_bytes, filetype="pdf")
    try:
        n_pages = src.page_count
        margin_pt = _points_from(f["margin_value"], f["margin_unit"])
        font = _load_pil_font(f["font_name"], max(8, f["text_size"] * _PDF_STAMP_RENDER_SCALE))
        pages_label = format_page_number(f["start_from"] + n_pages - 1, f["number_format"], f["digit_style"])

        for i in range(n_pages):
            if f["skip_first_page"] and i == 0:
                continue

            page_label = format_page_number(f["start_from"] + i, f["number_format"], f["digit_style"])
            content = render_pattern(f["text_pattern"], page_label, pages_label)
            placement = f["odd_placement"] if (i + 1) % 2 == 1 else f["even_placement"]

            stamp_img = _render_stamp_rgba(content, font)
            stamp_w_pt = stamp_img.width / _PDF_STAMP_RENDER_SCALE
            stamp_h_pt = stamp_img.height / _PDF_STAMP_RENDER_SCALE

            page = src[i]
            page_rect = page.rect
            if f["align"] == "left":
                x0 = margin_pt
            elif f["align"] == "right":
                x0 = page_rect.width - margin_pt - stamp_w_pt
            else:
                x0 = (page_rect.width - stamp_w_pt) / 2.0
            y0 = margin_pt if placement == "top" else page_rect.height - margin_pt - stamp_h_pt

            stamp_png = io.BytesIO()
            stamp_img.save(stamp_png, format="PNG")
            page.insert_image(
                fitz.Rect(x0, y0, x0 + stamp_w_pt, y0 + stamp_h_pt),
                stream=stamp_png.getvalue(),
            )

        out = io.BytesIO()
        # garbage=4 drops now-unreferenced objects and dedupes repeated ones
        # (e.g. the same embedded font used by every page); deflate=True
        # compresses streams. Without both, fitz's default save() leaves
        # newly-added content (our per-page stamp images among it)
        # uncompressed, which inflated a 300-page test file ~190x (0.1MB ->
        # 19MB) -- a real problem for the scanned, hundreds-of-pages PDFs
        # this tool is meant for.
        src.save(out, garbage=4, deflate=True)
        return out.getvalue()
    finally:
        src.close()


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def add_page_numbers_any(file_bytes: bytes, filename: str, options: Dict[str, Any]) -> Tuple[bytes, str]:
    """
    Routes to the right pagination routine based on file extension.
    Returns (output_bytes, media_type). Raises ValueError for unsupported types.
    """
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '.{ext}'. Supported: "
            ".docx, .pdf, .png, .jpg, .jpeg, .webp, .bmp, .tiff"
        )

    if ext == "docx":
        output_bytes = add_page_numbers_to_docx(file_bytes, options)
    elif ext == "pdf":
        output_bytes = paginate_pdf(file_bytes, options)
    else:
        output_bytes = paginate_image(file_bytes, ext, options)

    return output_bytes, MEDIA_TYPES[ext]
