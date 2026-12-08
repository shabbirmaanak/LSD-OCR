"""PDF -> Excel (.xlsx). Detects tables per page with pdfplumber; falls back to one
line of text per row when a page has no detectable table grid."""

import io

import pdfplumber
from openpyxl import Workbook
from openpyxl.styles import Font


def convert(pdf_bytes: bytes) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            sheet = wb.create_sheet(title=f"Page {i}"[:31])
            tables = page.extract_tables()

            row_cursor = 1
            if tables:
                for table in tables:
                    for row in table:
                        for col_idx, cell in enumerate(row, start=1):
                            sheet.cell(row=row_cursor, column=col_idx, value=cell if cell is not None else "")
                        row_cursor += 1
                    row_cursor += 1  # blank row between tables
                    if row_cursor == 2:
                        for col_idx in range(1, len(table[0]) + 1 if table else 1):
                            sheet.cell(row=1, column=col_idx).font = Font(bold=True)
            else:
                text = page.extract_text() or ""
                for line in text.split("\n"):
                    if line.strip():
                        sheet.cell(row=row_cursor, column=1, value=line.strip())
                        row_cursor += 1

    if not wb.sheetnames:
        wb.create_sheet(title="Sheet1")

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()
