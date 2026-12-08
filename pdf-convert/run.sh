#!/bin/bash

# Universal File Converter - standalone launch script.
# Runs independently from the LSD OCR app (which uses port 8000).

echo "========================================================"
echo " Starting Universal File Converter Server..."
echo "========================================================"

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

if [ -f ".venv/bin/activate" ]; then
    source .venv/bin/activate
fi

echo "Serving web app at: http://localhost:8010"
python3 -m uvicorn backend.app:app --host 0.0.0.0 --port 8010 --reload
