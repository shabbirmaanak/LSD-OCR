"""PDF -> Excel (.xlsx). Detects tables per page with pdfplumber; falls back
to one line of text per row when a page has no detectable table grid, and
falls back further to OCR when the page has no text layer at all."""

import io

import fitz  # PyMuPDF
import pdfplumber
from openpyxl import Workbook
from openpyxl.styles import Font

from . import ocr_utils


def convert(pdf_bytes: bytes) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)

    fitz_doc = fitz.open(stream=pdf_bytes, filetype="pdf")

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
                lines = [line.strip() for line in text.split("\n") if line.strip()]

                if not lines and i - 1 < len(fitz_doc):
                    # No text layer on this page - OCR it as a last resort.
                    lines = [entry["text"] for entry in ocr_utils.ocr_page_lines(fitz_doc[i - 1])]

                for line in lines:
                    sheet.cell(row=row_cursor, column=1, value=line)
                    row_cursor += 1

    fitz_doc.close()

    if not wb.sheetnames:
        wb.create_sheet(title="Sheet1")

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()
