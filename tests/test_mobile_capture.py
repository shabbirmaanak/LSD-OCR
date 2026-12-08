"""
Tests for the mobile capture compilation module and endpoint.
"""

import sys
import os
import io

import fitz
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app import app
from backend.mobile_capture import images_to_pdf, compile_captured_pages_to_docx

client = TestClient(app)

SAMPLE_IMAGE_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "sample_data", "sample_lsd.png")
)


def _sample_image_bytes() -> bytes:
    with open(SAMPLE_IMAGE_PATH, "rb") as f:
        return f.read()


def test_images_to_pdf_combines_multiple_pages():
    img_bytes = _sample_image_bytes()
    pdf_bytes = images_to_pdf([(img_bytes, "page1.png"), (img_bytes, "page2.png")])
    doc = fitz.open("pdf", pdf_bytes)
    assert len(doc) == 2
    doc.close()


def test_compile_captured_pages_to_docx_produces_multipage_document():
    img_bytes = _sample_image_bytes()
    docx_bytes = compile_captured_pages_to_docx(
        [(img_bytes, "page1.png"), (img_bytes, "page2.png")],
        preset_key="alkanz_normal",
        title="Test Capture"
    )
    assert len(docx_bytes) > 1000


def test_compile_captured_pages_endpoint_docx():
    img_bytes = _sample_image_bytes()
    response = client.post(
        "/api/compile-captured-pages",
        files=[
            ("files", ("page1.png", io.BytesIO(img_bytes), "image/png")),
            ("files", ("page2.png", io.BytesIO(img_bytes), "image/png")),
        ],
        data={"preset": "alkanz_normal", "export_format": "docx", "title": "Test Capture"}
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert len(response.content) > 1000


def test_compile_captured_pages_endpoint_searchable_pdf():
    img_bytes = _sample_image_bytes()
    response = client.post(
        "/api/compile-captured-pages",
        files=[
            ("files", ("page1.png", io.BytesIO(img_bytes), "image/png")),
        ],
        data={"preset": "alkanz_normal", "export_format": "searchable_pdf", "title": "Test Capture"}
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert len(response.content) > 100


def test_compile_captured_pages_endpoint_rejects_empty():
    response = client.post(
        "/api/compile-captured-pages",
        files=[],
        data={"preset": "alkanz_normal", "export_format": "docx"}
    )
    assert response.status_code in (400, 422)
