"""PDF -> Markdown. Uses pymupdf4llm for layout-aware extraction (headings,
lists, tables); falls back to a plain heuristic if that library errors out."""

import os
import tempfile

import fitz  # PyMuPDF


def _fallback(pdf_bytes: bytes) -> str:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    parts = []
    for page in doc:
        text = page.get_text("text")
        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
            if len(line) < 60 and not line.endswith((".", ",", ":", ";")):
                parts.append(f"## {line}")
            else:
                parts.append(line)
        parts.append("")
    doc.close()
    return "\n".join(parts)


def convert(pdf_bytes: bytes) -> bytes:
    try:
        import pymupdf4llm

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            tmp_path = tmp.name
        try:
            md_text = pymupdf4llm.to_markdown(tmp_path)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
    except Exception as e:
        print(f"pymupdf4llm failed, using fallback markdown extraction: {e}")
        md_text = _fallback(pdf_bytes)

    return md_text.encode("utf-8")
