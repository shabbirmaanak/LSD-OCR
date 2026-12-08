"""PDF -> JPG. Renders each page to a JPEG; multi-page PDFs come back as a zip."""

import io
import zipfile

import fitz  # PyMuPDF

DEFAULT_DPI = 200


def convert(pdf_bytes: bytes, dpi: int = DEFAULT_DPI):
    """Returns (bytes, is_zip: bool)."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    zoom = dpi / 72
    matrix = fitz.Matrix(zoom, zoom)

    images = []
    for page in doc:
        pix = page.get_pixmap(matrix=matrix)
        images.append(pix.tobytes("jpg"))
    doc.close()

    if not images:
        return b"", False

    if len(images) == 1:
        return images[0], False

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, img in enumerate(images, start=1):
            zf.writestr(f"page_{i}.jpg", img)
    return buf.getvalue(), True
