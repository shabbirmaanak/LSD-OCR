"""
Exports admin-approved handwriting samples from the Turso database into the
standard Tesseract ground-truth layout (one image + one .gt.txt file per
sample), ready to feed into a handwriting-specific fine-tuning run.

There is no synthetic substitute for this data -- it only exists once real
users submit handwritten pages through the "This is Handwritten" flow in the
app and an admin approves them at /admin.

Usage:
    TURSO_DATABASE_URL=... TURSO_AUTH_TOKEN=... \
        python3 scripts/ocr_training/export_handwriting_samples.py ./handwriting_gt
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from backend import db


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 export_handwriting_samples.py <output_dir>")
        sys.exit(1)
    out_dir = sys.argv[1]
    os.makedirs(out_dir, exist_ok=True)

    if not db.is_configured():
        print("TURSO_DATABASE_URL is not set -- nothing to export.")
        sys.exit(1)

    samples = db.list_handwriting_samples(status="approved")
    print(f"Found {len(samples)} approved handwriting samples.")

    for s in samples:
        row = db.get_handwriting_sample_image(s["id"])
        if row is None:
            continue
        ext = "jpg" if "jpeg" in row["image_mime"] else row["image_mime"].split("/")[-1]
        base = os.path.join(out_dir, f"handwriting_{s['id']}")
        with open(f"{base}.{ext}", "wb") as f:
            f.write(row["image_blob"])
        with open(f"{base}.gt.txt", "w", encoding="utf-8") as f:
            f.write(s["transcription"])

    print(f"Wrote {len(samples)} image/ground-truth pairs to {out_dir}")


if __name__ == "__main__":
    main()
