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

- Trained on ~300 corpus lines (one real sample document plus recombined
  vocabulary from it) for 800 iterations — a working proof of concept, not a
  final model. On a held-out font/size test, it measured ~4.5% character
  error rate, versus ~15-22% for stock Tesseract Arabic/Urdu models.
- A couple of fonts in `frontend/fonts/` are missing glyphs for some Urdu
  letters (e.g. ٹ ں ے), which `text2image` silently drops during training.
  Worth checking those font files if OCR output on real scans keeps confusing
  those letters.
- The real accuracy gains will come from feeding it genuine scanned pages
  (not synthetic renders) as more become available — add them to
  `sample_data/` and include them in the training corpus.
- Requires the `tesseract-ocr` binary on the host. Where that isn't available
  (e.g. some serverless deploy targets), `ocr_engine.py` falls back to
  EasyOCR, which does not use this fine-tuned model.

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

Currently contains a pilot batch from `B1_384323_DMH2214_v1.pdf` (4 of its 9
pages). Many more scanned books are queued; each needs the same manual
page-by-page transcription before it can be added here.
