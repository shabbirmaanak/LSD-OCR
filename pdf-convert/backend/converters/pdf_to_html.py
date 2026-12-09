"""PDF -> HTML. Concatenates PyMuPDF's per-page HTML (keeps fonts/positioning
reasonably close to the original) into one self-contained document. A page
with no text layer at all has nothing for PyMuPDF to extract, so that page
falls back to OCR'd paragraphs instead."""

import html

import fitz  # PyMuPDF

from . import ocr_utils


def convert(pdf_bytes: bytes) -> bytes:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")

    pages_html = []
    for i, page in enumerate(doc, start=1):
        if ocr_utils.page_has_text(page):
            page_html = page.get_text("html")
        else:
            lines = ocr_utils.ocr_page_lines(page)
            page_html = "".join(f"<p>{html.escape(line['text'])}</p>" for line in lines)
            if not page_html:
                page_html = "<p><em>No text detected on this page.</em></p>"
        pages_html.append(f'<section class="pdf-page" data-page="{i}">{page_html}</section>')
    doc.close()

    full_html = (
        "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">"
        "<title>Converted Document</title>"
        "<style>.pdf-page{margin-bottom:40px;border-bottom:1px solid #ccc;}</style>"
        "</head><body>\n" + "\n".join(pages_html) + "\n</body></html>"
    )
    return full_html.encode("utf-8")
