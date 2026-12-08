"""PDF -> HTML. Concatenates PyMuPDF's per-page HTML (keeps fonts/positioning
reasonably close to the original) into one self-contained document."""

import fitz  # PyMuPDF


def convert(pdf_bytes: bytes) -> bytes:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")

    pages_html = []
    for i, page in enumerate(doc, start=1):
        page_html = page.get_text("html")
        pages_html.append(f'<section class="pdf-page" data-page="{i}">{page_html}</section>')
    doc.close()

    full_html = (
        "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">"
        "<title>Converted Document</title>"
        "<style>.pdf-page{margin-bottom:40px;border-bottom:1px solid #ccc;}</style>"
        "</head><body>\n" + "\n".join(pages_html) + "\n</body></html>"
    )
    return full_html.encode("utf-8")
