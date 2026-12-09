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
import re
from typing import Any, Dict, Tuple

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Pt as PptxPt
from reportlab.lib.units import mm as MM, cm as CM, inch as INCH
from reportlab.pdfgen import canvas as rl_canvas

from backend.docx_generator import add_page_numbers_to_docx

_TOKEN_RE = re.compile(r'(\*pages\*|\*page\*)', re.IGNORECASE)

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


def format_page_number(n: int, fmt: str) -> str:
    """Renders a page index as '1' or, zero-padded, as '01'."""
    n = max(1, int(n))
    return str(n).zfill(2) if fmt == "01" else str(n)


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
    return {
        "number_format": "01" if str(options.get("format")) == "01" else "1",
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
    }


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

def paginate_pdf(file_bytes: bytes, options: Dict[str, Any]) -> bytes:
    f = _common_fields(options)
    reader = PdfReader(io.BytesIO(file_bytes))
    writer = PdfWriter()
    total_pages = len(reader.pages)
    margin_pt = _points_from(f["margin_value"], f["margin_unit"])
    pages_label = format_page_number(f["start_from"] + total_pages - 1, f["number_format"])
    font_name = "Helvetica"

    for i, page in enumerate(reader.pages):
        is_first = (i == 0)
        if f["skip_first_page"] and is_first:
            writer.add_page(page)
            continue

        page_label = format_page_number(f["start_from"] + i, f["number_format"])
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


def paginate_pptx(file_bytes: bytes, options: Dict[str, Any]) -> bytes:
    f = _common_fields(options)
    prs = Presentation(io.BytesIO(file_bytes))
    total_slides = len(prs.slides)
    margin_emu = _emu_from(f["margin_value"], f["margin_unit"])
    pages_label = format_page_number(f["start_from"] + total_slides - 1, f["number_format"])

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

        slide_label = format_page_number(f["start_from"] + i, f["number_format"])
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

    out = io.BytesIO()
    prs.save(out)
    out.seek(0)
    return out.getvalue()


# ---------------------------------------------------------------------------
# Raster images (single page, or one stamp per frame for multi-frame TIFF/GIF)
# ---------------------------------------------------------------------------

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
    font = ImageFont.load_default(size=max(8, f["text_size"] * 2))
    pages_label = format_page_number(f["start_from"] + n_frames - 1, f["number_format"])

    output_frames = []
    for i in range(n_frames):
        if n_frames > 1:
            source.seek(i)
        frame = source.convert("RGB")

        is_first = (i == 0)
        if not (f["skip_first_page"] and is_first):
            draw = ImageDraw.Draw(frame)
            page_label = format_page_number(f["start_from"] + i, f["number_format"])
            content = render_pattern(f["text_pattern"], page_label, pages_label)
            placement = f["odd_placement"] if (i + 1) % 2 == 1 else f["even_placement"]

            bbox = draw.textbbox((0, 0), content, font=font)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]

            if f["align"] == "left":
                x = margin_px
            elif f["align"] == "right":
                x = frame.width - margin_px - text_w
            else:
                x = (frame.width - text_w) / 2.0

            y = margin_px if placement == "top" else frame.height - margin_px - text_h - bbox[1]

            draw.text((x, y), content, fill=(0, 0, 0), font=font)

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
