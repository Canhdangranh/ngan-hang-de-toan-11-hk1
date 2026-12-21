#!/usr/bin/env python3
"""
Web server cục bộ cho Ngân hàng đề Toán 11 HK1 (KNTT) — Chế độ Giáo viên:
  - Biên dịch PDF LaTeX trực tiếp 1 bấm
  - Sửa trực tiếp từng câu hỏi theo mã LaTeX (tự động render lại hình TikZ -> SVG & sync)
  - Đẩy chỉnh sửa lên GitHub Pages 1 bấm

Chỉ lắng nghe trên 127.0.0.1 (chỉ máy của giáo viên truy cập được).
Cách chạy:
  python3 scripts/web_server.py
Sau đó mở trình duyệt vào: http://localhost:8080
"""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
RAW_TEX_DIR = ROOT / "raw_exams" / "tex"
PORT = 8080

EX_PATTERN = re.compile(r"\\begin\{ex\}.*?\\end\{ex\}", re.DOTALL)


def normalize_for_hash(block: str) -> str:
    lines = [ln for ln in block.splitlines() if not ln.lstrip().startswith("%")]
    text = re.sub(r"\s+", " ", " ".join(lines)).strip()
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


class BankHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def end_headers(self):
        # Tắt cache khi chạy local để sau khi sửa LaTeX/TikZ thấy kết quả mới ngay lập tức
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        super().end_headers()

    def _send_json(self, code: int, obj: dict):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.split("?")[0] == "/api/health":
            self._send_json(200, {"localLatex": True, "teacherMode": True})
            return
        super().do_GET()

    def do_POST(self):
        path = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)

        if path == "/api/compile-pdf":
            self._handle_compile_pdf(body)
        elif path == "/api/edit-question":
            self._handle_edit_question(body)
        elif path == "/api/publish":
            self._handle_publish()
        else:
            self.send_error(404)

    def _handle_compile_pdf(self, body: bytes):
        try:
            payload = json.loads(body.decode("utf-8"))
            tex_code = payload.get("tex", "")
            filename = payload.get("filename", "De_Toan11_HK1.pdf")
            if not tex_code.strip():
                raise ValueError("Mã LaTeX trống.")

            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                tex_path = tmp_dir / "exam.tex"
                pdf_path = tmp_dir / "exam.pdf"
                tex_path.write_text(tex_code, encoding="utf-8")
                for _ in range(2):
                    res = subprocess.run(
                        ["pdflatex", "-interaction=nonstopmode", "exam.tex"],
                        cwd=tmp_dir,
                        capture_output=True,
                        text=True,
                        errors="replace",
                    )
                    if res.returncode != 0:
                        raise RuntimeError(res.stdout[-1500:] or res.stderr[-1500:])
                pdf_bytes = pdf_path.read_bytes()

            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(pdf_bytes)))
            self.end_headers()
            self.wfile.write(pdf_bytes)
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def _handle_edit_question(self, body: bytes):
        try:
            payload = json.loads(body.decode("utf-8"))
            uid = str(payload.get("uid", "")).strip()
            old_latex = str(payload.get("oldLatex", "")).strip()
            new_latex = str(payload.get("newLatex", "")).strip()

            if not new_latex.startswith(r"\begin{ex}") or not new_latex.endswith(r"\end{ex}"):
                self._send_json(400, {"error": "Mã LaTeX phải bắt đầu bằng \\begin{ex} và kết thúc bằng \\end{ex}."})
                return

            updated_file = None
            for tex_file in sorted(RAW_TEX_DIR.glob("*.tex")):
                content = tex_file.read_text(encoding="utf-8")
                if old_latex and old_latex in content:
                    new_content = content.replace(old_latex, new_latex, 1)
                    tex_file.write_text(new_content, encoding="utf-8")
                    updated_file = tex_file.name
                    break
                # Fallback: tìm theo uid (hash chuẩn hóa)
                for m in EX_PATTERN.finditer(content):
                    block = m.group(0).strip()
                    if normalize_for_hash(block) == uid:
                        new_content = content[:m.start()] + new_latex + content[m.end():]
                        tex_file.write_text(new_content, encoding="utf-8")
                        updated_file = tex_file.name
                        break
                if updated_file:
                    break

            if not updated_file:
                self._send_json(404, {"error": f"Không tìm thấy câu hỏi (uid={uid}) trong raw_exams/tex/."})
                return

            # Chạy bank_manager.py sync để tự động biên dịch TikZ -> SVG và cập nhật bank_data.js + docs/
            sync_res = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "bank_manager.py"), "sync"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                errors="replace",
            )
            if sync_res.returncode != 0:
                self._send_json(500, {"error": "Đã lưu file .tex nhưng lỗi khi đồng bộ:\n" + (sync_res.stderr or sync_res.stdout)})
                return

            new_uid = normalize_for_hash(new_latex)
            self._send_json(200, {"ok": True, "file": updated_file, "newUid": new_uid})
        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def _handle_publish(self):
        try:
            subprocess.run(["git", "add", "raw_exams/tex/", "bank/", "web/", "docs/"], cwd=ROOT, check=True)
            diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT)
            if diff.returncode == 0:
                self._send_json(200, {"ok": True, "message": "Không có thay đổi mới nào cần đẩy lên GitHub."})
                return
            subprocess.run(
                ["git", "commit", "-m", "chore: teacher edited questions via local LaTeX editor"],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )
            push = subprocess.run(
                ["git", "push", "origin", "main"],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            if push.returncode != 0:
                self._send_json(500, {"error": "Lỗi git push:\n" + (push.stderr or push.stdout)})
                return
            self._send_json(200, {"ok": True, "message": "Đã đẩy toàn bộ chỉnh sửa lên GitHub Pages thành công! Đợi ~30-60s để web online cập nhật."})
        except Exception as e:
            self._send_json(500, {"error": str(e)})


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), BankHandler)
    print(f"🔓 Chế độ Giáo viên (Sửa LaTeX trực tiếp) đang chạy tại: http://localhost:{PORT}")
    print(f"📝 Trang học sinh thi thử (local): http://localhost:{PORT}/thi.html")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng server.")


if __name__ == "__main__":
    main()
