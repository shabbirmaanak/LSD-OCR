"""
LSD-OCR scanned-document OCR microservice.

Vercel's serverless Python runtime has no system `tesseract` binary and
can't install one, so the main app's scanned-PDF/handwriting OCR (Mode B)
can't run there. This is a small, separate service - a plain Linux
container with `tesseract-ocr` actually installed - that the main app
calls over HTTP just for that one job. It runs the same fine-tuned "lsd"
Tesseract model as local development, 100% offline/local OCR, no third-
party AI - the image never leaves infrastructure the project controls.
"""

import io
import os

from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from PIL import Image, ImageEnhance

app = FastAPI(title="LSD-OCR OCR microservice")

_TESSDATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tessdata")
_SHARED_SECRET = os.environ.get("OCR_SHARED_SECRET", "")


def _check_secret(x_ocr_secret: str | None) -> None:
    if _SHARED_SECRET and x_ocr_secret != _SHARED_SECRET:
        raise HTTPException(status_code=401, detail="Invalid or missing X-OCR-Secret header")


def _preprocess(image: Image.Image) -> Image.Image:
    gray = image.convert("L")
    gray = ImageEnhance.Contrast(gray).enhance(1.8)
    gray = ImageEnhance.Sharpness(gray).enhance(2.0)
    return gray


@app.get("/health")
def health():
    has_model = os.path.exists(os.path.join(_TESSDATA_DIR, "lsd.traineddata"))
    return {"status": "ok", "has_lsd_model": has_model}


@app.post("/ocr")
async def ocr(file: UploadFile = File(...), x_ocr_secret: str | None = Header(default=None)):
    _check_secret(x_ocr_secret)
    try:
        import pytesseract

        raw = await file.read()
        image = Image.open(io.BytesIO(raw))
        processed = _preprocess(image)

        text = pytesseract.image_to_string(
            processed, lang="lsd", config=f'--tessdata-dir "{_TESSDATA_DIR}"'
        ).strip()
        engine = "pytesseract (lsd fine-tuned)"

        if not text:
            text = pytesseract.image_to_string(processed, lang="ara+urd").strip()
            engine = "pytesseract (ara+urd fallback)"

        return {"success": bool(text), "text": text, "engine": engine}
    except Exception as e:
        return {"success": False, "text": "", "error": str(e)}
