"""PDF -> PDF/A (archival format). Uses Ghostscript's built-in PDF/A-2b profile."""

import os
import subprocess
import tempfile


def convert(pdf_bytes: bytes) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as src:
        src.write(pdf_bytes)
        src_path = src.name

    dst_path = src_path.replace(".pdf", "_pdfa.pdf")

    try:
        result = subprocess.run(
            [
                "gs",
                "-dPDFA=2",
                "-dBATCH",
                "-dNOPAUSE",
                "-dNOOUTERSAVE",
                "-sColorConversionStrategy=UseDeviceIndependentColor",
                "-sProcessColorModel=DeviceRGB",
                "-sDEVICE=pdfwrite",
                "-dPDFACompatibilityPolicy=1",
                f"-sOutputFile={dst_path}",
                src_path,
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )

        if result.returncode != 0 or not os.path.exists(dst_path):
            raise RuntimeError(f"Ghostscript PDF/A conversion failed: {result.stderr}")

        with open(dst_path, "rb") as f:
            return f.read()
    finally:
        for p in (src_path, dst_path):
            if os.path.exists(p):
                os.remove(p)
