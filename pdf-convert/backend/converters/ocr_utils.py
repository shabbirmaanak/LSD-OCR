"""Shared OCR fallback: used by the other converters when a PDF page has no
extractable text layer at all (e.g. the page was flattened/exported as a
single image, with no live text for PyMuPDF/pdfplumber/pdf2docx to find).
In that case the only way to recover real, editable text is to read the
words off the rendered page image with Tesseract OCR."""

import io
from collections import Counter

import fitz  # PyMuPDF
import pytesseract
from PIL import Image

OCR_ZOOM = 1.5  # render pages at 1.5x resolution - balances OCR accuracy
# against speed, since this runs on CPU-limited free hosting and every
# page costs real wall-clock time.
OCR_CONFIG = "--psm 11"  # "sparse text": skips full-page layout analysis,
# which is both faster and a better fit for slide/poster-style pages where
# text sits in scattered blocks rather than continuous columns.


def page_has_text(page) -> bool:
    return bool(page.get_text("text").strip())


def render_page_image(page, zoom: float = OCR_ZOOM) -> Image.Image:
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


def _dominant_colors(image: Image.Image, box, quantize: int = 24):
    """Picks a (background, foreground) RGB pair for a cropped region: the
    most common quantized color is assumed to be the background, and the
    next sufficiently-different cluster is assumed to be the text color."""
    region = image.crop(box)
    pixels = list(region.getdata())
    if not pixels:
        return (255, 255, 255), (0, 0, 0)

    def q(c):
        return tuple((v // quantize) * quantize for v in c)

    ranked = Counter(q(p) for p in pixels).most_common(5)
    background = ranked[0][0]

    foreground = None
    for color, _ in ranked[1:]:
        if sum(abs(a - b) for a, b in zip(color, background)) > 60:
            foreground = color
            break
    if foreground is None:
        luminance = sum(background) / 3
        foreground = (0, 0, 0) if luminance > 128 else (255, 255, 255)

    return background, foreground


def ocr_page_lines(page, zoom: float = OCR_ZOOM, image: Image.Image = None):
    """OCRs a page image and returns lines in reading order:
    [{"text", "bbox" (pdf points x0,y0,x1,y1), "font_size_pt",
      "bg_color" (r,g,b), "fg_color" (r,g,b)}, ...]

    Pass `image` (from render_page_image) when the caller already rendered
    the page for its own purposes (e.g. to embed as a background picture),
    so the page isn't rasterized twice - each render holds a full-resolution
    bitmap in memory, which adds up fast on a memory-limited host.
    """
    if image is None:
        image = render_page_image(page, zoom)
    data = pytesseract.image_to_data(image, config=OCR_CONFIG, output_type=pytesseract.Output.DICT)

    lines = {}
    for i in range(len(data["text"])):
        word = data["text"][i].strip()
        if not word:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        entry = lines.setdefault(key, {"words": [], "x0": x, "y0": y, "x1": x + w, "y1": y + h})
        entry["words"].append(word)
        entry["x0"] = min(entry["x0"], x)
        entry["y0"] = min(entry["y0"], y)
        entry["x1"] = max(entry["x1"], x + w)
        entry["y1"] = max(entry["y1"], y + h)

    results = []
    for key in sorted(lines.keys()):
        entry = lines[key]
        text = " ".join(entry["words"]).strip()
        if not text:
            continue
        px_box = (entry["x0"], entry["y0"], entry["x1"], entry["y1"])
        bg, fg = _dominant_colors(image, px_box)
        pt_box = tuple(v / zoom for v in px_box)
        height_pt = pt_box[3] - pt_box[1]
        results.append(
            {
                "text": text,
                "bbox": pt_box,
                "font_size_pt": max(6, min(54, round(height_pt * 0.72))),
                "bg_color": bg,
                "fg_color": fg,
            }
        )
    return results
