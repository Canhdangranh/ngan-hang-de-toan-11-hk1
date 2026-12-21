#!/usr/bin/env python3
"""
Quản lý Ngân hàng đề Toán 11 HK1 (Kết nối tri thức với cuộc sống) - Chuẩn ex_test.

Cách dùng:
  python3 scripts/bank_manager.py sync
      Tách toàn bộ câu hỏi từ raw_exams/tex/*.tex vào bank/ theo mã ID6 (tự chống trùng),
      biên dịch hình TikZ sang SVG và cập nhật web/bank_data.js + docs/.
  python3 scripts/bank_manager.py stats
      Thống kê số câu theo Bài / Mức độ / Loại câu và xuất BANK_STATS.md.
  python3 scripts/bank_manager.py export --pattern 1D1 --type MC --out output/chuyende.tex
      Lọc câu hỏi theo mẫu ID6, mức độ (--level N,H), loại (--type MC,TF,SA,TL).
  python3 scripts/bank_manager.py build-exam --out output/de_tu_dong.tex [--seed 42] [--pdf]
      Bốc ngẫu nhiên 1 đề thi 22 câu đúng Ma trận chuẩn HK1 Toán 11 (matrix_KNTT_HK1.json).
"""

import argparse
import hashlib
import json
import random
import re
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_TEX_DIR = ROOT / "raw_exams" / "tex"
BANK_DIR = ROOT / "bank"
WEB_DIR = ROOT / "web"
DOCS_DIR = ROOT / "docs"
FIGURES_DIR = WEB_DIR / "figures"
MATRIX_FILE = ROOT / "matrix_KNTT_HK1.json"

LESSON_MAP = {
    ("1D1", "1"): ("C1_LuongGiac", "B01_GiaTriLuongGiac.tex", "Chương I", "Bài 1. Giá trị lượng giác của góc lượng giác"),
    ("1D1", "2"): ("C1_LuongGiac", "B02_CongThucLuongGiac.tex", "Chương I", "Bài 2. Công thức lượng giác"),
    ("1D1", "3"): ("C1_LuongGiac", "B03_HamSoLuongGiac.tex", "Chương I", "Bài 3. Hàm số lượng giác"),
    ("1D1", "4"): ("C1_LuongGiac", "B04_PhuongTrinhLuongGiac.tex", "Chương I", "Bài 4. Phương trình lượng giác cơ bản"),
    ("1D2", "1"): ("C2_DaySo_CSC_CSN", "B05_DaySo.tex", "Chương II", "Bài 5. Dãy số"),
    ("1D2", "2"): ("C2_DaySo_CSC_CSN", "B06_CapSoCong.tex", "Chương II", "Bài 6. Cấp số cộng"),
    ("1D2", "3"): ("C2_DaySo_CSC_CSN", "B07_CapSoNhan.tex", "Chương II", "Bài 7. Cấp số nhân"),
    ("1D3", "1"): ("C3_ThongKeGhepNhom", "B08_MauSoLieuGhepNhom.tex", "Chương III", "Bài 8. Mẫu số liệu ghép nhóm"),
    ("1D3", "2"): ("C3_ThongKeGhepNhom", "B09_SoDacTrungXuTheTrungTam.tex", "Chương III", "Bài 9. Các số đặc trưng đo xu thế trung tâm"),
    ("1H4", "1"): ("C4_QuanHeSongSong", "B10_DuongThang_MatPhang.tex", "Chương IV", "Bài 10. Đường thẳng và mặt phẳng trong không gian"),
    ("1H4", "2"): ("C4_QuanHeSongSong", "B11_HaiDuongThangSongSong.tex", "Chương IV", "Bài 11. Hai đường thẳng song song"),
    ("1H4", "3"): ("C4_QuanHeSongSong", "B12_DuongThang_SongSong_MatPhang.tex", "Chương IV", "Bài 12. Đường thẳng và mặt phẳng song song"),
    ("1H4", "4"): ("C4_QuanHeSongSong", "B13_HaiMatPhangSongSong.tex", "Chương IV", "Bài 13. Hai mặt phẳng song song"),
    ("1H4", "5"): ("C4_QuanHeSongSong", "B14_PhepChieuSongSong.tex", "Chương IV", "Bài 14. Phép chiếu song song"),
    ("1D5", "1"): ("C5_GioiHan_LienTuc", "B15_GioiHanDaySo.tex", "Chương V", "Bài 15. Giới hạn của dãy số"),
    ("1D5", "2"): ("C5_GioiHan_LienTuc", "B16_GioiHanHamSo.tex", "Chương V", "Bài 16. Giới hạn của hàm số"),
    ("1D5", "3"): ("C5_GioiHan_LienTuc", "B17_HamSoLienTuc.tex", "Chương V", "Bài 17. Hàm số liên tục"),
}

TYPE_ORDER = {"MC": 0, "TF": 1, "SA": 2, "TL": 3}
TYPE_LABELS = {
    "MC": "PHẦN I. Câu trắc nghiệm nhiều phương án lựa chọn.",
    "TF": "PHẦN II. Câu trắc nghiệm đúng sai.",
    "SA": "PHẦN III. Câu trắc nghiệm trả lời ngắn.",
    "TL": "PHẦN IV. Tự luận.",
}
LEVEL_ORDER = {"N": 0, "H": 1, "V": 2, "C": 3}

EX_PATTERN = re.compile(r"\\begin\{ex\}.*?\\end\{ex\}", re.DOTALL)
ID6_PATTERN = re.compile(r"%\[(\d[DHX]\d)([NHVC])(\d)-(\d)\]")
SOURCE_PATTERN = re.compile(r"\[Nguồn:\s*([^\]]+)\]")
TIKZ_PATTERN = re.compile(r"\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}", re.DOTALL)


def extract_brace_arg(text: str, pos: int):
    """Đọc 1 đối số trong ngoặc nhọn {...} bắt đầu từ vị trí pos (bỏ qua khoảng trắng)."""
    n = len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if pos >= n or text[pos] != "{":
        return None, pos
    depth = 0
    start = pos + 1
    i = pos
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i], i + 1
        i += 1
    return None, pos


def extract_cmd_args(text: str, cmd: str, num_args: int):
    idx = text.find(cmd)
    if idx == -1:
        return None, text
    pos = idx + len(cmd)
    while pos < len(text) and text[pos].isspace():
        pos += 1
    if pos < len(text) and text[pos] == "[":
        end_opt = text.find("]", pos)
        if end_opt != -1:
            pos = end_opt + 1
    args = []
    for _ in range(num_args):
        arg, pos = extract_brace_arg(text, pos)
        if arg is None:
            return None, text
        args.append(arg)
    cleaned = text[:idx] + text[pos:]
    return args, cleaned


def render_tikz_to_svg(tikz_code: str) -> str | None:
    """Biên dịch một khối tikzpicture/tkz-tab sang file SVG sắc nét (có cache theo hash)."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha1(tikz_code.strip().encode("utf-8")).hexdigest()[:12]
    svg_name = f"fig_{h}.svg"
    svg_path = FIGURES_DIR / svg_name
    if svg_path.exists() and svg_path.stat().st_size > 200:
        return f"figures/{svg_name}"

    tex_src = (
        r"\documentclass[12pt,border=6pt]{standalone}" "\n"
        r"\usepackage[utf8]{inputenc}" "\n"
        r"\usepackage[T5]{fontenc}" "\n"
        r"\usepackage[vietnamese]{babel}" "\n"
        r"\usepackage{mathptmx,amsmath,amssymb,tikz,tkz-tab}" "\n"
        r"\usetikzlibrary{calc,angles,quotes,intersections,patterns,arrows.meta}" "\n"
        r"\tikzset{every picture/.append style={line width=1.1pt}, every node/.append style={font=\normalsize\bfseries}}" "\n"
        r"\begin{document}" "\n"
        r"\boldmath" "\n"
        + tikz_code.strip() + "\n"
        r"\end{document}" "\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        tex_file = tmp_dir / "fig.tex"
        pdf_file = tmp_dir / "fig.pdf"
        tex_file.write_text(tex_src, encoding="utf-8")
        res = subprocess.run(
            ["pdflatex", "-interaction=nonstopmode", "fig.tex"],
            cwd=tmp_dir,
            capture_output=True,
            text=True,
            errors="replace",
        )
        if res.returncode != 0 or not pdf_file.exists():
            print(f"  [Cảnh báo TikZ] Không biên dịch được hình {svg_name}")
            return None
        res2 = subprocess.run(
            ["pdf2svg", str(pdf_file), str(svg_path)],
            capture_output=True,
            text=True,
        )
        if res2.returncode != 0 or not svg_path.exists():
            print(f"  [Cảnh báo SVG] pdf2svg lỗi cho {svg_name}")
            return None
    return f"figures/{svg_name}"


def parse_question_for_web(q: dict) -> dict:
    """Tách đề bài, hình vẽ TikZ -> SVG, phương án/đáp án, lời giải cho Web App."""
    body = q["block"]
    body = re.sub(r"^\\begin\{ex\}[^\n]*\n?", "", body)
    body = re.sub(r"\\end\{ex\}\s*$", "", body)

    sol_args, body = extract_cmd_args(body, r"\loigiai", 1)
    solution = sol_args[0].strip() if sol_args else ""

    figures = []
    im_args, body_no_im = extract_cmd_args(body, r"\immini", 2)
    if im_args is not None:
        for m in TIKZ_PATTERN.finditer(im_args[1]):
            svg_rel = render_tikz_to_svg(m.group(0))
            if svg_rel:
                figures.append(svg_rel)
        body = im_args[0] + "\n" + body_no_im

    # Tách đáp án \choice / \choiceTF / \shortans TRƯỚC khi tách TikZ khỏi stem
    # để hình vẽ nằm bên trong phương án A, B, C, D gắn trực tiếp vào từng phương án!
    def _replace_inline_tikz(m):
        code = m.group(0)
        if r"\tkzTabInit" in code:
            return code
        svg_rel = render_tikz_to_svg(code)
        if svg_rel:
            return f"[[SOL_FIG:{svg_rel}]]"
        return code

    options = []
    answer = ""
    if q["qtype"] == "MC":
        ch_args, body = extract_cmd_args(body, r"\choice", 4)
        if ch_args:
            labels = ["A", "B", "C", "D"]
            for lbl, raw in zip(labels, ch_args):
                is_true = r"\True" in raw
                clean = raw.replace(r"\True", "").strip()
                if TIKZ_PATTERN.search(clean):
                    clean = TIKZ_PATTERN.sub(_replace_inline_tikz, clean)
                options.append({"label": lbl, "text": clean, "isTrue": is_true})
                if is_true:
                    answer = lbl
    elif q["qtype"] == "TF":
        tf_args, body = extract_cmd_args(body, r"\choiceTF", 4)
        if tf_args:
            labels = ["a", "b", "c", "d"]
            ans_str = ""
            for lbl, raw in zip(labels, tf_args):
                is_true = r"\True" in raw
                clean = raw.replace(r"\True", "").strip()
                if TIKZ_PATTERN.search(clean):
                    clean = TIKZ_PATTERN.sub(_replace_inline_tikz, clean)
                options.append({"label": lbl, "text": clean, "isTrue": is_true})
                ans_str += "Đ" if is_true else "S"
            answer = ans_str
    elif q["qtype"] == "SA":
        sa_args, body = extract_cmd_args(body, r"\shortans", 1)
        if sa_args:
            answer = sa_args[0].strip()

    for m in TIKZ_PATTERN.finditer(body):
        svg_rel = render_tikz_to_svg(m.group(0))
        if svg_rel and svg_rel not in figures:
            figures.append(svg_rel)
    body = TIKZ_PATTERN.sub("", body)

    # Cũng render TikZ trong lời giải nếu là hình vẽ (không phải tkz-tab vì web tự render tkz-tab)
    sol_figures = []
    if solution:
        def _replace_sol_tikz(m):
            code = m.group(0)
            if r"\tkzTabInit" in code:
                return code
            svg_rel = render_tikz_to_svg(code)
            if svg_rel:
                sol_figures.append(svg_rel)
                return f"\n[[SOL_FIG:{svg_rel}]]\n"
            return code
        solution = TIKZ_PATTERN.sub(_replace_sol_tikz, solution)

    body = re.sub(r"\\begin\{center\}|\\end\{center\}", "", body)

    key = (q["chapter"], q["lesson"])
    chap_name = LESSON_MAP[key][2] if key in LESSON_MAP else "Khác"
    lesson_name = LESSON_MAP[key][3] if key in LESSON_MAP else "Chưa phân loại"

    return {
        "uid": q["uid"],
        "id6": q["id6"],
        "chapter": q["chapter"],
        "chapterName": chap_name,
        "lesson": q["lesson"],
        "lessonName": lesson_name,
        "level": q["level"],
        "form": q["form"],
        "qtype": q["qtype"],
        "source": q["source"],
        "sourceFile": q["source_file"],
        "figures": figures,
        "solFigures": sol_figures,
        "stem": body.strip(),
        "options": options,
        "answer": answer,
        "solution": solution,
        "rawLatex": q["block"],
    }


def detect_qtype(block: str) -> str:
    if r"\choiceTF" in block:
        return "TF"
    if r"\shortans" in block:
        return "SA"
    if r"\choice" in block:
        return "MC"
    return "TL"


def normalize_for_hash(block: str) -> str:
    lines = [ln for ln in block.splitlines() if not ln.lstrip().startswith("%")]
    text = re.sub(r"\s+", " ", " ".join(lines)).strip()
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def parse_all_raw_questions():
    questions = []
    seen_hashes = set()
    for tex_file in sorted(RAW_TEX_DIR.glob("*.tex")):
        content = tex_file.read_text(encoding="utf-8")
        for match in EX_PATTERN.finditer(content):
            block = match.group(0).strip()
            h = normalize_for_hash(block)
            if h in seen_hashes:
                continue
            seen_hashes.add(h)
            id_match = ID6_PATTERN.search(block)
            if id_match:
                chapter, level, lesson, form = id_match.groups()
                id6 = f"{chapter}{level}{lesson}-{form}"
            else:
                chapter, level, lesson, form, id6 = "UNKNOWN", "N", "0", "0", "UNKNOWN"
            src_match = SOURCE_PATTERN.search(block)
            source = src_match.group(1).strip() if src_match else tex_file.stem
            questions.append({
                "uid": h[:10],
                "id6": id6,
                "chapter": chapter,
                "level": level,
                "lesson": lesson,
                "form": form,
                "qtype": detect_qtype(block),
                "source": source,
                "source_file": tex_file.name,
                "block": block,
            })
    return questions


def build_standalone_preamble() -> str:
    """Chuyển templates/my_extest.sty thành preamble độc lập để nhúng vào file .tex All-in-One."""
    sty = (ROOT / "templates" / "my_extest.sty").read_text(encoding="utf-8")
    out_lines = []
    for ln in sty.splitlines():
        s = ln.strip()
        if s.startswith(("\\NeedsTeXFormat", "\\ProvidesPackage", "\\DeclareOption", "\\ProcessOptions")):
            continue
        ln = ln.replace(r"\RequirePackage", r"\usepackage")
        out_lines.append(ln)
    return "\n".join(out_lines)


def export_web_data(questions):
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    web_items = [parse_question_for_web(q) for q in questions]
    matrix = json.loads(MATRIX_FILE.read_text(encoding="utf-8")) if MATRIX_FILE.exists() else {}
    payload = {
        "total": len(web_items),
        "matrix": matrix,
        "standaloneStyle": build_standalone_preamble(),
        "lessons": [
            {"chapter": k[0], "lesson": k[1], "chapterName": v[2], "lessonName": v[3]}
            for k, v in LESSON_MAP.items()
        ],
        "questions": web_items,
    }
    js_path = WEB_DIR / "bank_data.js"
    js_path.write_text(
        "// Tự động sinh bởi scripts/bank_manager.py sync\nwindow.BANK_DATA = "
        + json.dumps(payload, ensure_ascii=False, indent=2)
        + ";\n",
        encoding="utf-8",
    )


def sync_web_to_docs():
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / ".nojekyll").touch()
    for item in WEB_DIR.iterdir():
        target = DOCS_DIR / item.name
        if item.is_dir():
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)


def cmd_sync():
    questions = parse_all_raw_questions()
    grouped = defaultdict(list)
    unclassified = []

    for q in questions:
        key = (q["chapter"], q["lesson"])
        if key in LESSON_MAP:
            grouped[key].append(q)
        else:
            unclassified.append(q)

    for key, (chap_dir, filename, _, title) in LESSON_MAP.items():
        items = grouped.get(key, [])
        items.sort(key=lambda x: (TYPE_ORDER[x["qtype"]], int(x["form"]), LEVEL_ORDER.get(x["level"], 9)))
        out_dir = BANK_DIR / chap_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / filename

        lines = [
            "%=============================================================================",
            f"% NGÂN HÀNG CÂU HỎI TOÁN 11 HK1 (KNTT) - {title}",
            f"% Tổng số câu: {len(items)} (tự động cập nhật bởi scripts/bank_manager.py)",
            "%=============================================================================",
            "",
        ]
        for qtype in ("MC", "TF", "SA", "TL"):
            sub = [x for x in items if x["qtype"] == qtype]
            if not sub:
                continue
            lines.append(f"%---------- {TYPE_LABELS[qtype]} ({len(sub)} câu) ----------")
            for q in sub:
                lines.append(q["block"])
                lines.append("")

        out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    export_web_data(questions)
    # Tự động cập nhật tham số phá cache ?v=... cho bank_data.js trên HTML
    import time as _time
    ver = str(int(_time.time()))
    for html_name in ("index.html", "thi.html"):
        hp = WEB_DIR / html_name
        if hp.exists():
            htxt = hp.read_text(encoding="utf-8")
            htxt = re.sub(r'bank_data\.js(\?v=[^"\']*)?', f'bank_data.js?v={ver}', htxt)
            hp.write_text(htxt, encoding="utf-8")
    sync_web_to_docs()
    print(f"Đã đồng bộ {len(questions)} câu hỏi duy nhất vào bank/, web/bank_data.js và docs/ ({len(unclassified)} câu chưa gắn ID6).")
    cmd_stats(questions)


def cmd_stats(questions=None):
    if questions is None:
        questions = parse_all_raw_questions()

    counts = defaultdict(lambda: defaultdict(int))
    totals = defaultdict(int)
    for q in questions:
        key = (q["chapter"], q["lesson"])
        counts[key]["total"] += 1
        counts[key][q["qtype"]] += 1
        counts[key][q["level"]] += 1
        totals["total"] += 1
        totals[q["qtype"]] += 1
        totals[q["level"]] += 1

    md_lines = [
        "# Thống kê Ngân hàng đề Toán 11 HK1 (KNTT)",
        "",
        f"**Tổng số câu hỏi hiện có:** {len(questions)} "
        f"(MC: {totals['MC']} | TF: {totals['TF']} | SA: {totals['SA']} | TL: {totals['TL']})",
        "",
        "| Bài học (SGK KNTT) | Tổng | MC | TF | SA | TL | N | H | V | C |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for key, (_, _, _, title) in LESSON_MAP.items():
        c = counts[key]
        md_lines.append(
            f"| {title} | {c['total']} | {c['MC']} | {c['TF']} | {c['SA']} | {c['TL']} | "
            f"{c['N']} | {c['H']} | {c['V']} | {c['C']} |"
        )
    md_lines.append(
        f"| **TỔNG CỘNG** | **{totals['total']}** | **{totals['MC']}** | **{totals['TF']}** | "
        f"**{totals['SA']}** | **{totals['TL']}** | **{totals['N']}** | **{totals['H']}** | **{totals['V']}** | **{totals['C']}** |"
    )

    stats_path = ROOT / "BANK_STATS.md"
    stats_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print("\n".join(md_lines))


def cmd_export(pattern: str, qtypes: str, levels: str, out_file: str):
    questions = parse_all_raw_questions()
    type_set = set(qtypes.upper().split(",")) if qtypes else {"MC", "TF", "SA", "TL"}
    level_set = set(levels.upper().split(",")) if levels else {"N", "H", "V", "C"}
    regex = re.compile(pattern)

    selected = [
        q for q in questions
        if regex.search(q["id6"]) and q["qtype"] in type_set and q["level"] in level_set
    ]
    selected.sort(key=lambda x: (TYPE_ORDER[x["qtype"]], x["chapter"], x["lesson"], x["form"], LEVEL_ORDER.get(x["level"], 9)))

    out_path = Path(out_file)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        f"% Xuất tự động từ ngân hàng đề Toán 11 HK1 KNTT (pattern='{pattern}', type='{qtypes}', level='{levels}')",
        f"% Tổng số câu: {len(selected)}",
        "",
    ]
    for q in selected:
        lines.append(q["block"])
        lines.append("")

    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"Đã xuất {len(selected)} câu hỏi ra: {out_path}")


def compile_exam_pdf(exam_tex_path: Path, mode: str, ma_de: str) -> Path:
    """Biên dịch file đề .tex sang PDF bằng main_dethi.tex ở chế độ dethi/dapan/loigiai."""
    tpl = (ROOT / "main_dethi.tex").read_text(encoding="utf-8")
    rel_exam = exam_tex_path.relative_to(ROOT).as_posix()
    src = re.sub(
        r"\\usepackage\[[^\]]*\]\{templates/my_extest\}",
        rf"\\usepackage[{mode}]{{templates/my_extest}}",
        tpl,
    )
    src = re.sub(
        r"\\newcommand\{\\MaDe\}\{[^}]*\}",
        rf"\\newcommand{{\\MaDe}}{{{ma_de}}}",
        src,
    )
    src = re.sub(
        r"\\newcommand\{\\DeThiFile\}\{[^}]*\}",
        rf"\\newcommand{{\\DeThiFile}}{{{rel_exam}}}",
        src,
    )
    suffix = {"dethi": "DeThi", "dapan": "DapAn", "loigiai": "LoiGiai"}.get(mode, mode)
    job = f"{exam_tex_path.stem}_{suffix}"
    wrapper = ROOT / f"{job}.tex"
    wrapper.write_text(src, encoding="utf-8")
    try:
        for _ in range(2):
            res = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", wrapper.name],
                cwd=ROOT,
                capture_output=True,
                text=True,
                errors="replace",
            )
            if res.returncode != 0:
                raise RuntimeError(f"Biên dịch PDF lỗi ({mode}):\n" + res.stdout[-1200:])
        out_pdf = exam_tex_path.parent / f"{job}.pdf"
        (ROOT / f"{job}.pdf").replace(out_pdf)
        return out_pdf
    finally:
        for ext in (".tex", ".aux", ".log", ".out"):
            p = ROOT / f"{job}{ext}"
            if p.exists():
                p.unlink()


def cmd_build_exam(out_file: str, seed: int | None, make_pdf: bool = False, ma_de: str = "101"):
    if not MATRIX_FILE.exists():
        raise FileNotFoundError(f"Không tìm thấy file ma trận: {MATRIX_FILE}")
    matrix = json.loads(MATRIX_FILE.read_text(encoding="utf-8"))
    questions = parse_all_raw_questions()
    rng = random.Random(seed)

    by_part = {"MC": [], "TF": [], "SA": [], "TL": []}
    used = set()
    warnings = []

    for slot in matrix["slots"]:
        chap = slot["chapter"]
        qtype = slot["type"]
        need = slot["count"]
        lesson_str = str(slot.get("lesson") or "").strip()
        allowed_lessons = {x.strip() for x in lesson_str.split(",") if x.strip()} if lesson_str else None
        require_fig = bool(slot.get("require_fig"))
        pool = [
            q for q in questions
            if q["chapter"] == chap
            and q["qtype"] == qtype
            and q["uid"] not in used
            and (not allowed_lessons or str(q["lesson"]) in allowed_lessons)
            and (not require_fig or bool(q.get("figures")))
        ]
        if len(pool) < need:
            warnings.append(f"Thiếu câu cho {slot['label']}: cần {need}, hiện có {len(pool)}")
            picked = pool
        else:
            picked = rng.sample(pool, need)
        for q in picked:
            used.add(q["uid"])
            by_part[qtype].append(q)

    out_path = Path(out_file)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        f"% ĐỀ THI TỰ ĐỘNG BỐC THEO MA TRẬN: {matrix['name']}",
        f"% Seed: {seed}",
        "",
    ]
    part_intros = {
        "MC": f"Học sinh trả lời từ câu 1 đến câu {len(by_part['MC'])}. Mỗi câu hỏi học sinh chỉ chọn một phương án.",
        "TF": f"Học sinh trả lời từ câu 1 đến câu {len(by_part['TF'])}. Trong mỗi ý a), b), c), d) ở mỗi câu, học sinh chọn đúng hoặc sai.",
        "SA": f"Học sinh trả lời từ câu 1 đến câu {len(by_part['SA'])}.",
        "TL": f"Học sinh trình bày lời giải chi tiết từ câu 1 đến câu {len(by_part['TL'])}.",
    }
    for idx, qtype in enumerate(("MC", "TF", "SA", "TL"), start=1):
        if not by_part[qtype]:
            continue
        lines.append(r"\begin{center}")
        lines.append(f"\t\\textbf{{{TYPE_LABELS[qtype]}}}")
        lines.append(f"\t\\textit{{{part_intros[qtype]}}}")
        lines.append(r"\end{center}")
        lines.append(f"\\Opensolutionfile{{ans}}[ans/auto-P{idx}]")
        lines.append("")
        for q in by_part[qtype]:
            lines.append(q["block"])
            lines.append("")
        lines.append(r"\Closesolutionfile{ans}")
        lines.append("")

    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    total = sum(len(v) for v in by_part.values())
    print(f"Đã tạo đề thi theo ma trận ({total} câu) tại: {out_path}")
    for w in warnings:
        print(f"  [Cảnh báo] {w}")
    if make_pdf:
        pdf_de = compile_exam_pdf(out_path, "dethi", ma_de)
        pdf_lg = compile_exam_pdf(out_path, "loigiai", ma_de)
        print(f"  -> PDF Đề thi (học sinh): {pdf_de}")
        print(f"  -> PDF Đáp án & Lời giải: {pdf_lg}")


def main():
    parser = argparse.ArgumentParser(description="Quản lý ngân hàng đề Toán 11 HK1 KNTT")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync", help="Tách câu hỏi từ raw_exams/tex vào bank/, web/bank_data.js và docs/")
    sub.add_parser("stats", help="Thống kê ngân hàng câu hỏi")
    p_exp = sub.add_parser("export", help="Lọc và xuất chuyên đề/đề thi")
    p_exp.add_argument("--pattern", default=".", help="Regex lọc ID6 (vd: 1D1, 1H4, 1D5)")
    p_exp.add_argument("--type", default="", help="Loại câu: MC,TF,SA,TL")
    p_exp.add_argument("--level", default="", help="Mức độ: N,H,V,C")
    p_exp.add_argument("--out", required=True, help="Đường dẫn file .tex xuất ra")
    p_bld = sub.add_parser("build-exam", help="Bốc đề tự động theo ma trận HK1 Toán 11")
    p_bld.add_argument("--out", required=True, help="Đường dẫn file .tex xuất ra")
    p_bld.add_argument("--seed", type=int, default=None, help="Seed ngẫu nhiên (tùy chọn)")
    p_bld.add_argument("--pdf", action="store_true", help="Biên dịch luôn 2 bản PDF (Đề thi & Lời giải)")
    p_bld.add_argument("--code", default="101", help="Mã đề in trên PDF (mặc định: 101)")

    args = parser.parse_args()
    if args.cmd == "sync":
        cmd_sync()
    elif args.cmd == "stats":
        cmd_stats()
    elif args.cmd == "export":
        cmd_export(args.pattern, args.type, args.level, args.out)
    elif args.cmd == "build-exam":
        cmd_build_exam(args.out, args.seed, args.pdf, args.code)


if __name__ == "__main__":
    main()
