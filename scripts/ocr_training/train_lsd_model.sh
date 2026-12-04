#!/bin/bash
# Fine-tunes a Tesseract LSTM model on the Kanz/Bohra fonts, starting from
# Tesseract's "best" Urdu model (the closest match to LSD's Perso-Arabic
# letterforms: پ ٹ چ ڈ ژ گ ں ے are Urdu-specific, not in standard Arabic).
#
# Requires: tesseract-ocr, tesseract training tools (text2image, lstmtraining,
# combine_tessdata), fontconfig. Install on Debian/Ubuntu with:
#   apt-get install -y tesseract-ocr tesseract-ocr-ara tesseract-ocr-urd
#
# Usage: bash scripts/ocr_training/train_lsd_model.sh
set -e

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORKDIR="${1:-/tmp/lsd_ocr_training}"
FONTS=("Kanz-al-Marjaan" "AL-KANZ Medium" "Kanz-al-Yaqoot" "Kanz-al-Lulu")
SIZES=(20 26 32)

mkdir -p "$WORKDIR/train_images"
cd "$WORKDIR"

# 1. Register the bundled Kanz fonts with fontconfig so text2image can find them
mkdir -p ~/.fonts
cp "$REPO_ROOT"/frontend/fonts/*.ttf ~/.fonts/
fc-cache -f ~/.fonts

# 2. Build the training corpus from real LSD-script text
python3 "$REPO_ROOT/scripts/ocr_training/build_corpus.py" > corpus.txt
echo "Corpus: $(wc -l < corpus.txt) lines"

# 3. Download the base model to fine-tune from (Tesseract's best Urdu LSTM)
if [ ! -f urd_best.traineddata ]; then
  curl -sL -o urd_best.traineddata \
    https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/urd.traineddata
fi
combine_tessdata -e urd_best.traineddata urd_best.lstm

# 4. Render synthetic training pages per font/size and convert to lstmf
rm -f train_images/*
i=0
for font in "${FONTS[@]}"; do
  for size in "${SIZES[@]}"; do
    base="train_images/lsd_${i}"
    text2image --text=corpus.txt --outputbase="$base" --font="$font" \
      --fonts_dir=~/.fonts --ptsize=$size --resolution=300 --max_pages=3
    i=$((i + 1))
  done
done
for f in train_images/*.tif; do
  base="${f%.tif}"
  tesseract "$f" "$base" --psm 6 lstm.train
done
ls train_images/*.lstmf | sed 's|^|./|' > train_listfile.txt

# 5. Fine-tune. Bump --max_iterations and feed a bigger/more varied corpus
#    (more real scanned pages, not just synthetic recombinations) for a
#    further accuracy improvement beyond this proof-of-concept pass.
mkdir -p output
lstmtraining --continue_from urd_best.lstm --model_output output/lsd \
  --traineddata urd_best.traineddata --train_listfile train_listfile.txt \
  --max_iterations 800 --target_error_rate 0.5

BEST=$(ls output/lsd_*.checkpoint | sort -t_ -k2 -n | head -1)
lstmtraining --stop_training --continue_from "$BEST" \
  --traineddata urd_best.traineddata --model_output output/lsd_final

mkdir -p "$REPO_ROOT/backend/tessdata"
cp output/lsd_final "$REPO_ROOT/backend/tessdata/lsd.traineddata"
echo "Wrote $REPO_ROOT/backend/tessdata/lsd.traineddata (best checkpoint: $BEST)"
