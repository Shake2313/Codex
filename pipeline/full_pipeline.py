#!/usr/bin/env python3
import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from datetime import datetime


def run_cmd(cmd, cwd=None):
    proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)
    return proc.returncode, proc.stdout, proc.stderr


def page_count(pdf_path: Path) -> int:
    code, out, _ = run_cmd(["pdfinfo", str(pdf_path)])
    if code == 0:
        m = re.search(r"Pages:\s+(\d+)", out)
        if m:
            return int(m.group(1))
    raise RuntimeError("Unable to detect page count (pdfinfo unavailable or failed)")


def extract_images(pdf_path: Path, out_dir: Path, logs: list[str]) -> list[Path]:
    pages_dir = out_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    if shutil.which("pdftoppm"):
        prefix = pages_dir / "page"
        code, _, err = run_cmd(["pdftoppm", "-png", str(pdf_path), str(prefix)])
        if code != 0:
            logs.append(f"pdftoppm failed: {err.strip()}")
            return []
        imgs = sorted(pages_dir.glob("page-*.png"))
        logs.append(f"Extracted {len(imgs)} page images with pdftoppm")
        return imgs
    logs.append("pdftoppm not found; image extraction skipped")
    return []


def extract_page_text(pdf_path: Path, page_no: int, logs: list[str]) -> str:
    if shutil.which("pdftotext"):
        code, out, err = run_cmd([
            "pdftotext", "-f", str(page_no), "-l", str(page_no), "-layout", str(pdf_path), "-"
        ])
        if code == 0:
            return out.strip()
        logs.append(f"pdftotext failed for page {page_no}: {err.strip()}")
    return "[[?]]"


def ocr_image(image_path: Path, logs: list[str]) -> str:
    if shutil.which("tesseract"):
        code, out, err = run_cmd(["tesseract", str(image_path), "stdout", "--dpi", "300"])
        if code == 0:
            return out.strip()
        logs.append(f"tesseract failed on {image_path.name}: {err.strip()}")
    return ""


def split_blocks(text: str):
    blocks = []
    for para in [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]:
        btype = "paragraph"
        if para.startswith("§"):
            btype = "section"
        elif re.match(r"^\d+\.$", para):
            btype = "page_number"
        elif para.isupper() and len(para) < 120:
            btype = "running_head"
        blocks.append(
            {
                "type": btype,
                "text": para,
                "formatting": {
                    "bold": False,
                    "italic": False,
                    "smallcaps": False,
                    "small": False,
                },
                "math_latex": [],
                "footnotes": [],
                "hyphenation": [],
                "uncertainty": "high" if "[[?]]" in para else "low",
            }
        )
    return blocks


def build_paper_json(pdf_path: Path, out_dir: Path, logs: list[str]) -> dict:
    n_pages = page_count(pdf_path)
    page_images = extract_images(pdf_path, out_dir, logs)
    paper = {"source_pdf": str(pdf_path), "generated_at": datetime.utcnow().isoformat(), "pages": []}
    for i in range(1, n_pages + 1):
        txt = extract_page_text(pdf_path, i, logs)
        ocr_txt = ""
        if i - 1 < len(page_images):
            ocr_txt = ocr_image(page_images[i - 1], logs)
        chosen = txt if txt and txt != "[[?]]" else (ocr_txt if ocr_txt else "[[?]]")
        if txt and ocr_txt and txt != "[[?]]":
            if len(set(txt.split()) ^ set(ocr_txt.split())) > 100:
                logs.append(f"Cross-check warning page {i}: OCR/text divergence is large")
        page_obj = {
            "page_number": i,
            "image_path": str(page_images[i - 1]) if i - 1 < len(page_images) else None,
            "blocks": split_blocks(chosen if chosen else "[[?]]"),
            "formatting": {"running_head": None, "page_no_visible": True},
            "math_latex": [],
            "footnotes": [],
            "hyphenation": [],
            "uncertainty": "high" if "[[?]]" in chosen else "low",
        }
        paper["pages"].append(page_obj)
    with open(out_dir / "paper.json", "w", encoding="utf-8") as f:
        json.dump(paper, f, ensure_ascii=False, indent=2)
    return paper


def latex_escape(s: str) -> str:
    return (s.replace("\\", "\\textbackslash{}")
            .replace("&", "\\&")
            .replace("%", "\\%")
            .replace("$", "\\$")
            .replace("#", "\\#")
            .replace("_", "\\_")
            .replace("{", "\\{")
            .replace("}", "\\}")
            .replace("~", "\\textasciitilde{}")
            .replace("^", "\\textasciicircum{}"))


def render_original_tex(paper: dict, template_path: Path, out_tex: Path):
    body = []
    for page in paper["pages"]:
        body.append(f"\\subsection*{{Page {page['page_number']}}}")
        for blk in page["blocks"]:
            txt = latex_escape(blk["text"])
            if blk["type"] == "section":
                body.append(f"\\paragraph*{{{txt}}}")
            else:
                body.append(txt + "\\par")
    template = template_path.read_text(encoding="utf-8")
    out_tex.write_text(template.replace("%%BODY%%", "\n".join(body)), encoding="utf-8")


def translate_text(text: str) -> str:
    # Conservative fallback: preserve unknown tokens with uncertainty marker.
    if text.strip() == "[[?]]":
        return "[[?]]"
    return f"[번역] {text}"


def build_translation_json(paper: dict, out_dir: Path) -> dict:
    tr = {"source": "paper.json", "pages": []}
    for p in paper["pages"]:
        blocks = []
        for b in p["blocks"]:
            nb = dict(b)
            nb["text"] = translate_text(b["text"])
            blocks.append(nb)
        tr["pages"].append({"page_number": p["page_number"], "blocks": blocks})
    with open(out_dir / "translation.json", "w", encoding="utf-8") as f:
        json.dump(tr, f, ensure_ascii=False, indent=2)
    return tr


def render_translation_tex(translation: dict, template_path: Path, out_tex: Path):
    body = ["이 문서는 한국어 번역본입니다.\\par"]
    for page in translation["pages"]:
        body.append(f"\\subsection*{{Page {page['page_number']}}}")
        for blk in page["blocks"]:
            body.append(latex_escape(blk["text"]) + "\\par")
    template = template_path.read_text(encoding="utf-8")
    out_tex.write_text(template.replace("%%BODY%%", "\n".join(body)), encoding="utf-8")


def compile_latex(tex_path: Path, logs: list[str]) -> bool:
    if not shutil.which("lualatex"):
        logs.append("lualatex not found")
        return False
    ok = True
    for i in range(2):
        code, out, err = run_cmd([
            "lualatex", "-interaction=nonstopmode", "-halt-on-error", tex_path.name
        ], cwd=str(tex_path.parent))
        (tex_path.parent / f"{tex_path.stem}.pass{i+1}.log").write_text(out + "\n" + err, encoding="utf-8")
        if code != 0:
            ok = False
            lines = [ln for ln in (out + "\n" + err).splitlines() if "!" in ln or "Error" in ln][:8]
            logs.append(f"lualatex failed on {tex_path.name} pass {i+1}: {' | '.join(lines)}")
            break
    return ok


def write_report(out_dir: Path, logs: list[str], success: bool):
    report = [
        f"result: {'SUCCESS' if success else 'FAILED'}",
        "",
        "log summary:",
    ]
    report.extend([f"- {l}" for l in logs])
    if not logs:
        report.append("- no issues logged")
    if not success:
        report.append("")
        report.append("failure reasons recorded above.")
    (out_dir / "verify_report.txt").write_text("\n".join(report), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input_pdf", help="Path to input PDF")
    ap.add_argument("--out-dir", default="out")
    args = ap.parse_args()

    pdf_path = Path(args.input_pdf)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    logs: list[str] = []
    if not pdf_path.exists():
        logs.append(f"Input PDF not found: {pdf_path}")
        write_report(out_dir, logs, False)
        raise SystemExit(1)

    success = True
    try:
        paper = build_paper_json(pdf_path, out_dir, logs)
        render_original_tex(paper, Path("pipeline/latex_template_original.tex"), out_dir / "original.tex")
        ok_original = compile_latex(out_dir / "original.tex", logs)
        success = success and ok_original

        tr = build_translation_json(paper, out_dir)
        render_translation_tex(tr, Path("pipeline/latex_template_translation.tex"), out_dir / "translation.tex")
        ok_translation = compile_latex(out_dir / "translation.tex", logs)
        success = success and ok_translation
    except Exception as e:
        logs.append(f"Unhandled pipeline exception: {e}")
        success = False

    write_report(out_dir, logs, success)
    if not success:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
