"""
Searchable PDF Generator for Lisan al Dawat (LSD) OCR System.
Burns an invisible, converted Unicode LSD text layer onto the original
scanned PDF page images, so old manuscripts become full-text searchable
without altering how the page looks (the original scan image is untouched).
"""

import os
from typing import Dict, Optional, Tuple

import fitz

from backend.converter_engine import convert_text
from backend.ocr_engine import extract_words_from_image

LSD_LAYER_FONT = os.path.join(os.path.dirname(__file__), "..", "frontend", "fonts", "Al-Fatemi.ttf")
RENDER_DPI = 300


def _insert_invisible_word(page, x0: float, y0: float, x1: float, y1: float, text: str) -> bool:
    """
    Inserts one word as an invisible (render_mode=3) text span at the given
    PDF point-space box, so it contributes to text extraction/search while
    leaving the visible scanned page image unchanged.

    PyMuPDF lays out each string left-to-right by advancing glyph position,
    while its text extraction re-applies Unicode bidi ordering. For RTL LSD
    text that means the string must be inserted character-reversed so that
    extraction/search recovers the correct logical reading order.
    """
    text = text.strip()
    if not text:
        return False
    box_height = max(y1 - y0, 1.0)
    box_width = max(x1 - x0, 1.0)
    fontsize = max(min(box_height * 0.85, 64), 4)
    try:
        page.insert_text(
            fitz.Point(x0, y1 - box_height * 0.15),
            text[::-1],
            fontsize=fontsize,
            fontname="LSDLayer",
            render_mode=3,
        )
        return True
    except Exception:
        return False


def _embed_native_text_layer(page, preset_key: str, rules: Optional[Dict[str, str]]) -> int:
    """Re-embeds converted text over a page that already has a native (selectable) text layer."""
    words = page.get_text("words")
    embedded = 0
    for x0, y0, x1, y1, raw_word, *_ in words:
        converted, _ = convert_text(raw_word, rules=rules, preset_key=preset_key)
        if _insert_invisible_word(page, x0, y0, x1, y1, converted):
            embedded += 1
    return embedded


def _embed_ocr_text_layer(page, preset_key: str, rules: Optional[Dict[str, str]], dpi: int) -> int:
    """Renders a scanned page to an image, OCRs it for word boxes, and overlays converted text."""
    pix = page.get_pixmap(dpi=dpi)
    img_bytes = pix.tobytes("png")
    result = extract_words_from_image(img_bytes)
    scale = 72.0 / dpi
    embedded = 0
    for word in result.get("words", []):
        raw_text = word.get("text", "")
        converted, _ = convert_text(raw_text, rules=rules, preset_key=preset_key)
        x0 = page.rect.x0 + word["left"] * scale
        y0 = page.rect.y0 + word["top"] * scale
        x1 = x0 + word["width"] * scale
        y1 = y0 + word["height"] * scale
        if _insert_invisible_word(page, x0, y0, x1, y1, converted):
            embedded += 1
    return embedded


def generate_searchable_pdf(
    file_bytes: bytes,
    preset_key: str = "alkanz_normal",
    rules: Optional[Dict[str, str]] = None,
    dpi: int = RENDER_DPI
) -> Tuple[bytes, int]:
    """
    Returns (pdf_bytes, words_embedded). Original page images/layout are kept
    exactly as-is; only an invisible converted-text layer is added, so the
    manuscript can be searched/copied without losing its scanned appearance.
    """
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    total_embedded = 0

    for page in doc:
        page.insert_font(fontname="LSDLayer", fontfile=LSD_LAYER_FONT)

        if page.get_text("text").strip():
            total_embedded += _embed_native_text_layer(page, preset_key, rules)
        else:
            total_embedded += _embed_ocr_text_layer(page, preset_key, rules, dpi)

    out_bytes = doc.tobytes(garbage=4, deflate=True)
    doc.close()
    return out_bytes, total_embedded
