"""PDF -> Excel (.xlsx). Detects tables per page using PyMuPDF's built-in table
finder (no extra dependency beyond pymupdf, which this project already uses);
falls back to one line of text per row when a page has no detectable table."""

import io

import fitz  # PyMuPDF
from openpyxl import Workbook
from openpyxl.styles import Font


def convert(pdf_bytes: bytes) -> bytes:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    wb = Workbook()
    wb.remove(wb.active)

    for i, page in enumerate(doc, start=1):
        sheet = wb.create_sheet(title=f"Page {i}"[:31])
        found_tables = page.find_tables()

        row_cursor = 1
        if found_tables.tables:
            for table in found_tables.tables:
                rows = table.extract()
                for r, row in enumerate(rows):
                    for col_idx, cell in enumerate(row, start=1):
                        c = sheet.cell(row=row_cursor, column=col_idx, value=cell if cell is not None else "")
                        if r == 0:
                            c.font = Font(bold=True)
                    row_cursor += 1
                row_cursor += 1  # blank row between tables
        else:
            text = page.get_text("text") or ""
            for line in text.split("\n"):
                if line.strip():
                    sheet.cell(row=row_cursor, column=1, value=line.strip())
                    row_cursor += 1

    doc.close()

    if not wb.sheetnames:
        wb.create_sheet(title="Sheet1")

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()
