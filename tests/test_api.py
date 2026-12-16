"""
Integration tests for LSD Non-AI Alkanz Converter FastAPI endpoints.
"""

import sys
import os
import io
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app import app

client = TestClient(app)


def test_get_presets_endpoint():
    response = client.get("/api/presets")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "alkanz_normal" in data["presets"]


def test_get_sample_endpoint():
    response = client.get("/api/sample")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "گتاب" in data["converted_text"]


def test_convert_endpoint():
    payload = {"text": "ككتاب سسند ثثول", "preset": "alkanz_normal"}
    response = client.post("/api/convert", data=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["converted_text"] == "گتاب ےند پول"
    assert data["replacements_count"] == 3


def test_image_convert_endpoint_rejected():
    # /api/convert deliberately rejects an image upload as a conversion
    # result: OCR has no trained handwriting model and unreliable
    # printed-text accuracy, so handing back its output as a "result"
    # looks like the tool is broken rather than like an unsupported input.
    # (The handwriting-sample-collection flow this image type still serves,
    # at /api/handwriting-samples, is a separate endpoint and unaffected.)
    sample_img_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "sample_data", "sample_lsd.png"))
    if os.path.exists(sample_img_path):
        with open(sample_img_path, "rb") as f:
            img_bytes = f.read()
        response = client.post(
            "/api/convert",
            files={"file": ("sample_lsd.png", io.BytesIO(img_bytes), "image/png")}
        )
        assert response.status_code == 400
        assert "photo" in response.json()["detail"].lower() or "scan" in response.json()["detail"].lower()


def test_scanned_pdf_convert_endpoint_rejected():
    # A PDF with no real text layer at all (the simplest stand-in for a
    # scanned/photographed page saved as PDF) must be rejected the same
    # way a raw image is, for the same reason - see
    # test_image_convert_endpoint_rejected above.
    import fitz
    doc = fitz.open()
    doc.new_page()
    pdf_bytes = doc.tobytes()
    doc.close()

    response = client.post(
        "/api/convert",
        files={"file": ("blank_scan.pdf", io.BytesIO(pdf_bytes), "application/pdf")}
    )
    assert response.status_code == 400
    assert "scan" in response.json()["detail"].lower()


def test_convert_endpoint_via_blob_url(monkeypatch):
    # Large files skip multipart entirely and arrive as a blob_url instead
    # (see api/blob-upload-token.mjs + the frontend's BLOB_UPLOAD_THRESHOLD_BYTES
    # branch); this exercises that path without touching the real Blob service.
    import backend.app as app_module

    class FakeGetResult:
        def __init__(self, body):
            self.body = body

    calls = {"get": [], "delete": []}

    class FakeVercelBlob:
        @staticmethod
        async def get_blob(url, access="private"):
            calls["get"].append((url, access))
            return FakeGetResult(b"kktb sssnd")

        @staticmethod
        async def delete_blob(url):
            calls["delete"].append(url)

    fake_vercel_module = type(sys)("vercel")
    fake_vercel_module.blob = FakeVercelBlob
    monkeypatch.setitem(sys.modules, "vercel", fake_vercel_module)
    monkeypatch.setitem(sys.modules, "vercel.blob", FakeVercelBlob)

    response = client.post(
        "/api/convert",
        data={
            "blob_url": "https://example.public.blob.vercel-storage.com/sample-abc123.txt",
            "blob_filename": "sample.txt",
            "preset": "alkanz_normal",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["filename"] == "sample.txt"
    assert calls["get"] == [("https://example.public.blob.vercel-storage.com/sample-abc123.txt", "private")]
    assert calls["delete"] == ["https://example.public.blob.vercel-storage.com/sample-abc123.txt"]


def test_export_docx_endpoint():
    payload = {
        "title": "Test LSD Document",
        "text": "بسم الله الرحمن الرحيم\nگتاب ےند",
        "font_name": "Amiri",
        "font_size": 14
    }
    response = client.post("/api/export-docx", json=payload)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert len(response.content) > 1000


def test_fonts_endpoints():
    # Test GET /api/fonts
    res_get = client.get("/api/fonts")
    assert res_get.status_code == 200
    assert res_get.json()["success"] is True

    # Test POST /api/upload-font
    test_filename = "TempTestFont.ttf"
    target_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend", "fonts", test_filename))
    
    try:
        fake_font = io.BytesIO(b"Fake Font Binary Data")
        res_post = client.post(
            "/api/upload-font",
            files={"file": (test_filename, fake_font, "font/ttf")}
        )
        assert res_post.status_code == 200
        assert res_post.json()["success"] is True
        assert res_post.json()["font_name"] == "TempTestFont"
    finally:
        if os.path.exists(target_path):
            os.remove(target_path)
