"""PDF -> Word (.docx). Rebuilds paragraphs, tables and images from the PDF
layout using pdf2docx, which relies on there being a real text layer to work
with. When a PDF has no text anywhere (every page was flattened/exported as
a single image), pdf2docx has nothing to extract, so this falls back to a
page image for visual reference plus OCR'd, fully editable paragraphs below
it."""

import io
import os
import tempfile

import fitz  # PyMuPDF
from docx import Document
from docx.shared import Inches, Pt
from pdf2docx import Converter

from . import ocr_utils


def _any_page_has_text(pdf_bytes: bytes) -> bool:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        return any(ocr_utils.page_has_text(page) for page in doc)
    finally:
        doc.close()


def _convert_with_pdf2docx(pdf_bytes: bytes) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as src:
        src.write(pdf_bytes)
        src_path = src.name

    dst_path = src_path.replace(".pdf", ".docx")

    try:
        cv = Converter(src_path)
        cv.convert(dst_path)
        cv.close()

        with open(dst_path, "rb") as f:
            return f.read()
    finally:
        for p in (src_path, dst_path):
            if os.path.exists(p):
                os.remove(p)


def _convert_with_ocr(pdf_bytes: bytes) -> bytes:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    out = Document()

    for i, page in enumerate(doc):
        if i > 0:
            out.add_page_break()

        # Render once and reuse for OCR below (rather than rendering the page
        # a second time), and embed as JPEG: a multi-page document's worth of
        # full-resolution PNGs adds up fast on a memory-limited host.
        image = ocr_utils.render_page_image(page)
        img_stream = io.BytesIO()
        image.save(img_stream, format="JPEG", quality=70)
        img_stream.seek(0)
        page_width_in = page.rect.width / 72
        out.add_picture(img_stream, width=Inches(min(page_width_in, 6.5)))

        for line in ocr_utils.ocr_page_lines(page, image=image):
            p = out.add_paragraph(line["text"])
            if p.runs:
                p.runs[0].font.size = Pt(line["font_size_pt"])

    doc.close()

    output = io.BytesIO()
    out.save(output)
    return output.getvalue()


def convert(pdf_bytes: bytes) -> bytes:
    if _any_page_has_text(pdf_bytes):
        return _convert_with_pdf2docx(pdf_bytes)
    return _convert_with_ocr(pdf_bytes)
