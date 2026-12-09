"""
Word (.docx) Document Generator for Lisan al Dawat (LSD) OCR System.
Configures native Right-To-Left (RTL) XML properties, Arabic font styling,
and paragraph structure so generated documents render cleanly in MS Word & LibreOffice.
"""

import os
import io
import re
from collections import Counter
from typing import List, Dict, Any, Optional
from docx import Document
from docx.shared import Inches, Mm, Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def create_element(name: str) -> OxmlElement:
    """Helper to create an OpenXML element."""
    return OxmlElement(name)


def set_element_rtl(element) -> None:
    """Sets w:rtl tag on an OpenXML element (rPr or pPr)."""
    rtl_elem = create_element('w:rtl')
    element.append(rtl_elem)


def set_paragraph_rtl(paragraph) -> None:
    """Enforces Right-To-Left paragraph properties and alignment in docx."""
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    pPr = paragraph._p.get_or_add_pPr()
    
    # Enable bidi (bi-directional / RTL paragraph)
    bidi_elem = create_element('w:bidi')
    pPr.append(bidi_elem)


def set_run_arabic_font(run, font_name: str = "Amiri", font_size_pt: int = 14, is_bold: bool = False, is_header: bool = False):
    """Configures run font properties specifically for Arabic / Lisan al Dawat script."""
    run.font.name = font_name
    run.font.size = Pt(font_size_pt)
    run.bold = is_bold
    
    # Set complex script (cs) font properties in XML
    rPr = run._r.get_or_add_rPr()
    
    # w:rFonts with w:cs and w:ascii/w:hAnsi
    rFonts = create_element('w:rFonts')
    rFonts.set(qn('w:ascii'), font_name)
    rFonts.set(qn('w:hAnsi'), font_name)
    rFonts.set(qn('w:cs'), font_name)
    rPr.append(rFonts)
    
    # Set RTL flag on the run
    rtl_elem = create_element('w:rtl')
    rPr.append(rtl_elem)
    
    if is_header:
        run.font.color.rgb = RGBColor(15, 76, 129)  # Bohra blue/teal accent header color


def generate_lsd_docx(
    pages_data: List[Dict[str, Any]],
    document_title: str = "Lisan al Dawat Extracted Document",
    include_images: bool = True,
    font_name: str = "Al-Kanz",
    font_size: int = 14
) -> bytes:
    """
    Generates a native Word (.docx) binary stream from OCR extracted pages.
    """
    doc = Document()
    
    # Set page margins to standard 1 inch
    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)
        sectPr = section._sectPr
        bidi_sect = create_element('w:bidi')
        sectPr.append(bidi_sect)

    # Embed Official LSD Seal Logo Header if available
    logo_path = os.path.join(os.path.dirname(__file__), "..", "frontend", "img", "logo.png")
    if os.path.exists(logo_path):
        try:
            logo_p = doc.add_paragraph()
            logo_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            logo_p.add_run().add_picture(logo_path, width=Inches(1.2))
        except Exception as e:
            print(f"Could not attach logo to docx: {e}")

    # Document Header / Title
    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title_p.add_run(document_title)
    set_run_arabic_font(title_run, font_name=font_name, font_size_pt=20, is_bold=True, is_header=True)
    
    # Bismillah / Header Banner line
    subtitle_p = doc.add_paragraph()
    set_paragraph_rtl(subtitle_p)
    subtitle_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_run = subtitle_p.add_run("بسم الله الرحمن الرحيم")
    set_run_arabic_font(sub_run, font_name=font_name, font_size_pt=18, is_bold=True, is_header=True)
    
    doc.add_paragraph()  # Blank spacing

    # Iterate over pages
    for i, page in enumerate(pages_data):
        page_num = page.get("page_num", i + 1)
        raw_text = page.get("text", "").strip()
        img_bytes = page.get("image_bytes")
        
        if i > 0:
            doc.add_page_break()
        
        # Page Section Header
        header_p = doc.add_paragraph()
        set_paragraph_rtl(header_p)
        h_run = header_p.add_run(f"الصفحة - {page_num}")
        set_run_arabic_font(h_run, font_name=font_name, font_size_pt=12, is_bold=True, is_header=False)
        header_p.paragraph_format.space_after = Pt(6)
        
        # Split page content into paragraphs
        lines = raw_text.split('\n')
        for line in lines:
            line_str = line.strip()
            if not line_str:
                continue
            
            p = doc.add_paragraph()
            set_paragraph_rtl(p)
            p.paragraph_format.line_spacing = 1.3
            p.paragraph_format.space_after = Pt(8)
            
            # Check if line looks like a title/heading
            is_heading = line_str.startswith("#") or len(line_str) < 40 and not line_str.endswith(".")
            
            clean_line = line_str.lstrip("#").strip()
            r = p.add_run(clean_line)
            set_run_arabic_font(
                r,
                font_name=font_name,
                font_size_pt=font_size + (2 if is_heading else 0),
                is_bold=is_heading
            )
            
        # Optionally attach scanned page image
        if include_images and img_bytes:
            try:
                img_p = doc.add_paragraph()
                img_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                img_stream = io.BytesIO(img_bytes)
                img_p.add_run().add_picture(img_stream, width=Inches(4.5))
                
                caption_p = doc.add_paragraph()
                caption_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                cap_run = caption_p.add_run(f"(صورة الصفحة الممسوحة ضوئياً {page_num})")
                set_run_arabic_font(cap_run, font_name=font_name, font_size_pt=10, is_bold=False)
            except Exception as e:
                print(f"Warning: Could not attach image for page {page_num}: {e}")

    # Save to binary buffer
    output_stream = io.BytesIO()
    doc.save(output_stream)
    output_stream.seek(0)
    return output_stream.getvalue()


def _most_common_font_size(sizes: List[float]) -> float:
    """Mode of font sizes, bucketed to the nearest 0.5pt to group near-identical values."""
    if not sizes:
        return 12.0
    buckets = Counter(round(s * 2) / 2 for s in sizes)
    return buckets.most_common(1)[0][0]


def generate_lsd_docx_structured(
    pages_layout: List[List[Dict[str, Any]]],
    document_title: str = "Lisan al Dawat Document",
    font_name: str = "Al-Kanz",
    base_font_size: int = 14,
) -> bytes:
    """
    Generates a .docx that approximates the original PDF's layout: relative
    font sizes (headings larger/bold), centered lines kept centered, and
    spacing between lines preserved where the gap was unusually large.
    Built from the structured extraction in doc_parser.extract_structured_pdf,
    independent of any later free-text edits in the plain editor.
    """
    doc = Document()

    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)
        sectPr = section._sectPr
        bidi_sect = create_element('w:bidi')
        sectPr.append(bidi_sect)

    logo_path = os.path.join(os.path.dirname(__file__), "..", "frontend", "img", "logo.png")
    if os.path.exists(logo_path):
        try:
            logo_p = doc.add_paragraph()
            logo_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            logo_p.add_run().add_picture(logo_path, width=Inches(1.2))
        except Exception as e:
            print(f"Could not attach logo to docx: {e}")

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title_p.add_run(document_title)
    set_run_arabic_font(title_run, font_name=font_name, font_size_pt=20, is_bold=True, is_header=True)
    doc.add_paragraph()

    all_sizes = [ln["font_size"] for page in pages_layout for ln in page if ln.get("font_size")]
    body_size = _most_common_font_size(all_sizes)
    if not body_size or body_size <= 0:
        body_size = 12.0

    for page_idx, page_lines in enumerate(pages_layout):
        if page_idx > 0:
            doc.add_page_break()

        for line in page_lines:
            text = (line.get("text") or "").strip()
            if not text:
                continue

            p = doc.add_paragraph()
            set_paragraph_rtl(p)

            if line.get("align") == "center":
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            # otherwise keep the RIGHT alignment set_paragraph_rtl already applied

            ratio = (line.get("font_size", body_size) / body_size) if body_size else 1.0
            ratio = max(0.75, min(ratio, 2.5))
            size_pt = round(base_font_size * ratio)

            space_before = line.get("space_before", 0.0) or 0.0
            if space_before > (body_size * 0.6):
                p.paragraph_format.space_before = Pt(min(space_before * 0.5, 24.0))

            p.paragraph_format.line_spacing = 1.3
            p.paragraph_format.space_after = Pt(4)

            r = p.add_run(text)
            set_run_arabic_font(
                r,
                font_name=font_name,
                font_size_pt=size_pt,
                is_bold=bool(line.get("bold")),
                is_header=(ratio > 1.3),
            )

    output_stream = io.BytesIO()
    doc.save(output_stream)
    output_stream.seek(0)
    return output_stream.getvalue()



# ---------------------------------------------------------------------------
# Page Number Pagination Tool
# Inserts live Word PAGE/NUMPAGES fields into an existing .docx's
# header/footer, modeled after an "Insert Page Numbers" dialog
# (format, start-from, margin, text size, alignment, odd/even placement,
# custom text pattern, skip first page, overwrite existing).
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(r'(\*pages\*|\*page\*)', re.IGNORECASE)


def _length_from_value(value: float, unit: str):
    """Converts a numeric margin value + unit string into a python-docx Length."""
    unit = (unit or "mm").strip().lower()
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 5.0
    if unit in ("in", "inch", "inches"):
        return Inches(value)
    if unit == "cm":
        return Cm(value)
    if unit == "pt":
        return Pt(value)
    return Mm(value)


def _clear_header_footer_part(part):
    """Removes all existing paragraph content from a header/footer part,
    keeping (and clearing) a single paragraph to write new content into."""
    paragraphs = part.paragraphs
    for p in paragraphs[1:]:
        p._p.getparent().remove(p._p)
    if paragraphs:
        paragraphs[0].clear()
        return paragraphs[0]
    return part.add_paragraph()


def _apply_run_font(
    run,
    font_name: Optional[str],
    font_size_pt: int,
    bidi_lang: Optional[str] = None,
) -> None:
    """Sets size on a run and, when given, its ascii/hAnsi/cs typeface (the
    w:cs face is what makes Arabic script/digit glyphs pick the right font)
    and complex-script language (what lets Word's own "Numeral" display
    setting shape digits as Eastern Arabic/Hindi for this run)."""
    run.font.size = Pt(font_size_pt)
    if font_name:
        run.font.name = font_name
    rPr = run._r.get_or_add_rPr()
    if font_name:
        rFonts = rPr.find(qn('w:rFonts'))
        if rFonts is None:
            rFonts = create_element('w:rFonts')
            rPr.append(rFonts)
        rFonts.set(qn('w:ascii'), font_name)
        rFonts.set(qn('w:hAnsi'), font_name)
        rFonts.set(qn('w:cs'), font_name)
    if bidi_lang:
        lang_elem = rPr.find(qn('w:lang'))
        if lang_elem is None:
            lang_elem = create_element('w:lang')
            rPr.append(lang_elem)
        lang_elem.set(qn('w:bidi'), bidi_lang)


def _add_field_run(
    paragraph,
    field_name: str,
    font_size_pt: int,
    font_name: Optional[str] = None,
    bidi_lang: Optional[str] = None,
):
    """Appends a live Word field (e.g. PAGE, NUMPAGES) to a paragraph."""
    run = paragraph.add_run()
    _apply_run_font(run, font_name, font_size_pt, bidi_lang)

    fld_begin = create_element('w:fldChar')
    fld_begin.set(qn('w:fldCharType'), 'begin')

    instr_text = create_element('w:instrText')
    instr_text.set(qn('xml:space'), 'preserve')
    instr_text.text = f' {field_name} '

    run._r.append(fld_begin)
    run._r.append(instr_text)

    sep_run = paragraph.add_run()
    _apply_run_font(sep_run, font_name, font_size_pt, bidi_lang)
    fld_separate = create_element('w:fldChar')
    fld_separate.set(qn('w:fldCharType'), 'separate')
    sep_run._r.append(fld_separate)

    cached_run = paragraph.add_run("1")
    _apply_run_font(cached_run, font_name, font_size_pt, bidi_lang)

    end_run = paragraph.add_run()
    _apply_run_font(end_run, font_name, font_size_pt, bidi_lang)
    fld_end = create_element('w:fldChar')
    fld_end.set(qn('w:fldCharType'), 'end')
    end_run._r.append(fld_end)


def _write_page_number_text(
    paragraph,
    text_pattern: str,
    font_size_pt: int,
    alignment,
    font_name: Optional[str] = None,
    bidi_lang: Optional[str] = None,
) -> None:
    """Builds the literal + field runs for a pattern like 'Page *page* of *pages*'.
    When `bidi_lang` is set (e.g. 'ar-SA'), every run -- including the live
    PAGE/NUMPAGES field runs -- is tagged as that complex-script language, so
    Word's own "Numeral" display setting (Options > Advanced > Show document
    content > Numeral: Context/Hindi) has a chance to render the field's
    digits as Eastern Arabic/Urdu. This is a Word *application* setting, not
    something a file can force outright -- literal text in the pattern is
    guaranteed to use the selected font/digits regardless."""
    paragraph.alignment = alignment
    parts = _TOKEN_RE.split(text_pattern or "*page*")
    for part in parts:
        if not part:
            continue
        lowered = part.lower()
        if lowered == '*page*':
            _add_field_run(paragraph, 'PAGE', font_size_pt, font_name, bidi_lang)
        elif lowered == '*pages*':
            _add_field_run(paragraph, 'NUMPAGES', font_size_pt, font_name, bidi_lang)
        else:
            run = paragraph.add_run(part)
            _apply_run_font(run, font_name, font_size_pt, bidi_lang)


def _set_section_page_numbering(section, start_from: int, number_format: str) -> None:
    """Sets the section's starting page number and numeral format (1 vs 01)."""
    sectPr = section._sectPr
    pgNumType = sectPr.find(qn('w:pgNumType'))
    if pgNumType is None:
        pgNumType = create_element('w:pgNumType')
        sectPr.append(pgNumType)
    pgNumType.set(qn('w:start'), str(max(1, int(start_from))))
    pgNumType.set(qn('w:fmt'), 'decimalZero' if number_format == '01' else 'decimal')


def add_page_numbers_to_docx(docx_bytes: bytes, options: Dict[str, Any]) -> bytes:
    """
    Opens an existing .docx and inserts live page-number fields into its
    header/footer according to `options`:

        format: "1" | "01"
        start_from: int
        margin: float
        margin_unit: "mm" | "cm" | "in" | "pt"
        text_size: int (pt)
        align: "left" | "center" | "right"
        odd_placement: "top" | "bottom"
        even_placement: "top" | "bottom"
        text: str, e.g. "Page *page* of *pages*"
        skip_first_page: bool
        overwrite: bool
        font_name: str, e.g. "Amiri" (applied to every run, including the
            field runs, via w:rFonts w:ascii/w:hAnsi/w:cs)
        digit_style: "western" | "eastern_arabic" | "persian" -- since the
            page/total count comes from a *live* Word field, the digit shape
            Word displays for it is Word's own "Numeral" setting
            (File > Options > Advanced > Show document content), not
            something this file can force. Choosing a non-Western style here
            only tags the field's run as that complex-script language, which
            gives Word's "Context"/"Hindi" Numeral option a chance to shape
            it; literal words in the text pattern are unaffected either way.
    """
    doc = Document(io.BytesIO(docx_bytes))

    number_format = "01" if str(options.get("format")) == "01" else "1"
    start_from = int(options.get("start_from", 1) or 1)
    margin_len = _length_from_value(options.get("margin", 5), options.get("margin_unit", "mm"))
    text_size = int(options.get("text_size", 12) or 12)
    align_key = str(options.get("align", "center")).lower()
    align_map = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
    }
    alignment = align_map.get(align_key, WD_ALIGN_PARAGRAPH.CENTER)

    odd_placement = str(options.get("odd_placement", "bottom")).lower()
    even_placement = str(options.get("even_placement", "bottom")).lower()
    text_pattern = options.get("text") or "*page*"
    skip_first_page = bool(options.get("skip_first_page", False))
    overwrite = bool(options.get("overwrite", True))
    font_name = (options.get("font_name") or "").strip() or None
    digit_style = str(options.get("digit_style", "western")).lower()
    bidi_lang = {"eastern_arabic": "ar-SA", "persian": "ur-PK"}.get(digit_style)

    needs_odd_even = odd_placement != even_placement
    if needs_odd_even:
        doc.settings.odd_and_even_pages_header_footer = True

    for section in doc.sections:
        _set_section_page_numbering(section, start_from, number_format)
        section.header_distance = margin_len
        section.footer_distance = margin_len

        if skip_first_page:
            section.different_first_page_header_footer = True
            _clear_header_footer_part(section.first_page_header)
            _clear_header_footer_part(section.first_page_footer)

        # Odd pages (and, when placements match, even pages too) use the
        # section's primary header/footer.
        targets = [(section.header, section.footer, odd_placement)]
        if needs_odd_even:
            targets.append((section.even_page_header, section.even_page_footer, even_placement))

        for header_part, footer_part, placement in targets:
            number_part = header_part if placement == "top" else footer_part
            other_part = footer_part if placement == "top" else header_part

            if overwrite:
                number_paragraph = _clear_header_footer_part(number_part)
                _clear_header_footer_part(other_part)
            else:
                number_paragraph = number_part.add_paragraph()

            _write_page_number_text(
                number_paragraph, text_pattern, text_size, alignment, font_name, bidi_lang
            )

    output_stream = io.BytesIO()
    doc.save(output_stream)
    output_stream.seek(0)
    return output_stream.getvalue()
