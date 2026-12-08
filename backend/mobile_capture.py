"""
Mobile Capture Compilation Module for LSD OCR System.
Combines a queue of phone-camera-captured page images (already auto-cropped
and deskewed client-side) into a single multi-page document: either a native
Word (.docx) via the existing docx generator, or a searchable PDF via the
existing searchable-PDF pipeline.
"""

from typing import List, Tuple, Dict, Optional

import fitz

from backend.converter_engine import convert_text
from backend.doc_parser import extract_text_from_file
from backend.docx_generator import generate_lsd_docx
from backend.searchable_pdf import generate_searchable_pdf


def _guess_image_filetype(filename: str) -> str:
    ext = filename.lower().rsplit('.', 1)[-1] if '.' in filename else 'jpg'
    return 'jpeg' if ext == 'jpg' else ext


def images_to_pdf(images: List[Tuple[bytes, str]]) -> bytes:
    """Combines a list of (image_bytes, filename) into one multi-page PDF, one image per page."""
    doc = fitz.open()
    for img_bytes, filename in images:
        img_doc = fitz.open(stream=img_bytes, filetype=_guess_image_filetype(filename))
        pdf_bytes = img_doc.convert_to_pdf()
        img_doc.close()
        page_pdf = fitz.open("pdf", pdf_bytes)
        doc.insert_pdf(page_pdf)
        page_pdf.close()
    out_bytes = doc.tobytes(garbage=4, deflate=True)
    doc.close()
    return out_bytes


def compile_captured_pages_to_docx(
    images: List[Tuple[bytes, str]],
    preset_key: str = "alkanz_normal",
    rules: Optional[Dict[str, str]] = None,
    title: str = "Lisan al-Dawat Captured Document",
    font_name: str = "Amiri",
    font_size: int = 14
) -> bytes:
    """OCRs + converts each captured page and compiles them into one multi-page .docx."""
    pages_data = []
    for i, (img_bytes, filename) in enumerate(images):
        raw_text = extract_text_from_file(img_bytes, filename)
        converted_text, _ = convert_text(raw_text, rules=rules, preset_key=preset_key)
        pages_data.append({
            "page_num": i + 1,
            "text": converted_text,
            "image_bytes": None
        })
    return generate_lsd_docx(
        pages_data=pages_data,
        document_title=title,
        include_images=False,
        font_name=font_name,
        font_size=font_size
    )


def compile_captured_pages_to_searchable_pdf(
    images: List[Tuple[bytes, str]],
    preset_key: str = "alkanz_normal",
    rules: Optional[Dict[str, str]] = None
) -> Tuple[bytes, int]:
    """Stitches captured pages into one PDF, then burns a converted, invisible text layer into it."""
    pdf_bytes = images_to_pdf(images)
    return generate_searchable_pdf(pdf_bytes, preset_key=preset_key, rules=rules)
