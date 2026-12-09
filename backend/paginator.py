"""
Universal "Insert Page Numbers" pagination engine.

Dispatches an uploaded file (.docx, .pdf, .pptx, or a raster image) to the
right format-specific pagination routine, all driven by the same dialog
options (format, start-from, margin, text size, alignment, odd/even
placement, custom text pattern, skip-first-page, overwrite).

- .docx  -> live Word PAGE/NUMPAGES fields in the header/footer (reflows
            with the document; see docx_generator.add_page_numbers_to_docx).
- .pdf   -> a stamped overlay drawn on every existing page (pypdf + reportlab).
- .pptx  -> a text box added to every slide (python-pptx).
- images -> a single stamp burned onto the page (multi-frame TIFF/GIF treated
            as one "page" per frame) using Pillow.
"""

import io
import os
import re
from typing import Any, Dict, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn as pptx_qn
from pptx.util import Pt as PptxPt
from pypdf import PdfReader, PdfWriter
from reportlab.lib.units import mm as MM, cm as CM, inch as INCH
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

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
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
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
    """Converts a margin value + unit into PDF/points (1 pt)."""
    unit = (unit or "mm").strip().lower()
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 5.0
    if unit in ("in", "inch", "inches"):
        return value * INCH
    if unit == "cm":
        return value * CM
    if unit == "pt":
        return value
    return value * MM


def _emu_from(value: float, unit: str) -> int:
    """Converts a margin value + unit into EMU (PowerPoint's native unit)."""
    return int(_points_from(value, unit) * 12700)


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
# PDF
# ---------------------------------------------------------------------------

_REGISTERED_PDF_FONTS = set()


def _register_pdf_font(font_name: Optional[str]) -> str:
    """Embeds the bundled TTF for `font_name` into the PDF and returns the
    reportlab font name to draw with. Base-14 fonts (Helvetica) have no
    Arabic glyphs at all, so a real font must be embedded whenever the
    stamped text can contain Arabic script or Arabic-Indic/Urdu digits."""
    path = resolve_font_path(font_name)
    if not path:
        return "Helvetica"
    if font_name not in _REGISTERED_PDF_FONTS:
        pdfmetrics.registerFont(TTFont(font_name, path))
        _REGISTERED_PDF_FONTS.add(font_name)
    return font_name


def paginate_pdf(file_bytes: bytes, options: Dict[str, Any]) -> bytes:
    f = _common_fields(options)
    reader = PdfReader(io.BytesIO(file_bytes))
    writer = PdfWriter()
    total_pages = len(reader.pages)
    margin_pt = _points_from(f["margin_value"], f["margin_unit"])
    pages_label = format_page_number(f["start_from"] + total_pages - 1, f["number_format"], f["digit_style"])
    font_name = _register_pdf_font(f["font_name"])

    for i, page in enumerate(reader.pages):
        is_first = (i == 0)
        if f["skip_first_page"] and is_first:
            writer.add_page(page)
            continue

        page_label = format_page_number(f["start_from"] + i, f["number_format"], f["digit_style"])
        content = render_pattern(f["text_pattern"], page_label, pages_label)
        placement = f["odd_placement"] if (i + 1) % 2 == 1 else f["even_placement"]

        width = float(page.mediabox.width)
        height = float(page.mediabox.height)

        overlay_buf = io.BytesIO()
        c = rl_canvas.Canvas(overlay_buf, pagesize=(width, height))
        c.setFont(font_name, f["text_size"])
        text_width = c.stringWidth(content, font_name, f["text_size"])

        if f["align"] == "left":
            x = margin_pt
        elif f["align"] == "right":
            x = width - margin_pt - text_width
        else:
            x = (width - text_width) / 2.0

        y = (height - margin_pt - f["text_size"]) if placement == "top" else margin_pt

        c.drawString(x, y, content)
        c.save()
        overlay_buf.seek(0)

        overlay_page = PdfReader(overlay_buf).pages[0]
        page.merge_page(overlay_page)
        writer.add_page(page)

    out = io.BytesIO()
    writer.write(out)
    out.seek(0)
    return out.getvalue()


# ---------------------------------------------------------------------------
# PPTX
# ---------------------------------------------------------------------------

_PAGE_NUMBER_SHAPE_NAME = "LSD_PageNumber"


def _remove_existing_page_number_boxes(slide) -> None:
    for shape in list(slide.shapes):
        if shape.name == _PAGE_NUMBER_SHAPE_NAME:
            shape._element.getparent().remove(shape._element)


def _set_pptx_run_font(run, font_name: Optional[str]) -> None:
    """Sets the run's Latin typeface and, so Arabic script/digits in this run
    actually use it, its complex-script (a:cs) and East Asian (a:ea) typeface
    too -- PowerPoint picks the typeface per Unicode script, not per run."""
    if not font_name:
        return
    run.font.name = font_name
    rPr = run._r.get_or_add_rPr()
    for tag in ('a:cs', 'a:ea'):
        el = rPr.find(pptx_qn(tag))
        if el is None:
            el = rPr.makeelement(pptx_qn(tag), {})
            rPr.append(el)
        el.set('typeface', font_name)


def paginate_pptx(file_bytes: bytes, options: Dict[str, Any]) -> bytes:
    f = _common_fields(options)
    prs = Presentation(io.BytesIO(file_bytes))
    total_slides = len(prs.slides)
    margin_emu = _emu_from(f["margin_value"], f["margin_unit"])
    pages_label = format_page_number(f["start_from"] + total_slides - 1, f["number_format"], f["digit_style"])

    slide_width = prs.slide_width
    slide_height = prs.slide_height
    box_width = int(slide_width * 0.5)
    box_height = int(PptxPt(f["text_size"] * 1.6))

    align_map = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}

    for i, slide in enumerate(prs.slides):
        if f["overwrite"]:
            _remove_existing_page_number_boxes(slide)

        is_first = (i == 0)
        if f["skip_first_page"] and is_first:
            continue

        slide_label = format_page_number(f["start_from"] + i, f["number_format"], f["digit_style"])
        content = render_pattern(f["text_pattern"], slide_label, pages_label)
        placement = f["odd_placement"] if (i + 1) % 2 == 1 else f["even_placement"]

        if f["align"] == "left":
            left = margin_emu
        elif f["align"] == "right":
            left = int(slide_width - margin_emu - box_width)
        else:
            left = int((slide_width - box_width) / 2)

        top = margin_emu if placement == "top" else int(slide_height - margin_emu - box_height)

        textbox = slide.shapes.add_textbox(left, top, box_width, box_height)
        textbox.name = _PAGE_NUMBER_SHAPE_NAME
        tf = textbox.text_frame
        tf.word_wrap = False
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        p = tf.paragraphs[0]
        p.alignment = align_map.get(f["align"], PP_ALIGN.CENTER)
        run = p.add_run()
        run.text = content
        run.font.size = PptxPt(f["text_size"])
        _set_pptx_run_font(run, f["font_name"])

    out = io.BytesIO()
    prs.save(out)
    out.seek(0)
    return out.getvalue()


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
    """Loads a bundled Arabic TTF (with raqm shaping) when one is selected,
    otherwise Pillow's built-in scalable default font."""
    path = resolve_font_path(font_name)
    if path:
        try:
            return ImageFont.truetype(path, size_px, layout_engine=ImageFont.Layout.RAQM)
        except Exception:
            try:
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

            bbox = draw.textbbox((0, 0), content, font=font, direction=_text_direction(content))
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]

            if f["align"] == "left":
                x = margin_px
            elif f["align"] == "right":
                x = frame.width - margin_px - text_w
            else:
                x = (frame.width - text_w) / 2.0

            y = margin_px if placement == "top" else frame.height - margin_px - text_h - bbox[1]

            draw.text((x, y), content, fill=(0, 0, 0), font=font, direction=_text_direction(content))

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
            ".docx, .pdf, .pptx, .png, .jpg, .jpeg, .webp, .bmp, .tiff"
        )

    if ext == "docx":
        output_bytes = add_page_numbers_to_docx(file_bytes, options)
    elif ext == "pdf":
        output_bytes = paginate_pdf(file_bytes, options)
    elif ext == "pptx":
        output_bytes = paginate_pptx(file_bytes, options)
    else:
        output_bytes = paginate_image(file_bytes, ext, options)

    return output_bytes, MEDIA_TYPES[ext]
