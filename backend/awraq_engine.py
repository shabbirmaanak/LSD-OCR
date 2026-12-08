"""
Awraq Booklet Converter Engine.

Splits a long PDF (e.g. a 100+ page sermon) into printable booklet "sets"
(signatures). Each set is imposed 2-up, front-and-back, in Right-To-Left
saddle-stitch order, ready to fold and staple:

    16 content pages per set  ->  4 physical sheets, each printed on both
    sides. Folding the 4 sheets together (nested, one inside the other)
    and stapling the spine produces a 16-page RTL booklet.

Final page size is what the reader sees (A5 or A4). The sheet fed into the
printer is the next ISO size up (A4 for an A5 booklet, A3 for an A4
booklet) because two final-size pages sit side by side on each side of the
sheet before it is folded in half.
"""

import math
from typing import Any, Dict, List, Optional

import fitz  # PyMuPDF

# Final (reader-facing) page size -> sheet size fed into the printer.
FINAL_SHEET_MAP: Dict[str, str] = {
    "A5": "A4",
    "A4": "A3",
}

MIN_PAGES_PER_SET = 4
MAX_PAGES_PER_SET = 64


def _mm_to_pt(mm: float) -> float:
    return mm * 2.834645669


def _dims(final_size: str):
    """Returns (final_w, final_h, sheet_w, sheet_h) in points.
    Final page is portrait. Sheet is landscape (2x final width)."""
    final_w, final_h = fitz.paper_size(final_size.lower())
    sheet_fmt = FINAL_SHEET_MAP[final_size]
    sheet_port_w, sheet_port_h = fitz.paper_size(sheet_fmt.lower())
    sheet_w, sheet_h = sheet_port_h, sheet_port_w  # rotate to landscape
    return final_w, final_h, sheet_w, sheet_h


def _compute_imposition_order(n: int) -> List[Dict[str, int]]:
    """
    Returns the saddle-stitch sheet order (outermost sheet first) for a
    signature of n pages (n must be a multiple of 4), laid out for
    Right-To-Left binding (the spine ends up on the right edge of the
    closed booklet).

    Each entry gives the 1-indexed, set-local page number placed in each
    quadrant of that sheet.
    """
    if n % 4 != 0 or n < 4:
        raise ValueError("Signature size must be a positive multiple of 4")

    sheets = n // 4
    order = []
    for i in range(1, sheets + 1):
        order.append({
            "sheet": i,
            "front_left": 2 * (i - 1) + 1,
            "front_right": n - 2 * (i - 1),
            "back_left": n - 2 * i + 1,
            "back_right": 2 * i,
        })
    return order


def _render_sheet_side(
    doc: "fitz.Document",
    src_doc: "fitz.Document",
    page_indices: List[Optional[int]],
    left_1based: int,
    right_1based: int,
    sheet_w: float,
    sheet_h: float,
    margin_pt: float,
    gutter_pt: float,
):
    """Creates one physical sheet-side page in `doc`, placing the source
    pages for the left and right quadrant (set-local 1-indexed slots)."""
    pg = doc.new_page(width=sheet_w, height=sheet_h)
    half_w = sheet_w / 2

    left_rect = fitz.Rect(margin_pt, margin_pt, half_w - gutter_pt, sheet_h - margin_pt)
    right_rect = fitz.Rect(half_w + gutter_pt, margin_pt, sheet_w - margin_pt, sheet_h - margin_pt)

    left_src = page_indices[left_1based - 1] if 0 < left_1based <= len(page_indices) else None
    right_src = page_indices[right_1based - 1] if 0 < right_1based <= len(page_indices) else None

    if left_src is not None:
        pg.show_pdf_page(left_rect, src_doc, left_src, keep_proportion=True)
    if right_src is not None:
        pg.show_pdf_page(right_rect, src_doc, right_src, keep_proportion=True)

    return pg


def generate_awraq_sets(
    pdf_bytes: bytes,
    final_size: str = "A5",
    pages_per_set: int = 16,
    margin_mm: float = 6.0,
    gutter_mm: float = 8.0,
    split_sides: bool = False,
) -> Dict[str, Any]:
    """
    Converts an input PDF into a list of booklet "sets".

    Returns a dict:
        {
          "total_source_pages": int,
          "final_size": "A5"|"A4",
          "sheet_size": "A4"|"A3",
          "pages_per_set": int,
          "num_sets": int,
          "sets": [
            {
              "set_index": 1,
              "page_start": 1, "page_end": 16,
              "real_page_count": 16, "blank_pages_added": 0,
              "sheet_count": 4, "total_set_pages": 16,
              "combined_pdf": bytes,          # auto-duplex, print-ready
              "fronts_pdf": bytes | None,      # only if split_sides
              "backs_pdf": bytes | None,
            }, ...
          ]
        }
    """
    final_size = (final_size or "A5").upper()
    if final_size not in FINAL_SHEET_MAP:
        raise ValueError("final_size must be 'A4' or 'A5'")

    if pages_per_set % 4 != 0 or not (MIN_PAGES_PER_SET <= pages_per_set <= MAX_PAGES_PER_SET):
        raise ValueError(
            f"pages_per_set must be a multiple of 4 between {MIN_PAGES_PER_SET} and {MAX_PAGES_PER_SET}"
        )

    src_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        total_pages = src_doc.page_count
        if total_pages == 0:
            raise ValueError("Uploaded PDF has no pages")

        final_w, final_h, sheet_w, sheet_h = _dims(final_size)
        margin_pt = _mm_to_pt(margin_mm)
        gutter_pt = _mm_to_pt(gutter_mm)

        num_sets = math.ceil(total_pages / pages_per_set)
        sets_out = []

        for set_idx in range(num_sets):
            start = set_idx * pages_per_set
            end = min(start + pages_per_set, total_pages)
            real_pages = list(range(start, end))  # 0-based source page indices
            real_count = len(real_pages)

            # Round the final signature up to the nearest multiple of 4
            # (not always the full pages_per_set) to avoid wasting paper
            # on a short last set.
            n = max(4, math.ceil(real_count / 4) * 4)
            blanks_needed = n - real_count
            page_indices: List[Optional[int]] = real_pages + [None] * blanks_needed

            order = _compute_imposition_order(n)

            combined_doc = fitz.open()
            for sheet in order:
                _render_sheet_side(
                    combined_doc, src_doc, page_indices,
                    sheet["front_left"], sheet["front_right"],
                    sheet_w, sheet_h, margin_pt, gutter_pt,
                )
                _render_sheet_side(
                    combined_doc, src_doc, page_indices,
                    sheet["back_left"], sheet["back_right"],
                    sheet_w, sheet_h, margin_pt, gutter_pt,
                )
            combined_bytes = combined_doc.tobytes(garbage=4, deflate=True)
            combined_doc.close()

            fronts_bytes = None
            backs_bytes = None
            if split_sides:
                fronts_doc = fitz.open()
                backs_doc = fitz.open()
                for sheet in order:
                    _render_sheet_side(
                        fronts_doc, src_doc, page_indices,
                        sheet["front_left"], sheet["front_right"],
                        sheet_w, sheet_h, margin_pt, gutter_pt,
                    )
                for sheet in order:
                    _render_sheet_side(
                        backs_doc, src_doc, page_indices,
                        sheet["back_left"], sheet["back_right"],
                        sheet_w, sheet_h, margin_pt, gutter_pt,
                    )
                fronts_bytes = fronts_doc.tobytes(garbage=4, deflate=True)
                backs_bytes = backs_doc.tobytes(garbage=4, deflate=True)
                fronts_doc.close()
                backs_doc.close()

            sets_out.append({
                "set_index": set_idx + 1,
                "page_start": start + 1,
                "page_end": end,
                "real_page_count": real_count,
                "blank_pages_added": blanks_needed,
                "sheet_count": n // 4,
                "total_set_pages": n,
                "combined_pdf": combined_bytes,
                "fronts_pdf": fronts_bytes,
                "backs_pdf": backs_bytes,
            })

        return {
            "total_source_pages": total_pages,
            "final_size": final_size,
            "sheet_size": FINAL_SHEET_MAP[final_size],
            "pages_per_set": pages_per_set,
            "num_sets": num_sets,
            "sets": sets_out,
        }
    finally:
        src_doc.close()
