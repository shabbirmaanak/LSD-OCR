# LSD Script OCR Training

`backend/tessdata/lsd.traineddata` is a Tesseract LSTM model fine-tuned on the
bundled Kanz/Bohra fonts (Al-Kanz, Kanz-al-Marjaan, Kanz-al-Yaqoot,
Kanz-al-Lulu), so scanned/photographed pages in these fonts OCR far more
accurately than with stock Tesseract. `backend/ocr_engine.py` uses it
automatically when the file is present, falling back to stock Arabic/Urdu
models or EasyOCR otherwise.

No AI/LLM is involved — this is classical LSTM-based OCR, the same kind of
engine Tesseract has always used, just retrained on these specific fonts.

## How it was built

1. `build_corpus.py` converts `sample_data/sample_alkanz.txt` (real document
   text, legacy-encoded) into proper Unicode LSD script, then recombines its
   real vocabulary into extra synthetic lines for more training variety.
2. `train_lsd_model.sh` renders that corpus with each Kanz font (via
   `text2image`, with Tesseract's built-in scan-noise/rotation simulation),
   converts the renders to `.lstmf` training files, and fine-tunes Tesseract's
   "best" Urdu LSTM model on them (Urdu, not Arabic, because LSD script
   reuses Urdu's extended letters: پ ٹ چ ڈ ژ گ ں ے).

Re-run `bash scripts/ocr_training/train_lsd_model.sh` any time to retrain —
e.g. after adding more real sample documents to `sample_data/`, which is the
single biggest way to improve accuracy further.

## Current state / known limits

- Trained on ~300 synthetic corpus lines plus 22 real scanned pages (see
  below) for 800 iterations — a working proof of concept, not a final model.
  On a held-out *synthetic* font/size test, it measured ~4.5% character
  error rate, versus ~15-22% for stock Tesseract Arabic/Urdu models.
- **On real scanned pages, accuracy is still poor** (character error rate
  close to 100% on a held-out real-page eval -- see "Real scanned printed
  books" below) and 22 real training pages made only a marginal, inconclusive
  difference against the synthetic-only baseline on that same eval. This is
  expected: this book is dense, heavily-diacritized classical Arabic
  interleaved with Gujarati-influenced vernacular, which the stock Urdu base
  model has essentially never seen, and 22 pages is a tiny training set for
  that much complexity. Treat current OCR output on real scans as a rough
  draft for a human to correct, not a reliable transcription -- the
  Suggest-Fix / admin-review flow exists for exactly this reason. The real
  fix is more transcribed real pages (hundreds, not dozens); each book added
  to `printed_corpus/raw_pages/` and re-run through `train_lsd_model.sh`
  should move this further.
- A couple of fonts in `frontend/fonts/` are missing glyphs for some Urdu
  letters (e.g. ٹ ں ے), which `text2image` silently drops during training.
  Worth checking those font files if OCR output on real scans keeps confusing
  those letters.
- Requires the `tesseract-ocr` binary on the host. Where that isn't available
  (e.g. most serverless deploy targets, including Vercel's Python runtime,
  which has no system binaries), `ocr_engine.py` falls back to EasyOCR, which
  does not use this fine-tuned model at all -- the OCR feature on such a
  deployment is unaffected by anything in this file.

## Handwriting

This model is trained on printed Kanz fonts only -- it will do poorly on
handwritten pages, which have no font file to render synthetic training data
from. There is no way around that: a handwriting reader can only be trained
on real handwritten samples with known-correct transcriptions, and none
exist in this project yet.

To start collecting them, the app's "This is Handwritten" flow (shown after
uploading a photo of an image) lets anyone submit a photo plus its correct
transcription; `/admin` has a "Handwriting Samples" tab to review submissions
before they count. Once a meaningful number are approved, run:

    python3 scripts/ocr_training/export_handwriting_samples.py ./handwriting_gt

to export them as image/`.gt.txt` ground-truth pairs, and adapt
`train_lsd_model.sh`'s training step to use those `.lstmf` files (generated
the same way, via `tesseract image.ext base --psm 6 lstm.train`) instead of
synthetic renders. Handwriting is far more visually varied than print, so
expect to need hundreds of real samples before accuracy is usable, and more
after that to keep improving it.

## Real scanned printed books (not synthetic)

`printed_corpus/raw_pages/<book_slug>/page_NNN.png` + `page_NNN.gt.txt` are
real scanned pages from physical books (lithographed/printed Lisan al-Dawat
and Arabic texts), each manually transcribed, in the same image+`.gt.txt`
ground-truth layout as the handwriting samples above (`tesseract image.png
base --psm 6 lstm.train`). Unlike the handwriting flow, these never go
through the admin-review queue -- that queue is for the live public
Suggest-Fix feature, not bulk historical-corpus transcription. A page with no
matching `.gt.txt` was intentionally skipped (photo covers, blank leaves,
barcode labels -- not useful running-text training material), so the
training step should only pick up pages that have both files.

Currently contains 25 pages across 2 books: a pilot batch from
`B1_384323_DMH2214_v1.pdf` (4 of its 9 pages) and `B_399373_DMH2516_v1.pdf`
(21 of its 25 pages). `make_box_from_gt.py` turns each page's image +
line-ordered `.gt.txt` into the `.box` file Tesseract's `lstm.train` config
requires (it always reads box data, never a bare `.gt.txt`), using
Tesseract's own line-geometry detection to find each line's extent since
per-character precision isn't needed for LSTM training.

`train_lsd_model.sh` holds 3 of these real pages out of training as a fixed
eval set (`HOLDOUT_REL` in the script) specifically to measure whether real
data is actually helping, rather than trusting synthetic-only metrics.

Many more scanned books are queued (rasterized but not yet transcribed, in
their own `raw_pages/<book_slug>/` folders) -- each needs the same manual
page-by-page transcription before it's useful for training. At ~3,000 pages
remaining across 15 books, this is a large amount of further manual work;
the 25 pages done so far are not enough to meaningfully fix real-scan
accuracy on their own (see "Current state / known limits" above).
