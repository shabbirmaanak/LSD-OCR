FROM python:3.11-slim

# LibreOffice (Office <-> PDF), Ghostscript (PDF/A) and Tesseract (OCR
# fallback for PDFs with no text layer) are system binaries, not Python
# packages - needed for the conversions that pure-Python libraries can't do
# with full fidelity.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice \
    ghostscript \
    tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY frontend ./frontend

ENV PORT=8010
EXPOSE 8010

CMD ["sh", "-c", "uvicorn backend.app:app --host 0.0.0.0 --port ${PORT}"]
