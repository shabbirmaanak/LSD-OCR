"""PDF -> Markdown. Uses pymupdf4llm for layout-aware extraction (headings,
lists, tables); falls back to a plain heuristic if that library errors out;
falls back further to OCR when the PDF has no text layer anywhere."""

import os
import tempfile

import fitz  # PyMuPDF

from . import ocr_utils


def _fallback(pdf_bytes: bytes) -> str:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    parts = []
    for page in doc:
        text = page.get_text("text")
        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
            if len(line) < 60 and not line.endswith((".", ",", ":", ";")):
                parts.append(f"## {line}")
            else:
                parts.append(line)
        parts.append("")
    doc.close()
    return "\n".join(parts)


def _ocr_fallback(pdf_bytes: bytes) -> str:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    parts = []
    for page in doc:
        for line in ocr_utils.ocr_page_lines(page):
            text = line["text"]
            if line["font_size_pt"] >= 16 and len(text) < 60:
                parts.append(f"## {text}")
            else:
                parts.append(text)
        parts.append("")
    doc.close()
    return "\n".join(parts)


def convert(pdf_bytes: bytes) -> bytes:
    try:
        import pymupdf4llm

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            tmp_path = tmp.name
        try:
            # Disable pymupdf4llm's own built-in OCR: it leaks debug lines
            # into the output and we run our own, consistent OCR fallback
            # below for pages with no text layer.
            from pymupdf4llm.ocr import OCRMode

            md_text = pymupdf4llm.to_markdown(tmp_path, use_ocr=OCRMode.NEVER)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
    except Exception as e:
        print(f"pymupdf4llm failed, using fallback markdown extraction: {e}")
        md_text = _fallback(pdf_bytes)

    if not md_text.strip():
        # No text layer anywhere in the PDF - OCR it as a last resort.
        md_text = _ocr_fallback(pdf_bytes)

    return md_text.encode("utf-8")
