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

# 3b. If a fine-tuned model already exists from a previous run, continue
#    training from it (not from stock Urdu) so new real-page data builds on
#    top of the earlier synthetic-only fine-tune instead of redoing it.
BASE_TRAINEDDATA="urd_best.traineddata"
BASE_LSTM="urd_best.lstm"
if [ -f "$REPO_ROOT/backend/tessdata/lsd.traineddata" ]; then
  cp "$REPO_ROOT/backend/tessdata/lsd.traineddata" lsd_before.traineddata
  combine_tessdata -e lsd_before.traineddata lsd_before.lstm
  BASE_TRAINEDDATA="lsd_before.traineddata"
  BASE_LSTM="lsd_before.lstm"
  echo "Continuing fine-tune from existing backend/tessdata/lsd.traineddata"
fi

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

# 4b. Fold in real scanned book pages (image + .gt.txt ground truth from
#    printed_corpus/raw_pages/), holding a few out as an eval set (never
#    trained on) so the accuracy gain from real data can be measured.
REAL_PAGES_DIR="$REPO_ROOT/scripts/ocr_training/printed_corpus/raw_pages"
HOLDOUT_REL=(
  "b1_384323_dmh2214_v1/page_007"
  "b_399373_dmh2516_v1/page_010"
  "b_399373_dmh2516_v1/page_023"
)
mkdir -p real_train real_eval
n_train=0
n_eval=0
while IFS= read -r gt; do
  base="${gt%.gt.txt}"
  img=""
  [ -f "$base.jpg" ] && img="$base.jpg"
  [ -f "$base.png" ] && img="$base.png"
  [ -z "$img" ] && continue
  rel="${base#$REAL_PAGES_DIR/}"
  slug="$(echo "$rel" | tr '/' '__')"
  ext="${img##*.}"
  holdout=false
  for h in "${HOLDOUT_REL[@]}"; do
    [ "$rel" = "$h" ] && holdout=true && break
  done
  if $holdout; then
    cp "$img" "real_eval/${slug}.${ext}"
    cp "$gt" "real_eval/${slug}.gt.txt"
    python3 "$REPO_ROOT/scripts/ocr_training/make_box_from_gt.py" \
      "real_eval/${slug}.${ext}" "real_eval/${slug}.gt.txt" "real_eval/${slug}.box"
    tesseract "real_eval/${slug}.${ext}" "real_eval/${slug}" --psm 6 lstm.train
    n_eval=$((n_eval + 1))
  else
    cp "$img" "real_train/${slug}.${ext}"
    cp "$gt" "real_train/${slug}.gt.txt"
    python3 "$REPO_ROOT/scripts/ocr_training/make_box_from_gt.py" \
      "real_train/${slug}.${ext}" "real_train/${slug}.gt.txt" "real_train/${slug}.box"
    tesseract "real_train/${slug}.${ext}" "real_train/${slug}" --psm 6 lstm.train
    n_train=$((n_train + 1))
  fi
done < <(find "$REAL_PAGES_DIR" -name '*.gt.txt' | sort)
ls real_train/*.lstmf >> train_listfile.txt
ls real_eval/*.lstmf > real_eval_listfile.txt
echo "Real scanned pages: $n_train in training, $n_eval held out for eval"

# 5. Fine-tune. Bump --max_iterations and feed a bigger/more varied corpus
#    (more real scanned pages, not just synthetic recombinations) for a
#    further accuracy improvement beyond this proof-of-concept pass.
mkdir -p output
lstmtraining --continue_from "$BASE_LSTM" --model_output output/lsd \
  --traineddata "$BASE_TRAINEDDATA" --train_listfile train_listfile.txt \
  --max_iterations 800 --target_error_rate 0.5

BEST=$(ls output/lsd_*.checkpoint | sort -t_ -k2 -n | head -1)
lstmtraining --stop_training --continue_from "$BEST" \
  --traineddata "$BASE_TRAINEDDATA" --model_output output/lsd_final

# 6. Measure the accuracy gain on the held-out real pages: before (prior
#    model, or stock Urdu if this is the first run) vs. after (this run).
if [ -s real_eval_listfile.txt ]; then
  echo "--- Held-out real-page eval ---"
  if [ -f lsd_before.lstm ]; then
    echo "Before (previous lsd.traineddata):"
    lstmeval --model lsd_before.lstm --traineddata lsd_before.traineddata \
      --eval_listfile real_eval_listfile.txt
  else
    echo "Before (stock urd_best, no prior fine-tune):"
    lstmeval --model urd_best.lstm --traineddata urd_best.traineddata \
      --eval_listfile real_eval_listfile.txt
  fi
  echo "After (this run's output/lsd_final):"
  lstmeval --model output/lsd_final.checkpoint --traineddata "$BASE_TRAINEDDATA" \
    --eval_listfile real_eval_listfile.txt
fi

mkdir -p "$REPO_ROOT/backend/tessdata"
cp output/lsd_final.traineddata "$REPO_ROOT/backend/tessdata/lsd.traineddata"
echo "Wrote $REPO_ROOT/backend/tessdata/lsd.traineddata (best checkpoint: $BEST)"
