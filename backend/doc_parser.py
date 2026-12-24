"""
Document Parser Module for LSD Converter.
Extracts raw text from .docx, .pdf, .txt, and image files.
"""

import io
import unicodedata
from typing import Dict, Any


def _real_char_count(text: str) -> int:
    """Non-whitespace character count - a density signal used to tell a
    genuinely decoded page apart from one that came back hollow (confirmed
    on a real document: a font recognized by name as a known legacy font
    whose body text is actually drawn through a second, incompatible font
    object under the same name - see _extract_pdf_text_layer below)."""
    return sum(1 for c in text if not c.isspace())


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


def _extract_pdf_text_layer(file_bytes: bytes, flag_low_confidence: bool = False) -> "tuple[str, float]":
    """
    The non-OCR half of PDF text extraction, shared by `parse_pdf` (which
    falls back to OCR when this comes up empty/sparse) and `pdf_looks_scanned`
    (which uses the exact same signal to decide whether to even attempt OCR,
    without paying for an OCR pass just to check). Returns (best_text,
    chars_per_page) - the same density signal a real typed page reliably
    clears by a wide margin, and a genuine scan's leftover/empty text layer
    reliably does not.

    `flag_low_confidence=True` forwards to decode_pdf_with_legacy_fonts, so a
    legacy-font page's returned text comes back with its uncertain stretches
    wrapped in sentinel markers (see that function's docstring) - a no-op for
    a document with no legacy font, since there's nothing from this module
    to flag in that case.
    """
    legacy_text = ""
    try:
        from backend.legacy_font_decoder import decode_pdf_with_legacy_fonts
        legacy_text = decode_pdf_with_legacy_fonts(file_bytes, flag_low_confidence=flag_low_confidence) or ""
    except Exception as e:
        print(f"Legacy-font glyph decode error (falling back to plain extraction): {e}")

    def _fix_glyph_gaps(text: str) -> str:
        try:
            from backend.legacy_font_decoder import fix_unmapped_glyphs
            return fix_unmapped_glyphs(file_bytes, text)
        except Exception as e:
            print(f"Glyph-gap fix error (leaving text as PyMuPDF reported it): {e}")
            return text

    plain_text = ""
    page_count = 0
    try:
        import fitz
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        page_count = len(doc)
        lines = []
        for page in doc:
            t = page.get_text("text")
            if t and t.strip():
                lines.append(t.strip())
        doc.close()
        plain_text = "\n".join(lines).strip()
        # PyMuPDF sometimes reports Arabic text as presentation-form glyphs
        # (one codepoint per already-shaped letterform) rather than base
        # letters - correct content, but not what the rule engine or a
        # Word document's own shaping expects. NFKC folds those back to
        # standard Arabic/Lisan-al-Dawat letters; it is a no-op for text
        # that was not in presentation form to begin with.
        plain_text = unicodedata.normalize("NFKC", plain_text)
        # A legacy font's ToUnicode table is often incomplete rather than
        # wrong - PyMuPDF silently fills an uncovered glyph with chr(its own
        # glyph id) instead, which for some glyph ids is a real, wrong-
        # looking letter (see fix_unmapped_glyphs). No-op for a document
        # with no legacy font, or whose extraction never hit this gap.
        plain_text = _fix_glyph_gaps(plain_text)
    except Exception as e:
        print(f"PyMuPDF text extraction error: {e}")

    # A font recognized by name as a known legacy font (e.g. Al-Fatemi) can
    # still come back hollow for a reason unrelated to the broken-ToUnicode
    # problem this module exists to fix - confirmed on a real 108-page
    # document where the body text was actually drawn through a second,
    # simple TrueType/WinAnsiEncoding font object sharing the same declared
    # name as the real CID/Identity-H one, whose character codes are not
    # valid glyph indices into either candidate: every real letter silently
    # decoded to nothing, leaving a non-empty string of almost pure
    # whitespace that "legacy_text or plain_text" would otherwise have
    # trusted over PyMuPDF's own, genuinely complete, text. Comparing real
    # (non-whitespace) character density catches this without needing to
    # know the failure mode in advance.
    if legacy_text and plain_text and _real_char_count(legacy_text) < _real_char_count(plain_text) * 0.5:
        print(
            "legacy_font_decoder: output looks mostly hollow "
            f"({_real_char_count(legacy_text)} real chars vs plain "
            f"extraction's {_real_char_count(plain_text)}) - falling back "
            "to plain extraction."
        )
        legacy_text = ""

    best_text = legacy_text or plain_text
    chars_per_page = (len(best_text) / page_count) if page_count else len(best_text)
    return best_text, chars_per_page


def pdf_looks_scanned(file_bytes: bytes) -> bool:
    """
    True when a PDF has no real typed text layer (or one too sparse to be
    real content, vs. leftover OCR garbage from an earlier pass) - i.e. the
    case `parse_pdf` would otherwise silently hand off to OCR. Lets a caller
    that doesn't want that OCR fallback (an OCR engine with no trained
    handwriting model, and whose printed-text accuracy is a known, separate
    problem - see the scanned-PDF OCR accuracy investigation) reject the
    upload with a clear, honest message instead of returning a result that
    looks like the tool is broken.
    """
    best_text, chars_per_page = _extract_pdf_text_layer(file_bytes)
    # Same density threshold parse_pdf uses to decide a text layer is real.
    return not (best_text and chars_per_page >= 20)


def parse_pdf(file_bytes: bytes, flag_low_confidence: bool = False) -> str:
    """
    Extracts text from PDF file bytes using PyMuPDF (fitz).
    A real text layer always wins over OCR, however much of the page a
    background image or decorative border covers - that says nothing
    about whether the page actually has typed content, and a typed
    document must never be routed through OCR (local, or the remote
    ocr-service, which can take minutes to wake from a cold start) just
    because of its artwork. OCR is only used as a last resort: when
    there's no text layer at all, or it's so sparse per page that it
    looks like leftover garbage from an earlier failed OCR pass on a
    genuine scan, rather than real content.

    `flag_low_confidence=True` is passed straight through to
    `_extract_pdf_text_layer` - see its docstring.
    """
    best_text, chars_per_page = _extract_pdf_text_layer(file_bytes, flag_low_confidence=flag_low_confidence)

    # A real typed page in this script normally runs to hundreds of
    # characters; a handful of characters per page is the signature of a
    # scan whose embedded text layer is leftover OCR garbage, not content.
    if best_text and chars_per_page >= 20:
        return best_text

    ocr_text = parse_pdf_via_ocr(file_bytes)
    if ocr_text:
        return ocr_text

    return best_text


def extract_structured_pdf(file_bytes: bytes) -> list:
    """
    Extracts per-line layout metadata from a text-layer PDF: text, font size,
    bold/italic flags, a horizontal-alignment guess, and vertical spacing
    before each line - so the exported docx can approximate the original
    page's look (headings, centering, spacing) instead of flat paragraphs.
    Returns [] for scanned/image-only PDFs (no extractable text).

    A document set in a known legacy LSD font (see legacy_font_decoder's
    docstring) needs its *text* shape-matched the same way the plain
    "Export Word" path already does - PyMuPDF's own per-span text is
    unreliable for these fonts (that is exactly the bug this module's
    decoder exists to work around). This function still derives every
    line's font size/bold/italic/alignment/spacing from PyMuPDF's own
    `page.get_text("dict")` geometry (unaffected by that bug), but swaps
    in the real decoder's text for a page's lines whenever it produced
    the exact same number of lines as this function's own geometry-based
    walk found on that page - i.e. only when the two independent
    line-groupings agree, so a disagreement (e.g. a word-wrap edge case)
    never risks pairing a line's decoded text with the wrong line's
    layout metadata. A page where they disagree simply keeps today's
    raw-PyMuPDF-text behavior for that page alone.
    """
    try:
        import fitz
        from backend.legacy_font_decoder import build_glyph_gap_replacements, decode_pdf_with_legacy_fonts
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        try:
            glyph_gap_table = str.maketrans(build_glyph_gap_replacements(doc))
        except Exception as e:
            print(f"Glyph-gap fix error (leaving text as PyMuPDF reported it): {e}")
            glyph_gap_table = {}

        legacy_pages_lines = None
        try:
            _, legacy_pages_lines = decode_pdf_with_legacy_fonts(file_bytes, return_lines=True)
        except Exception as e:
            print(f"Legacy-font decode error during layout extraction (keeping PyMuPDF's own text): {e}")

        pages_layout = []
        for page_index, page in enumerate(doc):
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
                    # Same presentation-form -> base-letter fold as the plain
                    # extraction path (see _extract_pdf_text_layer) - this
                    # path reads PyMuPDF's raw per-line text directly and
                    # never went through that normalization otherwise.
                    text = unicodedata.normalize("NFKC", text)
                    # Same ToUnicode-gap fix as the plain extraction path
                    # (see build_glyph_gap_replacements) - a no-op table
                    # when this document never hit that specific gap.
                    text = text.translate(glyph_gap_table)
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
            legacy_lines = (
                legacy_pages_lines[page_index]
                if legacy_pages_lines is not None and page_index < len(legacy_pages_lines)
                else None
            )
            if legacy_lines is not None and len(legacy_lines) == len(lines_out):
                for line_meta, legacy_line in zip(lines_out, legacy_lines):
                    decoded_text = legacy_line["text"].strip()
                    if decoded_text:
                        line_meta["text"] = decoded_text
            pages_layout.append(lines_out)
        doc.close()
        return pages_layout
    except Exception as e:
        print(f"Structured PDF layout extraction error: {e}")
        return []


def extract_text_from_file(file_bytes: bytes, filename: str, flag_low_confidence: bool = False) -> str:
    """
    Determines file type and extracts clean text.

    `flag_low_confidence=True` is passed straight through to `parse_pdf` for
    a PDF upload - see `decode_pdf_with_legacy_fonts`'s docstring. Ignored
    for every other file type: there's nothing from this module to flag in
    a .docx, image or plain-text upload.
    """
    fname = filename.lower()
    if fname.endswith('.docx'):
        return parse_docx(file_bytes)
    elif fname.endswith('.pdf'):
        return parse_pdf(file_bytes, flag_low_confidence=flag_low_confidence)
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
