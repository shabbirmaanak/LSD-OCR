"""PDF -> PowerPoint (.pptx). Rebuilds one slide per page: text blocks become
positioned, editable text boxes (sized to match the original layout) and any
embedded images are carried over at their original position."""

import io

import fitz  # PyMuPDF
from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor

EMU_PER_POINT = 12700  # PDF points -> EMU


def _add_textbox(slide, block):
    x0, y0, x1, y1 = block["bbox"]
    width_pt = max(x1 - x0, 1)
    height_pt = max(y1 - y0, 1)

    lines = block.get("lines", [])
    full_text = "\n".join(
        "".join(span.get("text", "") for span in line.get("spans", []))
        for line in lines
    ).strip()
    if not full_text:
        return

    # Estimate font size from the first span's height, clamped to a sane range.
    font_size_pt = 12
    for line in lines:
        for span in line.get("spans", []):
            if span.get("size"):
                font_size_pt = max(6, min(54, round(span["size"])))
                break
        break

    box = slide.shapes.add_textbox(
        Emu(int(x0 * EMU_PER_POINT)),
        Emu(int(y0 * EMU_PER_POINT)),
        Emu(int(width_pt * EMU_PER_POINT)),
        Emu(int(height_pt * EMU_PER_POINT)),
    )
    tf = box.text_frame
    tf.word_wrap = True
    tf.text = full_text
    for para in tf.paragraphs:
        for run in para.runs:
            run.font.size = Pt(font_size_pt)
            run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)


def _add_images(slide, page, doc):
    for img_info in page.get_images(full=True):
        xref = img_info[0]
        try:
            rects = page.get_image_rects(xref)
        except Exception:
            rects = []
        if not rects:
            continue
        try:
            base_image = doc.extract_image(xref)
            img_bytes = base_image["image"]
        except Exception:
            continue

        for rect in rects:
            slide.shapes.add_picture(
                io.BytesIO(img_bytes),
                Emu(int(rect.x0 * EMU_PER_POINT)),
                Emu(int(rect.y0 * EMU_PER_POINT)),
                Emu(int(rect.width * EMU_PER_POINT)),
                Emu(int(rect.height * EMU_PER_POINT)),
            )


def convert(pdf_bytes: bytes) -> bytes:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    prs = Presentation()

    blank_layout = prs.slide_layouts[6]

    if len(doc) > 0:
        first_page = doc[0]
        prs.slide_width = Emu(int(first_page.rect.width * EMU_PER_POINT))
        prs.slide_height = Emu(int(first_page.rect.height * EMU_PER_POINT))

    for page in doc:
        slide = prs.slides.add_slide(blank_layout)

        _add_images(slide, page, doc)

        text_dict = page.get_text("dict")
        for block in text_dict.get("blocks", []):
            if block.get("type") == 0:  # text block
                _add_textbox(slide, block)

    doc.close()

    output = io.BytesIO()
    prs.save(output)
    return output.getvalue()
