"""
Builds a synthetic LSD-script training corpus for Tesseract fine-tuning.

Converts sample_data/sample_alkanz.txt (legacy Alkanz-keyboard-encoded text)
into real Unicode Lisan al-Dawat script, then expands it into many more
training lines by recombining the real vocabulary, so text2image has enough
line variety to render per font/size combination.

Usage: python3 scripts/ocr_training/build_corpus.py > corpus.txt
"""

import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from backend.converter_engine import convert_text

SAMPLE_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "sample_data", "sample_alkanz.txt")
SYNTHETIC_LINES = 300
RANDOM_SEED = 42


def main():
    with open(SAMPLE_PATH, "r", encoding="utf-8") as f:
        raw = f.read()
    converted, _ = convert_text(raw, preset_key="alkanz_normal")

    lines = [l.strip() for l in converted.split("\n") if l.strip()]

    words = []
    for line in lines:
        for w in line.split():
            w = w.strip("()1234567890.:،؛؟")
            if len(w) >= 2:
                words.append(w)
    words = sorted(set(words))

    random.seed(RANDOM_SEED)
    synthetic = []
    for _ in range(SYNTHETIC_LINES):
        n = random.randint(3, 9)
        synthetic.append(" ".join(random.choice(words) for _ in range(n)))

    seen = set()
    final = []
    for line in lines + synthetic:
        if line not in seen:
            seen.add(line)
            final.append(line)

    print("\n".join(final))


if __name__ == "__main__":
    main()
