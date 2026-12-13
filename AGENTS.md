# Quy tắc dự án VeriText AI (c:\DoAn)

## 1. Môi trường & Lệnh chuẩn
- Hệ điều hành: Windows (PowerShell). Luôn chạy Python bằng môi trường ảo: `c:\DoAn\venv\Scripts\python.exe` (PyTorch `2.14.1+cu126`, CUDA GPU `NVIDIA GeForce RTX 3050 Laptop GPU` với Mixed Precision FP16).
- Khởi chạy server: chạy `backend/run_server.py` hoặc `start_server.bat` (Showcase tại `http://localhost:8000/`, Trạm làm việc Workspace tại `http://localhost:8000/workspace`, Swagger UI tại `http://localhost:8000/docs`).
- Build lại trang Showcase (khi sửa `frontend/showcase/`): `Set-Location c:\DoAn\frontend\showcase ; npm run build`.
- Chạy bộ kiểm thử tự động (38 tests — từ thư mục `backend/`):
  `..\venv\Scripts\python.exe -m unittest test_forensics.py test_batch.py test_api.py -v`

## 2. Kiến trúc và kết quả v4

- **Tiếng Anh** dùng BERT, RoBERTa và Longformer kết hợp đặc trưng GPT-2 qua bộ phân loại xếp chồng.
- **Tiếng Việt** dùng PhoBERT, PhoBERT đối chiếu, XLM-R và GPT-2 tiếng Việt. Bộ kết hợp `specialists` và `v4.6` chấm cả văn bản lẫn từng câu.
- **OCR & Pháp y:** EasyOCR + PyMuPDF (`backend/ocr_engine.py`), Anti-Bypass + XAI (`backend/text_forensics.py`), PDF QR HMAC-SHA256 (`backend/pdf_report.py`), Chấm lớp `.ZIP` -> Excel (`backend/batch_processor.py`).
- **Giao diện đa nền tảng:** Showcase Editorial Minimal tại `/` (`frontend/showcase/`, thiết kế theo `DESIGN_SPEC.md` & skill `motionsites-architect`), Web Workspace SPA tại `/workspace` (`frontend/web/`), Chrome Extension `v3.2` (`frontend/extension/`), và Mobile App Android/iOS (`frontend/mobile/` — React Native + Expo SDK 58 + TypeScript Strict, đồng bộ 100% với Web qua FastAPI, chạy 1-click bằng `start_mobile.bat`).
- **CSDL:** Microsoft SQL Server 2022 (`VeriTextAI`), tài khoản demo mặc định: `giangvien@veritext.ai` / `sinhvien@veritext.ai` (mật khẩu `123456`).

### Kết quả kiểm định ngày 13/12/2026

**11/11 cổng đạt ở v4** so với **5/11 ở v3** trên cùng bộ kiểm định. Giữ nguyên mốc 84,00% cho S2. Đối chiếu [báo cáo v3](backend/output/v3_baseline_full_dual_unseen_gate.json) và [báo cáo v4 FP16](backend/output/v4_final_full_dual_unseen_gate.json).

| Cổng | Chỉ số | v3 | v4 | Yêu cầu |
|---|---|---:|---:|---:|
| EN gốc | Accuracy / FPR | 95,00% / 6,33% | 95,67% / 1,67% | ≥ 95,00% / ≤ 5,00% |
| VI gốc | Accuracy / FPR | 98,31% / 2,58% | 98,04% / 3,02% | ≥ 98,00% / ≤ 5,00% |
| TOEFL | Accuracy | 83,33% | 96,83% | ≥ 84,00% |
| EN Qwen2.5 S1 | Recall | 99,50% | 99,83% | ≥ 84,00% |
| EN Qwen2.5 S2 | Recall / BA | 84,17% / 88,92% | 93,00% / 95,67% | ≥ 84,00% / ≥ 84,00% |
| EN Phi-3.5 S1 | Recall | 97,50% | 99,83% | ≥ 84,00% |
| EN Phi-3.5 S2 | Recall / BA | 83,67% / 88,67% | 98,67% / 98,50% | ≥ 84,00% / ≥ 84,00% |
| VI Qwen2.5 S1 | Recall | 98,31% | 99,29% | ≥ 84,00% |
| VI Qwen2.5 S2 | Recall / BA | 46,63% / 72,02% | 84,90% / 90,94% | ≥ 84,00% / ≥ 84,00% |
| VI Phi-3.5 S1 | Recall | 62,19% | 91,81% | ≥ 84,00% |
| VI Phi-3.5 S2 | Recall / BA | 24,42% / 60,92% | 84,64% / 90,81% | ≥ 84,00% / ≥ 84,00% |

S1 là AI diễn đạt lại văn bản AI. S2 là AI viết lại văn bản người. BA là độ chính xác cân bằng. FPR là tỷ lệ bài của người bị gắn nhãn AI. Accuracy trên tập VI gốc giảm từ 98,31% xuống 98,04%. FPR tăng từ 2,58% lên 3,02%.

API giữ ngưỡng mặc định 0,5. Điểm EN được ánh xạ đơn điệu để ngưỡng gốc 0,66 tương ứng với 0,5. VI dùng trực tiếp ngưỡng 0,5. Các mô hình nằm trên RAM và lần lượt chuyển lên GPU khi cần. Trên RTX 3050 Laptop, [phép đo FP16](backend/output/v4_runtime_fp16.json) ghi nhận đỉnh toàn GPU 1,80 GB, tăng 1,34 GB so với nền. Giới hạn là 2,50 GB.

[Kiểm thử](backend/output/v4_phase6_qa.json) đạt 68/68 bài cho mô hình và 38/38 bài cho hệ thống trên bộ v4 trong `backend/output/`. Xem [nhật ký thí nghiệm](docs/EXPERIMENT_LOG.md) để đối chiếu kết quả CPU và FP16. Các văn bản Qwen2.5 và Phi-3.5 được tách khỏi dữ liệu huấn luyện và hiệu chuẩn. Nhóm đã xem kết quả trên bộ này qua nhiều vòng phát triển nên cần một tập mới để đánh giá độc lập.

## 3. Quy tắc an toàn bắt buộc
- KHÔNG xóa hoặc ghi đè các file checkpoint `backend/output/*_best.pt` và thư mục `backend/output/backup_pre_option_b/` khi chưa có xác nhận rõ ràng.
- Khi sửa API hoặc UI liên quan đến RBAC / Anti-Bypass / PDF QR, luôn chạy lại bộ test tương ứng để xác nhận xanh 100%.
- Trả lời ngắn gọn bằng tiếng Việt; mọi số liệu báo cáo phải đọc trực tiếp từ file JSON/CSV trong `backend/output/`, không suy đoán.
- **Tự động Git Push từng việc một (`auto-git-push`):** Bất kỳ chỉnh sửa nào (kể cả nhỏ nhất) hoặc khi một yêu cầu có nhiều hạng mục, cứ hoàn thành và kiểm chứng xong **từng hạng mục một** là tự động `git commit` (tiêu đề tiếng Việt gọn) và `git push` ngay lên `origin/main` (không dồn cục), trừ khi người dùng dặn rõ chưa push.
