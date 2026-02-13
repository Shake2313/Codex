#!/usr/bin/env python3
import argparse
import shutil
import subprocess
from pathlib import Path


def extract_text(pdf_path: Path) -> str:
    if shutil.which("pdftotext"):
        proc = subprocess.run(["pdftotext", str(pdf_path), "-"], text=True, capture_output=True)
        if proc.returncode == 0:
            return proc.stdout.strip()
    return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("original_pdf")
    ap.add_argument("translation_pdf")
    ap.add_argument("report", nargs="?", default="out/verify_report.txt")
    args = ap.parse_args()

    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    lines = []
    ok = True
    for path_str in [args.original_pdf, args.translation_pdf]:
        path = Path(path_str)
        if not path.exists() or path.stat().st_size == 0:
            ok = False
            lines.append(f"FAIL: missing or empty file: {path}")

    if ok:
        orig_text = extract_text(Path(args.original_pdf))
        tr_text = extract_text(Path(args.translation_pdf))
        if not orig_text:
            ok = False
            lines.append("FAIL: original PDF text extraction is empty")
        if not tr_text:
            ok = False
            lines.append("FAIL: translation PDF text extraction is empty")
        if "한국어" not in tr_text and "번역" not in tr_text:
            ok = False
            lines.append("FAIL: translation PDF does not appear to contain Korean sentence")

    lines.insert(0, f"verify_pdf: {'SUCCESS' if ok else 'FAILED'}")
    with report_path.open("a", encoding="utf-8") as f:
        f.write("\n" + "\n".join(lines) + "\n")

    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
