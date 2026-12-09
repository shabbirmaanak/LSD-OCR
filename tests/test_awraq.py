"""
Automated unit tests for the Awraq Booklet Converter imposition engine.
"""

import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import fitz

from backend.awraq_engine import _compute_imposition_order, generate_awraq_sets


def _make_numbered_pdf(num_pages: int) -> bytes:
    doc = fitz.open()
    for i in range(1, num_pages + 1):
        page = doc.new_page(width=420, height=595)
        page.insert_text((100, 300), f"PAGE {i}", fontsize=30)
    data = doc.tobytes()
    doc.close()
    return data


def _quadrant_text(page):
    w = page.rect.width
    h = page.rect.height
    left = page.get_text("text", clip=fitz.Rect(0, 0, w / 2, h)).strip()
    right = page.get_text("text", clip=fitz.Rect(w / 2, 0, w, h)).strip()
    return left, right


def test_imposition_order_rtl_16_pages():
    order = _compute_imposition_order(16)
    assert order[0] == {"sheet": 1, "front_left": 1, "front_right": 16, "back_left": 15, "back_right": 2}
    assert order[-1] == {"sheet": 4, "front_left": 7, "front_right": 10, "back_left": 9, "back_right": 8}


def test_imposition_order_rejects_non_multiple_of_4():
    try:
        _compute_imposition_order(10)
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_generate_sets_full_signature():
    pdf_bytes = _make_numbered_pdf(16)
    result = generate_awraq_sets(pdf_bytes, final_size="A5", pages_per_set=16)

    assert result["num_sets"] == 1
    s = result["sets"][0]
    assert s["sheet_count"] == 4
    assert s["blank_pages_added"] == 0

    doc = fitz.open(stream=s["combined_pdf"], filetype="pdf")
    assert doc.page_count == 8  # 4 sheets x front/back
    l, r = _quadrant_text(doc[0])
    assert l == "PAGE 1" and r == "PAGE 16"
    l, r = _quadrant_text(doc[1])
    assert l == "PAGE 15" and r == "PAGE 2"
    doc.close()


def test_generate_sets_splits_long_document_and_pads_last_set():
    pdf_bytes = _make_numbered_pdf(20)
    result = generate_awraq_sets(pdf_bytes, final_size="A5", pages_per_set=16, split_sides=True)

    assert result["num_sets"] == 2
    first, second = result["sets"]

    assert first["page_start"] == 1 and first["page_end"] == 16
    assert first["blank_pages_added"] == 0
    assert first["sheet_count"] == 4

    # Last set has only 4 real pages left -> rounds up to the nearest
    # multiple of 4 (4), not the full pages_per_set (16).
    assert second["page_start"] == 17 and second["page_end"] == 20
    assert second["real_page_count"] == 4
    assert second["blank_pages_added"] == 0
    assert second["sheet_count"] == 1

    fronts = fitz.open(stream=second["fronts_pdf"], filetype="pdf")
    backs = fitz.open(stream=second["backs_pdf"], filetype="pdf")
    assert fronts.page_count == 1
    assert backs.page_count == 1
    l, r = _quadrant_text(fronts[0])
    assert l == "PAGE 17" and r == "PAGE 20"
    l, r = _quadrant_text(backs[0])
    assert l == "PAGE 19" and r == "PAGE 18"
    fronts.close()
    backs.close()


def test_generate_sets_pads_short_last_set_with_blanks():
    pdf_bytes = _make_numbered_pdf(6)
    result = generate_awraq_sets(pdf_bytes, final_size="A5", pages_per_set=16)

    assert result["num_sets"] == 1
    s = result["sets"][0]
    assert s["real_page_count"] == 6
    assert s["blank_pages_added"] == 2  # rounded up to 8 pages / 2 sheets
    assert s["sheet_count"] == 2

    doc = fitz.open(stream=s["combined_pdf"], filetype="pdf")
    l, r = _quadrant_text(doc[0])  # sheet 1 front: left=1, right=8(blank)
    assert l == "PAGE 1" and r == ""
    doc.close()


def test_rejects_invalid_pages_per_set():
    pdf_bytes = _make_numbered_pdf(4)
    try:
        generate_awraq_sets(pdf_bytes, pages_per_set=10)
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_rejects_invalid_final_size():
    pdf_bytes = _make_numbered_pdf(4)
    try:
        generate_awraq_sets(pdf_bytes, final_size="A6")
        assert False, "expected ValueError"
    except ValueError:
        pass
