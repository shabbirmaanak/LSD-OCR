"""PDF -> Word (.docx). Rebuilds paragraphs, tables and images from the PDF layout."""

import io
import os
import tempfile

from pdf2docx import Converter


def convert(pdf_bytes: bytes) -> bytes:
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
