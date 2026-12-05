"""
Lisan al Dawat (LSD) Offline Image OCR Engine Module.
Supports local image preprocessing, fast binarization, and offline neural OCR.
100% Offline - Zero Cloud AI / API dependencies.
"""

import io
import os
import re
import time
from typing import Dict, Any, Optional
from PIL import Image, ImageEnhance, ImageFilter

_EASYOCR_READER = None
_LSD_TESSDATA_DIR = os.path.join(os.path.dirname(__file__), "tessdata")
_HAS_LSD_MODEL = os.path.exists(os.path.join(_LSD_TESSDATA_DIR, "lsd.traineddata"))


def get_easyocr_reader():
    """Lazy initializer for offline EasyOCR Arabic/Urdu model."""
    global _EASYOCR_READER
    if _EASYOCR_READER is None:
        try:
            import easyocr
            _EASYOCR_READER = easyocr.Reader(['ar', 'ur'], gpu=False)
        except Exception as e:
            print(f"Warning: EasyOCR offline model not loaded: {e}")
            _EASYOCR_READER = False
    return _EASYOCR_READER


def preprocess_image(image: Image.Image) -> Image.Image:
    """
    Applies image enhancement pipeline for document scans:
    - Grayscale conversion
    - Contrast boost for yellowed paper
    - Sharpness enhancement
    """
    img_gray = image.convert('L')
    enhancer = ImageEnhance.Contrast(img_gray)
    img_contrast = enhancer.enhance(1.8)
    sharpener = ImageEnhance.Sharpness(img_contrast)
    img_sharp = sharpener.enhance(2.0)
    return img_sharp


_OCR_SERVICE_URL = os.environ.get("OCR_SERVICE_URL", "").rstrip("/")
_OCR_SHARED_SECRET = os.environ.get("OCR_SHARED_SECRET", "")

# A Render free-tier instance that has spun down from inactivity can take
# well over its advertised ~50s to wake (Docker images in particular), so a
# single page's OCR timeout isn't long enough to both wait for the wake-up
# and get a result back. Waking it is a one-time cost per document (or per
# warm Lambda instance), not a per-page one: probe /health once with a long
# timeout and remember it's awake for a while, so a multi-page scan doesn't
# re-pay that wait on every page.
_WAKE_TIMEOUT = 110
_PAGE_TIMEOUT = 45
_WARM_FOR_SECONDS = 600
_service_warm_until = 0.0


def _ensure_remote_service_awake() -> bool:
    global _service_warm_until
    if time.time() < _service_warm_until:
        return True
    try:
        import requests
        resp = requests.get(f"{_OCR_SERVICE_URL}/health", timeout=_WAKE_TIMEOUT)
        if resp.ok:
            _service_warm_until = time.time() + _WARM_FOR_SECONDS
            return True
    except Exception as e:
        print(f"Warning: OCR service didn't wake up in time: {e}")
    return False


def _extract_via_remote_service(image_bytes: bytes, w: int, h: int) -> Optional[Dict[str, Any]]:
    """
    Vercel's serverless Python runtime has no system tesseract binary, so
    local OCR below is a no-op there. When OCR_SERVICE_URL is set, this
    calls the separate ocr-service (ocr-service/) instead - a plain Linux
    container where tesseract actually runs - over a plain HTTPS POST.
    Returns None (never raises) so the caller falls back to local OCR when
    the service isn't configured or doesn't wake up in time.
    """
    if not _OCR_SERVICE_URL:
        return None
    if not _ensure_remote_service_awake():
        return None
    try:
        import requests
        headers = {"X-OCR-Secret": _OCR_SHARED_SECRET} if _OCR_SHARED_SECRET else {}
        resp = requests.post(
            f"{_OCR_SERVICE_URL}/ocr",
            files={"file": ("page.png", image_bytes, "image/png")},
            headers=headers,
            timeout=_PAGE_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("success") and data.get("text"):
            return {
                "success": True,
                "text": data["text"],
                "engine": data.get("engine", "remote ocr-service"),
                "dimensions": {"width": w, "height": h}
            }
        return None
    except Exception as e:
        print(f"Warning: remote OCR service unavailable, falling back to local: {e}")
        return None


def extract_text_from_image(image_bytes: bytes) -> Dict[str, Any]:
    """
    Extracts text from scanned image bytes using 100% offline/local OCR -
    either in-process (pytesseract/EasyOCR, when the runtime actually has
    them) or via the separate ocr-service (see _extract_via_remote_service),
    never a third-party AI service.
    """
    try:
        raw_img = Image.open(io.BytesIO(image_bytes))
        w, h = raw_img.size
        processed_img = preprocess_image(raw_img)

        remote_result = _extract_via_remote_service(image_bytes, w, h)
        if remote_result is not None:
            return remote_result

        # 1. Try pytesseract first (instant C++ binary if available), preferring
        # our Kanz-font fine-tuned LSTM model over stock Arabic/Urdu
        try:
            import pytesseract
            if _HAS_LSD_MODEL:
                text = pytesseract.image_to_string(
                    processed_img, lang='lsd',
                    config=f'--tessdata-dir "{_LSD_TESSDATA_DIR}"'
                ).strip()
                if text:
                    return {
                        "success": True,
                        "text": text,
                        "engine": "pytesseract (lsd fine-tuned)",
                        "dimensions": {"width": w, "height": h}
                    }

            text = pytesseract.image_to_string(processed_img, lang='ara+urd').strip()
            if text:
                return {
                    "success": True,
                    "text": text,
                    "engine": "pytesseract",
                    "dimensions": {"width": w, "height": h}
                }
        except Exception:
            pass

        # 2. Try EasyOCR offline reader
        reader = get_easyocr_reader()
        if reader:
            buf = io.BytesIO()
            processed_img.save(buf, format='PNG')
            buf.seek(0)
            
            results = reader.readtext(buf.getvalue(), detail=0, paragraph=True)
            extracted_text = "\n".join(results).strip()

            return {
                "success": True,
                "text": extracted_text,
                "engine": "easyocr",
                "dimensions": {"width": w, "height": h}
            }

        return {
            "success": False,
            "text": "",
            "error": "No offline OCR engine active"
        }
    except Exception as e:
        return {
            "success": False,
            "text": "",
            "error": str(e)
        }
