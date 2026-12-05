"""
Turns a real scanned page (image + line-ordered .gt.txt) into a Tesseract
.box file, so the page can be fed to `tesseract ... lstm.train` for LSTM
fine-tuning. This is needed because -- unlike text2image's synthetic
renders, which emit exact character boxes for free -- a real scan has no
box data at all, and Tesseract's lstm.train config (file_type .bl) always
reads box files, never a bare .gt.txt.

Per-character boxes aren't required for LSTM training, only one box per
physical text LINE that roughly covers it, carrying that line's ground
truth text. So this script finds each line's vertical extent by grouping
the *geometry* of Tesseract's own layout analysis (image_to_data word
boxes, grouped by its line_num) -- which only needs to find where ink is,
not read it correctly -- and pairs each detected line with the matching
line from the manually-transcribed .gt.txt, in top-to-bottom order. If the
counts don't match (rare: a decorative rule, a multi-line heading sharing
one geometric line, etc.), it falls back to evenly-spaced horizontal bands
for that page instead, which is still a reasonable approximation for these
scans' consistent line spacing.

Usage: python3 make_box_from_gt.py <image> <gt.txt> <output .box path>
"""
import sys
from PIL import Image
import pytesseract


def detect_lines(image):
    data = pytesseract.image_to_data(image, config="--psm 6", output_type=pytesseract.Output.DICT)
    lines = {}
    for i in range(len(data["text"])):
        if not data["text"][i].strip():
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        l, t, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        if key not in lines:
            lines[key] = [l, t, l + w, t + h]
        else:
            box = lines[key]
            box[0] = min(box[0], l)
            box[1] = min(box[1], t)
            box[2] = max(box[2], l + w)
            box[3] = max(box[3], t + h)
    boxes = sorted(lines.values(), key=lambda b: b[1])
    return boxes


def even_bands(image, n):
    w, h = image.size
    band_h = h / n
    return [[0, int(i * band_h), w, int((i + 1) * band_h)] for i in range(n)]


def escape_box_text(text):
    # Tesseract box format: one field per line, text must not contain tabs
    # or newlines; spaces are fine for the lstm.train box convention.
    return text.replace("\t", " ").strip()


def main():
    img_path, gt_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    image = Image.open(img_path)
    w, h = image.size

    with open(gt_path, "r", encoding="utf-8") as f:
        gt_lines = [ln.rstrip("\n") for ln in f if ln.strip()]

    detected = detect_lines(image)
    if len(detected) == len(gt_lines):
        boxes = detected
    else:
        boxes = even_bands(image, len(gt_lines))

    with open(out_path, "w", encoding="utf-8") as f:
        for text, (left, top, right, bottom) in zip(gt_lines, boxes):
            text = escape_box_text(text)
            if not text:
                continue
            # Box format is bottom-left origin: flip y. Whole-line ground
            # truth uses the WordStr keyword, coordinates, then "#" + text
            # (not per-character boxes, which LSTM training doesn't need).
            box_bottom = h - bottom
            box_top = h - top
            f.write(f"WordStr {left} {box_bottom} {right} {box_top} 0 #{text}\n")


if __name__ == "__main__":
    main()
