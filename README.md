# Ngân Hàng Đề Toán 11 Học Kì I (KNTT — GDPT 2018)

Hệ thống ngân hàng câu hỏi LaTeX (`ex_test`), pipeline OCR PDF và Web App luyện tập / thi thử trực tuyến cho môn **Toán 11 Học kì I** (SGK *Kết nối tri thức với cuộc sống*), được tổng hợp và kiểm duyệt từ **39 đề thi cuối HK1 năm học 2025–2026 & 2026–2027** của các Sở GD&ĐT và trường THPT trên cả nước.

## 🌐 Trang Web Trực Tuyến (GitHub Pages)
- **Trang học sinh thi thử (tự sinh đề ngẫu nhiên theo ma trận, chấm điểm tự động, xem lời giải):**
  `https://canhdangranh.github.io/ngan-hang-de-toan-11-hk1/thi.html`
- **Trang duyệt ngân hàng & xuất LaTeX/PDF (dành cho giáo viên):**
  `https://canhdangranh.github.io/ngan-hang-de-toan-11-hk1/`

*(Lưu ý: bật GitHub Pages trong Settings → Pages → Source: `Deploy from a branch`, Branch: `main`, Folder: `/docs`)*

## 📊 Quy mô ngân hàng hiện có
- **Tổng số câu hỏi duy nhất:** **815 câu** (100% gắn mã ID6 chuẩn KNTT, đầy đủ lời giải chi tiết `\loigiai{...}` và **159 hình vẽ TikZ/SVG**):
  - **Phần I (Trắc nghiệm 4 phương án — MC):** 485 câu
  - **Phần II (Trắc nghiệm Đúng/Sai — TF):** 97 câu
  - **Phần III (Trả lời ngắn — SA):** 136 câu
  - **Phần IV (Tự luận — TL):** 97 câu
- Xem chi tiết theo 5 chương – 17 bài học tại [BANK_STATS.md](BANK_STATS.md) và quy ước mã ID6 tại [ID6_KNTT_Toan11_HK1.md](ID6_KNTT_Toan11_HK1.md).

## 📁 Cấu trúc thư mục
```text
├── raw_exams/tex/          # 39 file .tex gốc của từng trường (đã kiểm duyệt 0 lỗi pdflatex)
├── bank/                   # 17 file chuyên đề theo 5 chương SGK KNTT (tự động đồng bộ)
├── templates/my_extest.sty # Gói LaTeX độc lập tương thích ex_test (chế độ dethi/dapan/loigiai)
├── main_dethi.tex          # Khung biên dịch đề kiểm tra
├── main_chuyende.tex       # Khung biên dịch phiếu chuyên đề
├── matrix_KNTT_HK1.json    # Ma trận đề kiểm tra cuối HK1 Toán 11 (22 câu — 10 điểm)
├── scripts/
│   ├── bank_manager.py     # Đồng bộ bank/, xuất chuyên đề, bốc đề ngẫu nhiên & biên dịch PDF
│   ├── pdf_ocr_pipeline.py # Tách trang PDF, kiểm duyệt biên dịch QA, nạp kho
│   └── web_server.py       # Chạy Web App cục bộ có biên dịch PDF LaTeX 1 bấm
├── web/                    # Mã nguồn Web App (index.html, thi.html, bank_data.js, figures/)
└── docs/                   # Bản triển khai GitHub Pages
```

## 🛠️ Lệnh thường dùng
```bash
# Đồng bộ lại ngân hàng từ raw_exams/tex -> bank/, web/bank_data.js, figures/ và docs/
python3 scripts/bank_manager.py sync

# Xem thống kê ngân hàng
python3 scripts/bank_manager.py stats

# Bốc 1 đề 22 câu ngẫu nhiên theo ma trận chuẩn & biên dịch luôn 2 bản PDF (Đề thi + Lời giải)
python3 scripts/bank_manager.py build-exam --out output/De_HK1_Toan11_Ma101.tex --seed 101 --pdf --code 101

# Chạy Web App cục bộ tại http://localhost:8080
python3 scripts/web_server.py
```
