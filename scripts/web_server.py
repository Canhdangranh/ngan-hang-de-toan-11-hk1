#!/usr/bin/env python3
"""
Web server cục bộ cho Ngân hàng đề Toán 11 HK1 (KNTT) — hỗ trợ biên dịch PDF LaTeX trực tiếp 1 bấm!

Cách chạy:
  python3 scripts/web_server.py
Sau đó mở trình duyệt vào: http://localhost:8080 (hoặc http://localhost:8080/thi.html)
"""

import json
import subprocess
import tempfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
PORT = 8080


class BankHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def do_GET(self):
        if self.path == "/api/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"localLatex": true}')
            return
        super().do_GET()

    def do_POST(self):
        if self.path != "/api/compile-pdf":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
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
            err = json.dumps({"error": str(e)}, ensure_ascii=False).encode("utf-8")
            self.send_response(500)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(err)))
            self.end_headers()
            self.wfile.write(err)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), BankHandler)
    print(f"Web App Ngân hàng đề Toán 11 HK1 đang chạy tại: http://localhost:{PORT}")
    print(f"Trang học sinh thi thử: http://localhost:{PORT}/thi.html")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng server.")


if __name__ == "__main__":
    main()
