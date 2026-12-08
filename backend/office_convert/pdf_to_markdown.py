"""PDF -> Markdown. Heuristic extraction with PyMuPDF: short, non-sentence
lines become headings, everything else stays as body text, and detected
tables are rendered as markdown tables. No extra dependency beyond pymupdf,
which this project already uses."""

import fitz  # PyMuPDF


def _table_to_markdown(rows) -> str:
    if not rows:
        return ""
    lines = []
    header = rows[0]
    lines.append("|" + "|".join(str(c) if c is not None else "" for c in header) + "|")
    lines.append("|" + "|".join("---" for _ in header) + "|")
    for row in rows[1:]:
        lines.append("|" + "|".join(str(c) if c is not None else "" for c in row) + "|")
    return "\n".join(lines)


def convert(pdf_bytes: bytes) -> bytes:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    parts = []

    for page in doc:
        found_tables = page.find_tables()
        table_rects = [fitz.Rect(t.bbox) for t in found_tables.tables]

        # Only text blocks that fall outside any detected table are emitted
        # as plain lines, so table content isn't duplicated below.
        for block in page.get_text("blocks"):
            x0, y0, x1, y1, block_text = block[0], block[1], block[2], block[3], block[4]
            block_rect = fitz.Rect(x0, y0, x1, y1)
            if any(block_rect.intersects(tr) for tr in table_rects):
                continue
            for line in block_text.split("\n"):
                stripped = line.strip()
                if not stripped:
                    continue
                if len(stripped) < 60 and not stripped.endswith((".", ",", ":", ";")):
                    parts.append(f"## {stripped}")
                else:
                    parts.append(stripped)

        for table in found_tables.tables:
            parts.append("")
            parts.append(_table_to_markdown(table.extract()))

        parts.append("")

    doc.close()
    return "\n".join(parts).encode("utf-8")
