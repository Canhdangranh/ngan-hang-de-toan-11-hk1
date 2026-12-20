#!/usr/bin/env python3
"""
Quy trình OCR từng trang PDF Toán 11 HK1 -> LaTeX chuẩn ex_test + ID6 KNTT (Resumable).

Các bước:
  1. prepare <pdf_path> [--name <slug>] [--dpi 140]
  2. prepare-all [--dpi 140]
  3. compile-qa <tex_file> [--title "..."]
  4. promote <tex_file>
  5. promote-all
"""

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW_PDF_DIR = ROOT / "raw_exams" / "pdf"
WORK_DIR = ROOT / "work_ocr"
STAGING_DIR = ROOT / "staging"
RAW_TEX_DIR = ROOT / "raw_exams" / "tex"


def run_cmd(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace")


def get_pdf_page_count(pdf_path: pathlib.Path) -> int:
    r = run_cmd(["pdfinfo", str(pdf_path)])
    if r.returncode == 0:
        m = re.search(r"Pages:\s+(\d+)", r.stdout)
        if m:
            return int(m.group(1))
    return 0


def prepare_one(pdf_path: pathlib.Path, slug: str = "", dpi: int = 140):
    pdf_path = pdf_path.resolve()
    if not pdf_path.exists():
        print(f"Lỗi: Không tìm thấy file PDF: {pdf_path}")
        return False

    slug = slug or re.sub(r"[^a-zA-Z0-9_-]+", "_", pdf_path.stem).strip("_")
    doc_dir = WORK_DIR / slug
    pages_dir = doc_dir / "pages"
    text_dir = doc_dir / "text"
    for d in (pages_dir, text_dir):
        d.mkdir(parents=True, exist_ok=True)

    total_pages = get_pdf_page_count(pdf_path)
    existing_pngs = sorted(pages_dir.glob("page-*.png"))
    if len(existing_pngs) < total_pages or total_pages == 0:
        r = run_cmd(["pdftoppm", "-png", "-r", str(dpi), str(pdf_path), str(pages_dir / "page")])
        if r.returncode != 0:
            print(f"Lỗi pdftoppm cho {slug}: {r.stderr}")
            return False
        existing_pngs = sorted(pages_dir.glob("page-*.png"))
        total_pages = len(existing_pngs)

    manifest_pages = []
    for idx, png in enumerate(existing_pngs, start=1):
        txt_file = text_dir / f"page-{idx:03d}.txt"
        if not txt_file.exists():
            run_cmd(["pdftotext", "-f", str(idx), "-l", str(idx), "-layout", str(pdf_path), str(txt_file)])
        txt_content = txt_file.read_text(encoding="utf-8", errors="replace") if txt_file.exists() else ""
        manifest_pages.append({
            "page": idx,
            "image": str(png.relative_to(ROOT)),
            "text": str(txt_file.relative_to(ROOT)),
            "text_chars": len(txt_content.strip()),
        })

    manifest = {
        "slug": slug,
        "source_pdf": str(pdf_path.relative_to(ROOT)) if pdf_path.is_relative_to(ROOT) else str(pdf_path),
        "total_pages": total_pages,
        "dpi": dpi,
        "pages": manifest_pages,
    }
    (doc_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def cmd_prepare(args):
    ok = prepare_one(pathlib.Path(args.pdf), args.name, args.dpi)
    if not ok:
        sys.exit(1)
    print(f"OK: {args.pdf}")


def cmd_prepare_all(args):
    pdfs = sorted(RAW_PDF_DIR.glob("*.pdf"))
    print(f"Chuẩn bị tách trang cho {len(pdfs)} đề PDF (DPI={args.dpi})...")
    for i, p in enumerate(pdfs, 1):
        ok = prepare_one(p, "", args.dpi)
        status = "OK" if ok else "FAIL"
        print(f"  [{i:2d}/{len(pdfs)}] {status} - {p.name}")
    print("Hoàn tất prepare-all!")


def cmd_compile_qa(args):
    tex_path = pathlib.Path(args.tex_file).resolve()
    if not tex_path.exists():
        print(f"Không tìm thấy file: {tex_path}")
        sys.exit(1)
    stem = tex_path.stem
    build_dir = STAGING_DIR / f"_build_{stem}"
    shutil.rmtree(build_dir, ignore_errors=True)
    build_dir.mkdir(parents=True, exist_ok=True)
    rel_tex = tex_path.relative_to(ROOT)
    title = args.title or stem.replace("_", " ")
    wrapper = rf"""\documentclass[12pt,a4paper]{{article}}
\usepackage[utf8]{{inputenc}}
\usepackage[T5]{{fontenc}}
\usepackage[vietnamese]{{babel}}
\usepackage{{mathptmx}}
\usepackage[top=1.6cm,bottom=1.8cm,left=1.7cm,right=1.7cm]{{geometry}}
\usepackage{{fancyhdr,lastpage}}
\usepackage[loigiai]{{templates/my_extest}}
\usetikzlibrary{{calc,angles,quotes,intersections,patterns,arrows.meta}}

\pagestyle{{fancy}}
\fancyhf{{}}
\renewcommand{{\headrulewidth}}{{0pt}}
\renewcommand{{\footrulewidth}}{{0.4pt}}
\lfoot{{\footnotesize\textit{{LỚP TOÁN KHÔNG CHÁN -- GV: Nguyễn Đức Cảnh}}}}
\cfoot{{\footnotesize Trang \thepage/\pageref{{LastPage}}}}
\rfoot{{\footnotesize\textbf{{Toán 11 HK1}}}}

\begin{{document}}
\noindent
\begin{{minipage}}[t]{{0.40\linewidth}}\centering
	\textbf{{LỚP TOÁN KHÔNG CHÁN}}\\
	\textbf{{GV: NGUYỄN ĐỨC CẢNH}}\\
	\rule{{2.8cm}}{{0.5pt}}
\end{{minipage}}\hfill
\begin{{minipage}}[t]{{0.58\linewidth}}\centering
	\textbf{{ĐỀ KIỂM TRA CUỐI HỌC KÌ I -- TOÁN 11}}\\
	\textbf{{\small {title}}}\\
	\textit{{\small (Bản kiểm duyệt lời giải chi tiết)}}
\end{{minipage}}
\par\medskip
\input{{{rel_tex}}}
\printanswerkey
\end{{document}}
"""
    wrap_path = build_dir / f"{stem}_wrap.tex"
    wrap_path.write_text(wrapper, encoding="utf-8")
    for _ in range(2):
        r = run_cmd(["pdflatex", "-interaction=nonstopmode", f"-output-directory={build_dir}", str(wrap_path)], cwd=ROOT)
    if r.returncode != 0:
        print("LỖI BIÊN DỊCH PDFLATEX:")
        for line in r.stdout.splitlines():
            if line.startswith("!") or "Error" in line:
                print(" ", line)
        print(r.stdout[-1200:])
        sys.exit(1)
    out_pdf = STAGING_DIR / f"{stem}_LoiGiai.pdf"
    shutil.copy2(build_dir / f"{stem}_wrap.pdf", out_pdf)
    print(f"OK: {out_pdf}")


def cmd_promote(args):
    tex_path = pathlib.Path(args.tex_file).resolve()
    if not tex_path.exists():
        print(f"Không tìm thấy file: {tex_path}")
        sys.exit(1)
    RAW_TEX_DIR.mkdir(parents=True, exist_ok=True)
    dest = RAW_TEX_DIR / tex_path.name
    shutil.copy2(tex_path, dest)
    print(f"Đã nạp vào kho: {dest}")


def cmd_promote_all(args):
    RAW_TEX_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(STAGING_DIR.glob("*.tex"))
    for f in files:
        shutil.copy2(f, RAW_TEX_DIR / f.name)
    print(f"Đã nạp {len(files)} file .tex từ staging/ vào raw_exams/tex/.")


def main():
    parser = argparse.ArgumentParser(description="Pipeline OCR từng trang PDF Toán 11 HK1 -> LaTeX")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare", help="Tách 1 PDF thành PNG + text + manifest.json")
    p_prep.add_argument("pdf")
    p_prep.add_argument("--name", default="")
    p_prep.add_argument("--dpi", type=int, default=140)
    p_prep.set_defaults(func=cmd_prepare)

    p_all = sub.add_parser("prepare-all", help="Tách toàn bộ PDF trong raw_exams/pdf/")
    p_all.add_argument("--dpi", type=int, default=140)
    p_all.set_defaults(func=cmd_prepare_all)

    p_qa = sub.add_parser("compile-qa", help="Biên dịch file .tex trong staging/ sang PDF xem trước")
    p_qa.add_argument("tex_file")
    p_qa.add_argument("--title", default="")
    p_qa.set_defaults(func=cmd_compile_qa)

    p_pro = sub.add_parser("promote", help="Đẩy 1 file .tex đã duyệt vào raw_exams/tex/")
    p_pro.add_argument("tex_file")
    p_pro.set_defaults(func=cmd_promote)

    p_pro_all = sub.add_parser("promote-all", help="Đẩy toàn bộ file .tex từ staging/ vào raw_exams/tex/")
    p_pro_all.set_defaults(func=cmd_promote_all)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
