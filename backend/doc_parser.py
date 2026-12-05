"""
Document Parser Module for LSD Converter.
Extracts raw text from .docx, .pdf, .txt, and image files.
"""

import io
from typing import Dict, Any


def parse_docx(file_bytes: bytes) -> str:
    """Extracts raw text from .docx file bytes using python-docx."""
    try:
        import docx
        doc = docx.Document(io.BytesIO(file_bytes))
        paragraphs = [p.text for p in doc.paragraphs if p.text and p.text.strip()]
        
        # Also extract table text if present
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join([cell.text.strip() for cell in row.cells if cell.text.strip()])
                if row_text:
                    paragraphs.append(row_text)
                    
        return "\n".join(paragraphs)
    except Exception as e:
        print(f"Error parsing .docx: {e}")
        return ""


def parse_pdf_via_ocr(file_bytes: bytes) -> str:
    """Fallback OCR for scanned image PDFs."""
    try:
        import fitz
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        pages_text = []
        for page in doc:
            pix = page.get_pixmap(dpi=150)
            img_bytes = pix.tobytes("png")
            try:
                from backend.ocr_engine import extract_text_from_image
                res = extract_text_from_image(img_bytes)
                txt = res.get("text", "") if isinstance(res, dict) else str(res)
                if txt and txt.strip():
                    pages_text.append(txt.strip())
            except Exception:
                pass
        doc.close()
        return "\n\n".join(pages_text)
    except Exception as e:
        print(f"Error in OCR PDF parse: {e}")
        return ""


def _is_scanned_pdf(file_bytes: bytes) -> bool:
    """
    A page whose content is dominated by one large raster image covering
    most of its area is a scan: the actual content is the picture, and any
    text layer it also carries - even a long one - is never the real text.
    It is typically garbage left behind by whatever scanning app produced
    the file (a failed OCR pass, a copy-paste artifact), so it must never
    be trusted over running our own OCR on the image, however many
    characters it happens to contain.
    """
    try:
        import fitz
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        total_pages = len(doc)
        if total_pages == 0:
            doc.close()
            return False
        scanned_pages = 0
        for page in doc:
            page_area = page.rect.width * page.rect.height
            if page_area <= 0:
                continue
            image_area = 0.0
            for img in page.get_images(full=True):
                xref = img[0]
                for rect in page.get_image_rects(xref):
                    image_area += rect.width * rect.height
            if image_area / page_area >= 0.6:
                scanned_pages += 1
        doc.close()
        return scanned_pages / total_pages >= 0.5
    except Exception:
        return False


def parse_pdf(file_bytes: bytes) -> str:
    """
    Extracts text from PDF file bytes using PyMuPDF (fitz).
    Always returns extracted text for text-based PDFs.
    Falls back to OCR if the PDF is a scan (see _is_scanned_pdf) or if 0
    text characters are extracted from its text layer.
    """
    if _is_scanned_pdf(file_bytes):
        ocr_text = parse_pdf_via_ocr(file_bytes)
        if ocr_text:
            return ocr_text
        # OCR produced nothing (e.g. no OCR engine available): fall through
        # to the text-layer attempts below rather than return empty-handed.

    try:
        from backend.legacy_font_decoder import decode_pdf_with_legacy_fonts
        legacy_text = decode_pdf_with_legacy_fonts(file_bytes)
        if legacy_text:
            return legacy_text
    except Exception as e:
        print(f"Legacy-font glyph decode error (falling back to plain extraction): {e}")

    try:
        import fitz
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        lines = []
        for page in doc:
            t = page.get_text("text")
            if t and t.strip():
                lines.append(t.strip())
        doc.close()
        extracted_text = "\n".join(lines).strip()
        
        if extracted_text:
            return extracted_text
            
        # If 0 text extracted, try OCR fallback
        return parse_pdf_via_ocr(file_bytes)
    except Exception as e:
        print(f"PyMuPDF text extraction error: {e}")
        return parse_pdf_via_ocr(file_bytes)


def extract_structured_pdf(file_bytes: bytes) -> list:
    """
    Extracts per-line layout metadata from a text-layer PDF: text, font size,
    bold/italic flags, a horizontal-alignment guess, and vertical spacing
    before each line - so the exported docx can approximate the original
    page's look (headings, centering, spacing) instead of flat paragraphs.
    Returns [] for scanned/image-only PDFs (no extractable text).
    """
    try:
        import fitz
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        pages_layout = []
        for page in doc:
            page_width = page.rect.width
            raw = page.get_text("dict")
            lines_out = []
            prev_bottom = None
            for block in raw.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    if not spans:
                        continue
                    text = "".join(s.get("text", "") for s in spans).strip()
                    if not text:
                        continue
                    sizes = [s.get("size", 0) for s in spans]
                    flags_list = [s.get("flags", 0) for s in spans]
                    font_size = max(sizes) if sizes else 12.0
                    is_bold = any(f & 16 for f in flags_list)
                    is_italic = any(f & 2 for f in flags_list)
                    bbox = line.get("bbox", [0, 0, page_width, 0])
                    x0, y0, x1, y1 = bbox
                    center = (x0 + x1) / 2
                    page_center = page_width / 2
                    if abs(center - page_center) < page_width * 0.08 and x0 > page_width * 0.15:
                        align = "center"
                    else:
                        align = "default"  # full-width body text keeps normal RTL (right) alignment
                    space_before = (y0 - prev_bottom) if prev_bottom is not None else 0.0
                    prev_bottom = y1
                    lines_out.append({
                        "text": text,
                        "font_size": round(font_size, 1),
                        "bold": is_bold,
                        "italic": is_italic,
                        "align": align,
                        "space_before": round(max(space_before, 0.0), 1)
                    })
            pages_layout.append(lines_out)
        doc.close()
        return pages_layout
    except Exception as e:
        print(f"Structured PDF layout extraction error: {e}")
        return []


def extract_text_from_file(file_bytes: bytes, filename: str) -> str:
    """Determines file type and extracts clean text."""
    fname = filename.lower()
    if fname.endswith('.docx'):
        return parse_docx(file_bytes)
    elif fname.endswith('.pdf'):
        return parse_pdf(file_bytes)
    elif fname.endswith(('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff')):
        try:
            from backend.ocr_engine import extract_text_from_image
            res = extract_text_from_image(file_bytes)
            return res.get("text", "") if isinstance(res, dict) else str(res)
        except Exception as e:
            print(f"Image OCR error: {e}")
            return ""
    else:
        try:
            return file_bytes.decode('utf-8')
        except UnicodeDecodeError:
            try:
                return file_bytes.decode('latin-1')
            except Exception:
                return ""
