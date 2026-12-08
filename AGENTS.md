# Quy tắc dự án VeriText AI (c:\DoAn)

## 1. Môi trường & Lệnh chuẩn
- Hệ điều hành: Windows (PowerShell). Luôn chạy Python bằng môi trường ảo: `c:\DoAn\venv\Scripts\python.exe` (PyTorch `2.14.1+cu126`, CUDA GPU `NVIDIA GeForce RTX 3050 Laptop GPU` với Mixed Precision FP16).
- Khởi chạy server: chạy `backend/run_server.py` hoặc `start_server.bat` (Showcase tại `http://localhost:8000/`, Trạm làm việc Workspace tại `http://localhost:8000/workspace`, Swagger UI tại `http://localhost:8000/docs`).
- Build lại trang Showcase (khi sửa `frontend/showcase/`): `Set-Location c:\DoAn\frontend\showcase ; npm run build`.
- Chạy bộ kiểm thử tự động (38 tests — từ thư mục `backend/`):
  `..\venv\Scripts\python.exe -m unittest test_forensics.py test_batch.py test_api.py -v`

## 2. Kiến trúc & Số liệu hiện hành (Bản nâng cấp mới nhất)
- **Tuyến Tiếng Anh (`en`):** Ensemble 3 PLMs (BERT + RoBERTa + Longformer 1024) + Temperature Scaling + Stacking Meta-Classifier huấn luyện trên `english_v2_*.csv` (12.000 mẫu đa miền) — Test đa miền Acc `95.08%`, F1 `95.14%`, AUC `98.60%`; TOEFL Zero-shot `83.33%` (Recall `100%`, AUC `96.82%`).
- **Tuyến Tiếng Việt (`vi`):** PhoBERT base v2 + PyVi huấn luyện trên `vietnamese_v3_*.csv` (v3.1 — 15.000 mẫu Tiền ChatGPT <= 2022, 22 phân nhóm) — Test Acc `98.58%`, F1 `98.59%`, AUC `0.9989` (`99.89%`).
- **OCR & Pháp y:** EasyOCR + PyMuPDF (`backend/ocr_engine.py`), Anti-Bypass + XAI (`backend/text_forensics.py`), PDF QR HMAC-SHA256 (`backend/pdf_report.py`), Chấm lớp `.ZIP` -> Excel (`backend/batch_processor.py`).
- **Giao diện đa nền tảng:** Showcase Editorial Minimal tại `/` (`frontend/showcase/`, thiết kế theo `DESIGN_SPEC.md` & skill `motionsites-architect`), Web Workspace SPA tại `/workspace` (`frontend/web/`), Chrome Extension `v3.2` (`frontend/extension/`), và Mobile App Android/iOS (`frontend/mobile/` — React Native + Expo SDK 58 + TypeScript Strict, đồng bộ 100% với Web qua FastAPI, chạy 1-click bằng `start_mobile.bat`).
- **CSDL:** Microsoft SQL Server 2022 (`VeriTextAI`), tài khoản demo mặc định: `giangvien@veritext.ai` / `sinhvien@veritext.ai` (mật khẩu `123456`).

## 3. Quy tắc an toàn bắt buộc
- KHÔNG xóa hoặc ghi đè các file checkpoint `backend/output/*_best.pt` và thư mục `backend/output/backup_pre_option_b/` khi chưa có xác nhận rõ ràng.
- Khi sửa API hoặc UI liên quan đến RBAC / Anti-Bypass / PDF QR, luôn chạy lại bộ test tương ứng để xác nhận xanh 100%.
- Trả lời ngắn gọn bằng tiếng Việt; mọi số liệu báo cáo phải đọc trực tiếp từ file JSON/CSV trong `backend/output/`, không suy đoán.
- **Tự động Git Push từng việc một (`auto-git-push`):** Bất kỳ chỉnh sửa nào (kể cả nhỏ nhất) hoặc khi một yêu cầu có nhiều hạng mục, cứ hoàn thành và kiểm chứng xong **từng hạng mục một** là tự động `git commit` (tiêu đề tiếng Việt gọn) và `git push` ngay lên `origin/main` (không dồn cục), trừ khi người dùng dặn rõ chưa push.
