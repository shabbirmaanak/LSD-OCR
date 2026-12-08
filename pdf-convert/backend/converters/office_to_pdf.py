"""Word/Excel/PowerPoint -> PDF, via LibreOffice headless. This is the reverse
direction: turning an editable Office file into a PDF, with full fidelity since
LibreOffice is the same rendering engine the office suite itself uses."""

import glob
import os
import subprocess
import tempfile


def convert(file_bytes: bytes, source_ext: str) -> bytes:
    """source_ext: 'docx' | 'xlsx' | 'pptx' (without the dot)."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        src_path = os.path.join(tmp_dir, f"input.{source_ext}")
        with open(src_path, "wb") as f:
            f.write(file_bytes)

        # A unique user profile per call avoids soffice's profile-lock conflicts
        # when multiple conversions run concurrently.
        profile_dir = os.path.join(tmp_dir, "lo_profile")
        result = subprocess.run(
            [
                "soffice",
                "--headless",
                "--norestore",
                f"-env:UserInstallation=file://{profile_dir}",
                "--convert-to", "pdf",
                "--outdir", tmp_dir,
                src_path,
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )

        pdf_matches = glob.glob(os.path.join(tmp_dir, "*.pdf"))
        if result.returncode != 0 or not pdf_matches:
            raise RuntimeError(f"LibreOffice conversion failed: {result.stderr or result.stdout}")

        with open(pdf_matches[0], "rb") as f:
            return f.read()
