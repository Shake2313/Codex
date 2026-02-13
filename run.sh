#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <input.pdf>"
  exit 1
fi

INPUT_PDF="$1"
mkdir -p out

python3 pipeline/full_pipeline.py "$INPUT_PDF" --out-dir out || true

if [[ -f out/original.pdf && -f out/translation.pdf ]]; then
  python3 pipeline/verify_pdf.py out/original.pdf out/translation.pdf out/verify_report.txt || true
fi

echo "Done. See out/verify_report.txt"
