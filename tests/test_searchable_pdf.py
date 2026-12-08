"""
Tests for the searchable PDF export module.
"""

import sys
import os
from unittest.mock import patch

import fitz

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.searchable_pdf import generate_searchable_pdf, LSD_LAYER_FONT

SAMPLE_IMAGE_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "sample_data", "sample_lsd.png")
)

FAKE_OCR_RESULT = {
    "success": True,
    "words": [
        {"text": "ككتاب", "left": 100, "top": 200, "width": 150, "height": 40, "conf": 90.0},
        {"text": "سسند", "left": 260, "top": 200, "width": 100, "height": 40, "conf": 88.0},
    ],
    "text": "ككتاب سسند",
    "engine": "pytesseract",
    "dimensions": {"width": 600, "height": 750},
}


def _build_scanned_pdf_bytes() -> bytes:
    """Builds a single-page PDF containing only an image (no native text layer)."""
    img_doc = fitz.open(SAMPLE_IMAGE_PATH)
    return img_doc.convert_to_pdf()


def test_generate_searchable_pdf_embeds_converted_text_over_scanned_page():
    pdf_bytes = _build_scanned_pdf_bytes()

    with patch("backend.searchable_pdf.extract_words_from_image", return_value=FAKE_OCR_RESULT):
        out_bytes, words_embedded = generate_searchable_pdf(pdf_bytes, preset_key="alkanz_normal")

    assert words_embedded == 2
    assert len(out_bytes) > len(pdf_bytes)

    doc = fitz.open("pdf", out_bytes)
    page = doc[0]

    # Original scanned image must still be present (layout/appearance preserved)
    assert len(page.get_images()) >= 1

    extracted = page.get_text("text")
    assert "گتاب" in extracted
    assert "ےند" in extracted

    # Converted Unicode LSD text must be searchable, not the raw keyboard codes
    assert page.search_for("گتاب")
    assert not page.search_for("ككتاب")
    doc.close()


def test_generate_searchable_pdf_handles_no_detected_words():
    pdf_bytes = _build_scanned_pdf_bytes()
    empty_result = {"success": False, "words": [], "text": "", "engine": "none"}

    with patch("backend.searchable_pdf.extract_words_from_image", return_value=empty_result):
        out_bytes, words_embedded = generate_searchable_pdf(pdf_bytes, preset_key="alkanz_normal")

    assert words_embedded == 0
    doc = fitz.open("pdf", out_bytes)
    assert len(doc) == 1
    doc.close()


def test_generate_searchable_pdf_reuses_native_text_layer():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_font(fontname="SourceLSD", fontfile=LSD_LAYER_FONT)
    # Insert reversed, matching how RTL text must be laid out for extraction to
    # recover logical order (see _insert_invisible_word for why).
    page.insert_text(fitz.Point(50, 100), "ككتاب"[::-1], fontname="SourceLSD")
    native_pdf_bytes = doc.tobytes()
    doc.close()

    with patch("backend.searchable_pdf.extract_words_from_image") as mocked_ocr:
        out_bytes, words_embedded = generate_searchable_pdf(native_pdf_bytes, preset_key="alkanz_normal")
        mocked_ocr.assert_not_called()

    assert words_embedded >= 1
    doc2 = fitz.open("pdf", out_bytes)
    assert doc2[0].search_for("گتاب")
    doc2.close()
