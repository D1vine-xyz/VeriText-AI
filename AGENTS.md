# Quy tắc dự án VeriText AI (c:\DoAn)

## 1. Môi trường & Lệnh chuẩn
- Hệ điều hành: Windows (PowerShell). Luôn chạy Python bằng môi trường ảo: `c:\DoAn\venv\Scripts\python.exe` (PyTorch `2.14.1+cu126`, CUDA GPU `NVIDIA GeForce RTX 3050 Laptop GPU` với Mixed Precision FP16).
- Khởi chạy server: chạy `backend/run_server.py` hoặc `start_server.bat` (Showcase tại `http://localhost:8000/`, Trạm làm việc Workspace tại `http://localhost:8000/workspace`, Swagger UI tại `http://localhost:8000/docs`).
- Build lại trang Showcase (khi sửa `frontend/showcase/`): `Set-Location c:\DoAn\frontend\showcase ; npm run build`.
- Chạy bộ kiểm thử tự động (51 tests hệ thống Backend — từ thư mục `backend/`):
  `..\venv\Scripts\python.exe -m unittest test_classroom_drive.py test_forensics.py test_batch.py test_api.py -v`

## 2. Kiến trúc và kết quả v4

- **Tiếng Anh** dùng BERT, RoBERTa và Longformer kết hợp đặc trưng GPT-2 qua bộ phân loại xếp chồng.
- **Tiếng Việt** dùng PhoBERT, PhoBERT đối chiếu, XLM-R và GPT-2 tiếng Việt. Bộ kết hợp `specialists` và `v4.6` chấm cả văn bản lẫn từng câu.
- **OCR, Pháp y, Tối ưu Suy luận & Classroom Drive:** EasyOCR + PyMuPDF (`backend/ocr_engine.py`), Bộ đệm suy luận đa luồng `BoundedInferenceCache` (`backend/inference_cache.py` — LRU 256 mục, TTL 30 phút, phản hồi lặp `< 12 ms`, `0,00%` sai lệch xác suất) + `SelectiveGZipMiddleware` nén JSON (`-54,6%` đến `-80,5%`), Anti-Bypass + XAI + cảnh báo văn bản ngắn (`< 35` từ) / trộn song ngữ + **8 thể loại văn bản kiểm tra AI** (`backend/text_forensics.py`, `GET /api/v1/presets` — Nghiên cứu khoa học 30% → Khóa luận 35% → Bài luận 40% → Tiểu luận 50% → Báo chí 55% → Pháp luật/Kỹ thuật 60% → Bài văn/Văn học 65% → Blog/Tham khảo 70%), PDF QR HMAC-SHA256 (`backend/pdf_report.py`), Lớp học & Kho nộp bài trực tuyến (`backend/classroom_db.py`, `backend/storage_manager.py` — nộp đa phiên bản `v1→v2`, nộp thẳng từ kết quả tự kiểm tra, chỉnh sửa đợt nộp, lọc bài nộp, nhập `.ZIP` vào đợt nộp, thông báo Unread Badge, xuất Excel 4 sheet & `.ZIP` tệp gốc), Chấm lô `.ZIP` (`backend/batch_processor.py`, tối đa 100 tệp/đợt).
- **Giao diện đa nền tảng:** Showcase Editorial Minimal tại `/` (`frontend/showcase/`, thiết kế theo `DESIGN_SPEC.md` & skill `motionsites-architect`), Web Workspace SPA tại `/workspace` (`frontend/web/`), Chrome Extension `v3.2` (`frontend/extension/`), và Mobile App Android/iOS (`frontend/mobile/` — React Native + Expo SDK 58 + TypeScript Strict, 5 tab có Tab `Lớp học` & Badge thông báo, đồng bộ 100% với Web qua FastAPI, chạy 1-click bằng `start_mobile.bat`).
- **CSDL & Xác thực:** Microsoft SQL Server 2022 (`VeriTextAI`, **8 bảng** chuẩn hóa, **25 chỉ mục nóng** tự động), JWT + Bcrypt + OTP + **Google OAuth 2.0** (Đăng nhập / Đăng ký / Liên kết & Hủy liên kết), tài khoản demo mặc định: `giangvien@veritext.ai` / `sinhvien@veritext.ai` (mật khẩu `123456`) kèm lớp mẫu `23DTHD5` (mã mời `VT-23D5`).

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

[Kiểm thử Pha 6](backend/output/v4_phase6_qa.json) đạt `68/68` bài cho mô hình và `38/38` bài cho hệ thống; sau khi hợp nhất phân hệ Classroom Drive, tích hợp Google OAuth 2.0, tối ưu LRU Cache / Selective GZip / 25 chỉ mục SQL và chuẩn hóa 8 thể loại văn bản kiểm tra AI, bộ kiểm thử tự động hiện đạt **51/51 hệ thống Backend + 68/68 mô hình v4 (+ 4/4 suy luận GPU = 72/72) + 16/16 Mobile PASS** (tổng cộng **139/139** bài kiểm thử tự động). Xem [nhật ký thí nghiệm](docs/EXPERIMENT_LOG.md), [báo cáo tối ưu hệ thống](backend/output/v4_system_optimization_benchmark.json) và [cẩm nang bàn giao 2027](docs/HANDOFF_2027.md). Các văn bản Qwen2.5 và Phi-3.5 được tách khỏi dữ liệu huấn luyện và hiệu chuẩn. Nhóm đã xem kết quả trên bộ này qua nhiều vòng phát triển nên cần một tập mới để đánh giá độc lập.

## 3. Quy tắc an toàn bắt buộc
- KHÔNG xóa hoặc ghi đè các file checkpoint `backend/output/*_best.pt` và thư mục `backend/output/backup_pre_option_b/` khi chưa có xác nhận rõ ràng.
- Khi sửa API hoặc UI liên quan đến RBAC / Anti-Bypass / PDF QR, luôn chạy lại bộ test tương ứng để xác nhận xanh 100%.
- Trả lời ngắn gọn bằng tiếng Việt; mọi số liệu báo cáo phải đọc trực tiếp từ file JSON/CSV trong `backend/output/`, không suy đoán.
- **Tự động Git Push từng việc một (`auto-git-push`):** Bất kỳ chỉnh sửa nào (kể cả nhỏ nhất) hoặc khi một yêu cầu có nhiều hạng mục, cứ hoàn thành và kiểm chứng xong **từng hạng mục một** là tự động `git commit` (tiêu đề tiếng Việt gọn) và `git push` ngay lên `origin/main` (không dồn cục), trừ khi người dùng dặn rõ chưa push.
