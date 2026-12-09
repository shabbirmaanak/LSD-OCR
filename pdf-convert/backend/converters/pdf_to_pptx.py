"""PDF -> PowerPoint (.pptx). Rebuilds one slide per page: text blocks become
positioned, editable text boxes (sized to match the original layout) and any
embedded images are carried over at their original position.

When a page has no text layer at all (e.g. it was exported as a flattened
image, with nothing for PyMuPDF to extract), the page image is kept as a
visual reference and OCR'd text is overlaid on top in real, editable text
boxes - each masked with a rectangle sampled from the surrounding color so
it reads cleanly instead of duplicating the baked-in pixels underneath."""

import io

import fitz  # PyMuPDF
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor

from . import ocr_utils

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


def _add_ocr_overlay_slide(slide, page):
    # No text layer to work with - render the full page once as a background
    # picture so any non-text design (icons, colors, graphics) survives, and
    # reuse that same rendered image for OCR below rather than rendering the
    # page a second time. JPEG keeps the embedded copy small: a presentation
    # worth of full-resolution PNGs adds up fast on a memory-limited host.
    image = ocr_utils.render_page_image(page)
    img_bytes = io.BytesIO()
    image.save(img_bytes, format="JPEG", quality=70)
    img_bytes.seek(0)

    page_w_pt, page_h_pt = page.rect.width, page.rect.height
    slide.shapes.add_picture(
        img_bytes,
        Emu(0),
        Emu(0),
        Emu(int(page_w_pt * EMU_PER_POINT)),
        Emu(int(page_h_pt * EMU_PER_POINT)),
    )

    for line in ocr_utils.ocr_page_lines(page, image=image):
        x0, y0, x1, y1 = line["bbox"]
        width_pt = max(x1 - x0, 1)
        height_pt = max(y1 - y0, 1)
        pad_pt = height_pt * 0.15

        # Opaque rectangle masks the baked-in pixels so the editable text on
        # top doesn't visually double up with the picture underneath.
        rect = slide.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            Emu(int((x0 - pad_pt) * EMU_PER_POINT)),
            Emu(int((y0 - pad_pt) * EMU_PER_POINT)),
            Emu(int((width_pt + 2 * pad_pt) * EMU_PER_POINT)),
            Emu(int((height_pt + 2 * pad_pt) * EMU_PER_POINT)),
        )
        rect.fill.solid()
        rect.fill.fore_color.rgb = RGBColor(*line["bg_color"])
        rect.line.fill.background()
        rect.shadow.inherit = False

        box = slide.shapes.add_textbox(
            Emu(int(x0 * EMU_PER_POINT)),
            Emu(int(y0 * EMU_PER_POINT)),
            Emu(int(width_pt * EMU_PER_POINT)),
            Emu(int(height_pt * EMU_PER_POINT)),
        )
        tf = box.text_frame
        tf.word_wrap = True
        tf.text = line["text"]
        for para in tf.paragraphs:
            for run in para.runs:
                run.font.size = Pt(line["font_size_pt"])
                run.font.color.rgb = RGBColor(*line["fg_color"])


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

        if ocr_utils.page_has_text(page):
            _add_images(slide, page, doc)
            text_dict = page.get_text("dict")
            for block in text_dict.get("blocks", []):
                if block.get("type") == 0:  # text block
                    _add_textbox(slide, block)
        else:
            _add_ocr_overlay_slide(slide, page)

    doc.close()

    output = io.BytesIO()
    prs.save(output)
    return output.getvalue()
