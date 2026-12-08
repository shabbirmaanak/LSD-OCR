# Universal File Converter

**Live:** https://pdf-file-converter-lcdocr.onrender.com
(Render, free tier — separate service from `lsd-ocr-service`, no shared billing or code.)

A standalone document conversion tool. It is fully independent from the main
LSD OCR application in this repo (`/backend`, `/frontend` at the repo root) —
separate code, separate server process, separate port. Nothing here is
imported by, or shared with, the OCR tool.

## What it does

Converts between PDF and:

| Direction | Target | How |
|---|---|---|
| PDF → Word | `.docx` | `pdf2docx` rebuilds paragraphs, tables, images from the PDF layout |
| PDF → Excel | `.xlsx` | `pdfplumber` detects tables per page; plain text becomes rows if no table grid is found |
| PDF → PowerPoint | `.pptx` | one slide per page; text becomes positioned, editable text boxes, embedded images are carried over |
| PDF → JPG | `.jpg` / `.zip` | renders each page to an image via PyMuPDF (zipped if multi-page) |
| PDF → HTML | `.html` | PyMuPDF's per-page HTML extraction |
| PDF → Markdown | `.md` | `pymupdf4llm` layout-aware extraction |
| PDF → PDF/A | `.pdf` | Ghostscript, PDF/A-2b profile |
| Word/Excel/PowerPoint → PDF | `.pdf` | LibreOffice headless (`soffice --convert-to pdf`) — same rendering engine as the office suite itself |

## Important: reconstruction, not restoration

A PDF does not retain the original DOCX/XLSX/PPTX file structure. "PDF → Word"
etc. **rebuilds** a new file that looks and reads like the original using layout
analysis — it is not literally recovering the original editable file. Fidelity is
strong for PDF→Word and PDF→HTML/Markdown; PDF→Excel only works well when the PDF
actually has a clean table grid; PDF→PowerPoint approximates text box positions
and sizes rather than reproducing the exact original slide objects.

## Deployment note

This tool depends on **LibreOffice** and **Ghostscript** system binaries (for the
Office→PDF direction and PDF/A conversion). Those don't run in Vercel's Python
serverless functions — which is how the main repo (see root `vercel.json`) is
currently deployed. To host this tool, use a container-based platform instead
(Render, Railway, Fly.io, a VPS, Docker on any host) where those binaries can be
installed. It cannot be added to the existing root `vercel.json` as-is.

## Running locally

```bash
cd pdf-convert
pip install -r requirements.txt
./run.sh
```

Open http://localhost:8010

System dependencies (already installed in this container, needed wherever this
is deployed):

```bash
apt-get install -y ghostscript libreoffice
```

## API

- `GET /api/formats` — which target formats each source extension supports.
- `POST /api/convert` — multipart form with `file` and `target_format`; returns
  the converted file as a download.
