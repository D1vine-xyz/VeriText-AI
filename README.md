# VeriText AI — Thẩm định văn bản AI song ngữ và liêm chính học thuật

Đồ án Chuyên ngành Kỹ thuật Phần mềm (**Chủ đề 6**) nghiên cứu và xây dựng nền tảng **VeriText AI** phát hiện văn bản do các Mô hình Ngôn ngữ Lớn (LLMs như ChatGPT, Gemini, Claude, Gemma) tạo ra, tích hợp **Định tuyến Ngôn ngữ Thông minh (Dynamic Language Router)**, **OCR Ngoại tuyến Song ngữ**, **Pháp y Văn bản chống qua mặt (Anti-Bypass)**, **Giải thích Ngôn ngữ học (Explainable AI - XAI)**, **Bản đồ Chương/Mục & So sánh 2 Phiên bản (Version Diff)**, **Chấm bài lớp học hàng loạt (`.ZIP` -> Trùng lặp chéo $\ge 75\%$ -> Excel 3 sheet)**, **Biên bản PDF ký số `HMAC-SHA256` & QR Code**, cùng CSDL **Microsoft SQL Server 2022 (`VeriTextAI`)** và **Phân quyền 3 tầng Khách / Sinh viên / Giảng viên (JWT + Bcrypt + OTP + Google OAuth 2.0)**.

- **Tiếng Anh** dùng BERT, RoBERTa và Longformer kết hợp đặc trưng GPT-2 qua bộ phân loại xếp chồng.
- **Tiếng Việt** dùng PhoBERT, PhoBERT đối chiếu, XLM-R và GPT-2 tiếng Việt. Bộ kết hợp `specialists` và `v4.6` chấm cả văn bản lẫn từng câu.

## Kết quả v4 trên bộ kiểm định song ngữ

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

Các văn bản Qwen2.5 và Phi-3.5 được tách khỏi dữ liệu huấn luyện và hiệu chuẩn. Nhóm đã xem kết quả trên bộ này qua nhiều vòng phát triển nên cần một tập mới để đánh giá độc lập. Xem [nhật ký thí nghiệm](docs/EXPERIMENT_LOG.md) để đối chiếu lượt CPU, kết quả FP16 và các mẫu có cờ lỗi khi sinh dữ liệu.

Các mô hình nằm trên RAM và lần lượt chuyển lên GPU khi cần. Trên RTX 3050 Laptop, [phép đo FP16](backend/output/v4_runtime_fp16.json) ghi nhận đỉnh toàn GPU 1,80 GB, tăng 1,34 GB so với nền. Giới hạn là 2,50 GB. [Kiểm thử](backend/output/v4_phase6_qa.json) đạt 68/68 bài cho mô hình và 38/38 bài cho hệ thống trên bộ v4 trong `backend/output/`.

---

## Phân Tầng Quyền Truy Cập 3 Cấp (Phương Án 2 — Guest / Student / Teacher)

| Vai trò | Phạm vi & Tính năng được phép |
| :--- | :--- |
| **Khách (Chưa đăng nhập) & Chrome Extension `v3.2`** | Kiểm tra nhanh văn bản & tệp (`.DOCX`, `.PDF`/OCR, `.DOC`, `.TXT`, ảnh) kèm `% AI`, tô màu câu, Anti-Bypass, bằng chứng XAI (*Vì sao hệ thống kết luận như vậy?*) và xác thực công khai mã QR PDF (`VT-...`). **Không lưu vào SQL Server**; các API lịch sử/so sánh/PDF/lớp học trả `401 Unauthorized` và hiện cổng đăng nhập sạch trên UI. |
| **Sinh viên (`student`)** | Mở khóa toàn bộ không gian học tập: **vào lớp bằng mã mời (`VT-23D5`)**, **nộp trực tiếp tệp bài tập (`.DOCX`/`.PDF`/`.TXT`) đa phiên bản (`v1 → v2`) kiểu Google Classroom/Drive**, xem trạng thái duyệt & lời phê Giảng viên, đối chiếu `v1 → v2`, lưu & cô lập lịch sử cá nhân trên SQL Server, lọc đa chiều, ghim bài, **Student Coach**, **Từ điển miễn trừ** và xuất **Biên bản PDF + QR** (tôn trọng quyền bật/tắt xem `% AI` của Giảng viên). Bị chặn `403` ở phân hệ Tạo lớp, Chấm `.ZIP` & Phê duyệt. |
| **Giảng viên (`teacher`)** | Toàn quyền hệ thống: **Tạo lớp & sinh mã mời**, mở **Thư mục Đợt nộp bài trực tuyến** (tự áp ngưỡng & Từ điển chuyên ngành cho cả lớp, xem sinh viên chưa nộp, quét trùng lặp chéo $\ge 75\%$, đối chiếu bản sửa `v1 → v2`, tải tệp gốc từng bài hoặc cả đợt `.ZIP`, xuất **Excel 4 sheet**), đồng thời giữ nguyên công cụ **Chấm nhanh tệp `.ZIP` từ LMS** (tới 100 tệp/đợt) và **Phê duyệt / Ghi điểm & Lời phê** đồng bộ hai chiều lên **Biên bản PDF ký số HMAC-SHA256 + QR**. |

---

## Cấu Trúc Dự Án (Fullstack 3-Tier Architecture)

```text
DoAn/
├── AGENTS.md                          # Quy tắc & bộ nhớ thường trực của dự án cho AI Agent
├── DESIGN_SPEC.md                     # Bản khóa thiết kế Showcase Editorial Minimal (MotionSites)
├── .agents/skills/                    # Bộ Agent Skills chuyên biệt (kaggle-pipeline, motionsites-architect,
│                                      # clean-product-ui, qa-hardening-gate, thesis-architect, thesis-defense-kit, auto-git-push)
├── frontend/                          # Tầng Giao diện Người dùng (Client-Side)
│   ├── showcase/                      # Trang Giới thiệu Điện ảnh tại `/` (Vite + React 19 + TS + Tailwind v4 + GSAP + Lenis)
│   ├── web/                           # Trạm làm việc Web Workspace SPA tại `/workspace` (HTML5, CSS, Vanilla JS)
│   │   ├── index.html                 # 3 Tab chính (Thẩm định, Lớp học & Nộp bài trực tuyến/ZIP, Lịch sử), Thanh trái & Ctrl+K
│   │   ├── style.css                  # Minimalist Paper & Graphite Dark/Light Mode (View Transitions API, Responsive)
│   │   └── app.js                     # Logic suy luận, Classroom Drive (SV nộp bài/GV chấm duyệt), Anti-Bypass, XAI, Version Diff, Batch Excel
│   ├── extension/                     # Tiện ích trình duyệt Chrome Extension Manifest v3 (v3.2.0 — Tinh gọn không cần đăng nhập)
│   │   ├── manifest.json              # Khai báo quyền, Service Worker, Context Menus & web_accessible_resources (v3.2.0)
│   │   ├── background.js              # Menu chuột phải: Quét đoạn bôi đen & Quét toàn trang web
│   │   ├── popup.html / popup.js      # Kiểm tra nhanh văn bản & tệp (.DOCX/.PDF OCR/.DOC/.TXT/Ảnh) kèm giải thích XAI
│   │   ├── content_script.js          # Nút nổi bôi đen gắn logo VeriText AI & Modal kết quả XAI trực tiếp trên trang
│   │   └── icons/                     # Bộ biểu tượng logo VeriText AI đồng bộ (16/32/48/128px)
│   ├── mobile/                        # Ứng dụng Di động Android/iOS (React Native + Expo SDK 58 + TypeScript Strict)
│   │   ├── app/(tabs)/                # 5 Tab: Quét AI & Camera OCR, Lớp học (Badge), Quét QR PDF, Lịch sử, Tài khoản & Server IP
│   │   ├── app/                       # Stack chi tiết: courses, assignment/[id], auth (OTP & Google OAuth), scan/[id], compare, classroom/[id]
│   │   ├── src/                       # Typed API Client (0 lỗi 401), Zustand + SecureStore, TanStack Query, 16 Unit tests
│   │   └── assets/                    # Bộ icon, adaptive-icon & splash đồng bộ từ logo VeriText AI
│   └── README.md                      # Hướng dẫn cài đặt và sử dụng Frontend
│
├── backend/                           # Tầng Dịch vụ Máy chủ, Pháp y Văn bản & Lõi AI (Server & AI Pipeline)
│   ├── api.py                         # RESTful API FastAPI (56 routes, SelectiveGZipMiddleware, 3-Tier RBAC, HMAC Verify)
│   ├── run_server.py                  # Script khởi động server & tự động mở trình duyệt (http://localhost:8000)
│   ├── inference.py                   # Suy luận song ngữ và phân tích từng câu
│   ├── inference_cache.py             # Bộ nhớ đệm suy luận đa luồng BoundedInferenceCache (LRU 256 mục, TTL 30m, < 12 ms, 0% drift)
│   ├── hybrid_runtime.py              # Chuyển lần lượt từng mô hình lên GPU
│   ├── vi_blend.py                    # Kết hợp specialists và v4.6
│   ├── verify_v4_runtime.py           # Đo VRAM khi suy luận FP16
│   ├── ocr_engine.py                  # OCR Ngoại tuyến Song ngữ Anh-Việt (PyMuPDF + EasyOCR) cho Ảnh & PDF Scan
│   ├── text_forensics.py              # Anti-Bypass, Bộ lọc học thuật, XAI, Whitelist, Bản đồ Chương/Mục, Đọc hiểu, Version Diff
│   ├── batch_processor.py             # Giải nén .ZIP an toàn (chống Zip Slip/Bomb), Trùng lặp chéo >=75% & Xuất Excel/CSV
│   ├── auth.py                        # Xác thực JWT, Bcrypt (12 rounds), OTP quên mật khẩu, RBAC 3 tầng & Google OAuth 2.0
│   ├── database.py                    # Quản trị CSDL SQL Server 2022 (8 bảng: users, detection_history, courses, assignments, submissions...)
│   ├── classroom_db.py                # Nghiệp vụ CSDL Lớp học & Kho nộp bài đa phiên bản (v1->v2, phê duyệt đồng bộ PDF QR, seed VT-23D5)
│   ├── storage_manager.py             # Hybrid File Storage kiểu Drive (backend/storage/submissions/, SHA-256, chống Path Traversal, nén .ZIP)
│   ├── file_parser.py                 # Trích xuất đa định dạng (.txt UTF-8 BOM, .docx + bảng, .doc, .pdf, ảnh OCR)
│   ├── pdf_report.py                  # Sinh Biên bản Kiểm định PDF A4 (ReportLab ArialVN + Lời phê GV + QR Code + XAI)
│   ├── models.py                      # BERT, RoBERTa, Longformer, PhoBERT và XLM-R
│   ├── test_classroom_drive.py        # 6 Integration tests khép kín Lớp học, Nộp tệp v1->v2, Trùng lặp chéo, Excel/ZIP & Anti-IDOR
│   ├── test_forensics.py              # 11 Unit tests cho Anti-Bypass, 8 thể loại AI, văn bản ngắn/trộn song ngữ, XAI & Version Diff
│   ├── test_batch.py                  # 7 Unit tests cho .ZIP tiếng Việt dài, .TXT UTF-16/CP1258, .DOCX Header/Bảng, OCR & Excel/CSV
│   ├── test_api.py                    # 27 Integration tests E2E (Song ngữ, Google OAuth 2.0, LRU Cache/GZip/SQL Index, OCR, QR, OTP & RBAC)
│   ├── data/                          # Tập kiểm định khóa cứng (english_v2_test, vietnamese_v3_test, toefl, unseen_holdout Qwen2.5/Phi-3.5) + vietnamese_v3_train/val
│   └── output/                        # 27 tệp production v4 (*_best.pt, Hybrid Stacking joblib, Temperature JSON, báo cáo JSON/CSV)
│
├── docs/                              # Tài liệu đồ án, nhật ký thực nghiệm v4, hồ sơ nguồn dữ liệu, biểu đồ & gói Demo
│   ├── CHỦ ĐỀ 6.docx                  # Phiếu giao đề tài chính thức
│   ├── EXPERIMENT_LOG.md              # Nhật ký thực nghiệm v3 -> v4 (CPU vs FP16, 11/11 cổng Unseen)
│   ├── V4_CODEX_ARCHIVE.md            # Hồ sơ kỹ thuật toàn bộ cấu hình, trọng số & thay đổi v4
│   ├── Nguon_du_lieu_VeriText_AI_v4.docx # Hồ sơ nguồn gốc dữ liệu Human/AI song ngữ Anh-Việt
│   ├── KE_HOACH_NANG_CAP_CHUYEN_NGANH.md # Báo cáo kiến trúc & các giai đoạn nâng cấp VeriText AI
│   ├── BAO_CAO_TIEN_DO_TOAN_DU_AN.md  # Nhật ký tiến độ toàn bộ các giai đoạn dự án
│   ├── demo_samples/                  # Gói mẫu đa định dạng `Lop_K16_TieuLuan_Demo.zip` (.docx, .pdf, .txt)
│   └── reports/figures/               # Bộ 4 biểu đồ v4 300 DPI + 9 biểu đồ lưu trữ v1–v3 phục vụ Luận văn & Slide bảo vệ
│
├── start_server.bat                   # Script 1-click khởi chạy FastAPI Backend + Web trên Windows (0.0.0.0:8000)
├── start_mobile.bat                   # Script 1-click khởi chạy Mobile App Expo (+ tự bật adb reverse cho Android USB)
└── README.md                          # Tài liệu tổng quan dự án
```

---

## Hướng Dẫn Cài Đặt & Khởi Chạy

### 1. Cài đặt môi trường & CSDL
- **Python:** Khuyến nghị Python 3.10+ (môi trường ảo tại `c:\DoAn\venv`).
- **CSDL:** Microsoft SQL Server 2022 + `ODBC Driver 17 for SQL Server` (hệ thống tự khởi tạo database `VeriTextAI`, 8 bảng chuẩn hóa gồm `users`, `detection_history`, `classroom_batches`, `password_reset_otps`, `courses`, `course_enrollments`, `assignments`, `assignment_submissions`, 2 tài khoản mẫu và lớp học mẫu `23DTHD5` mã mời `VT-23D5` ngay lần chạy đầu tiên).

```powershell
# Tạo và kích hoạt môi trường ảo (Windows PowerShell)
python -m venv venv
.\venv\Scripts\Activate.ps1

# Cài đặt thư viện Backend
pip install -r backend/requirements.txt
```

### 2. Khởi chạy Hệ thống (Backend API + Web Dashboard)

Để chạy v4, đặt đầy đủ bộ trọng số, tokenizer và các tệp `joblib` tương ứng trong `backend/output/`. Máy cần có sẵn mô hình GPT-2 của hai ngôn ngữ và cấu hình của các mô hình phân loại. Danh mục và mã SHA-256 nằm trong `artifact_sha256` và `reference_sha256` của [báo cáo v4](backend/output/v4_final_full_dual_unseen_gate.json). Các checkpoint và hai tệp Hybrid lớn được lưu cục bộ ngoài Git.

```powershell
# Cách 1: Nhấp đúp hoặc chạy file batch ở thư mục gốc
.\start_server.bat

# Cách 2: Khởi chạy qua môi trường ảo Python
.\venv\Scripts\python.exe backend\run_server.py
```
- **Trang Giới thiệu (Showcase Editorial Minimal):** `http://localhost:8000/`
- **Trạm Làm Việc (Web Workspace Dashboard SPA):** `http://localhost:8000/workspace`
- **Tài liệu Swagger UI:** `http://localhost:8000/docs`
- PyTorch dùng FP16 khi có CUDA và chuyển sang CPU khi thiếu GPU. API giữ ngưỡng mặc định 0,5 và cung cấp danh mục **8 thể loại văn bản kiểm tra AI** (`GET /api/v1/presets`: Nghiên cứu khoa học 30%, Khóa luận 35%, Bài luận 40%, Tiểu luận 50%, Báo chí 55%, Pháp luật/Kỹ thuật 60%, Bài văn/Văn học 65%, Blog/Tham khảo 70%) đồng bộ xuyên suốt Web, Mobile và Chrome Extension. Điểm EN được ánh xạ đơn điệu để ngưỡng gốc 0,66 tương ứng với 0,5. VI dùng trực tiếp ngưỡng 0,5.
- **Tài khoản Demo tích hợp sẵn (kèm lớp mẫu `23DTHD5` · Mã mời `VT-23D5`):**
  - **Giảng viên:** `giangvien@veritext.ai` / `123456` *(Toàn quyền: tạo lớp/đợt nộp, nhập `.ZIP` thẳng vào đợt nộp hoặc chấm nhanh `.ZIP`, trùng lặp chéo ≥ 75%, phê duyệt đồng bộ 2 chiều PDF QR, xuất Excel 4 sheet & `.ZIP` tệp gốc)*
  - **Sinh viên:** `sinhvien@veritext.ai` / `123456` *(Tự kiểm tra → nộp thẳng vào đợt bài tập, nộp lại `v1→v2`, so sánh phiên bản, nhận thông báo lời phê GV, cô lập lịch sử cá nhân & khóa chống xóa bài nộp theo RBAC)*
  - **Khách:** Mở trực tiếp `/workspace` hoặc Chrome Extension `v3.2` không cần đăng nhập để kiểm tra nhanh + xem XAI.

### 3. Khởi chạy Song Song Mobile App (Android / iOS — React Native + Expo)
```powershell
# Chạy 1-click (tự động cấu hình adb reverse tcp:8000 tcp:8000 nếu cắm cáp USB Android)
.\start_mobile.bat
```
- Mở song song cùng `start_server.bat`: Web trên máy tính truy cập `http://localhost:8000`, điện thoại Android/iOS (Expo Go) kết nối qua USB (`http://localhost:8000`) hoặc IP Wi-Fi LAN hiển thị trên console server — **đồng bộ 100% tài khoản, lịch sử, lời phê Giảng viên và mã QR với Web qua SQL Server**.

### 4. Chạy Bộ Kiểm Thử Tự Động (51 Backend + 68 Model + 16 Mobile Unit Tests)
```powershell
# Backend hệ thống (51/51 tests: Classroom Drive, Forensics, Batch, E2E API, 8 Thể loại AI, Google OAuth 2.0, LRU Cache/GZip/25 SQL Indexes & Bảo mật RBAC)
Set-Location c:\DoAn\backend
..\venv\Scripts\python.exe -m unittest test_classroom_drive.py test_forensics.py test_batch.py test_api.py -v

# Kiểm thử lõi mô hình Hybrid v4 (68/68 tests — 12 file kiểm thử mô hình độc lập; cộng test_inference.py là 72/72)
..\venv\Scripts\python.exe -m unittest test_full_unseen_gate.py test_gen_local_vi_gemma3.py test_merge_vi_v43_dataset.py test_train_vi_features.py test_train_vi_grouping.py test_train_vi_safety.py test_train_vi_thresholds.py test_train_vi_v4.py test_vi_blend.py test_vi_distribution.py test_vi_lexical.py test_vi_lexical_meta.py -v

# Mobile App (TypeScript Strict + 16/16 Node native unit tests)
Set-Location c:\DoAn\frontend\mobile
npx tsc --noEmit ; node --test src/utils/__tests__/utils.test.mjs
```

### 5. Hồ sơ Thực nghiệm & Tái lập Kiểm định v4
- Toàn bộ lịch sử huấn luyện trên Kaggle GPU T4, bộ siêu tham số v4, danh sách 27 artifact SHA-256 và phép đo VRAM FP16 được lưu tại [`docs/EXPERIMENT_LOG.md`](docs/EXPERIMENT_LOG.md) và [`docs/V4_CODEX_ARCHIVE.md`](docs/V4_CODEX_ARCHIVE.md).
- Kiểm chứng nhanh VRAM FP16 trên RTX 3050: `Set-Location c:\DoAn\backend ; ..\venv\Scripts\python.exe verify_v4_runtime.py`.

---

## Các tập dữ liệu gốc dùng để đối chiếu

| Bộ dữ liệu | Tổng số mẫu | Phân chia Train / Val / Test | Tỷ lệ Nhãn | Đặc tả & Mục đích sử dụng |
| :--- | :---: | :---: | :---: | :--- |
| **`english_v2_*.csv`** *(Đa miền v2)* | **12,000** | `9,600` / `1,200` / `1,200` | 50% Người / 50% AI | Đa miền Tiếng Anh: Tin tức + Bài luận sinh viên DAIGT + Học thuật HC3 + Humanized AI |
| **`vietnamese_v3_*.csv`** *(Pre-2022 v3.1)* | **15,000** | `10,500` / `2,250` / `2,250` | 50% Người / 50% AI | **22 phân nhóm** Tiếng Việt: Văn bản người xuất bản $\le 2022$ đối trọng Multi-LLM 2025 & Paraphrase |
| **`toefl_dataset.csv`** *(Zero-Shot OOD)* | **252** | Kiểm thử độc lập 100% | 126 Người / 126 AI | Đánh giá khả năng tổng quát hóa ngoại miền (**Cross-Domain Zero-Shot**) trên bài luận học thuật |
| *(Tập cơ sở Giai đoạn v1)* `train/val/test.csv` | *19,148* | *`13,403` / `2,872` / `2,873`* | *57.1% Người / 42.9% AI* | *Tập đối chứng đơn miền tin tức ban đầu (GossipCop + LIAR) dùng để chứng minh hiệu quả nâng cấp đa miền* |

---

## Lịch sử thí nghiệm trước v4

Các bảng dưới đây giữ số liệu từng đợt huấn luyện cũ. Bảng v4 ở đầu trang so sánh hai phiên bản bằng cùng quy trình kiểm định.

### 1. Tuyến Tiếng Anh Đa Miền (`english_v2` — 12.000 mẫu & Ngoại miền `TOEFL` — 252 bài luận)

Để khắc phục hiện tượng **Dịch chuyển miền (Domain Shift)** khi mô hình chỉ học trên tin tức gặp bài luận học thuật của sinh viên, hệ thống nâng cấp lên tập đa miền `english_v2` (12.000 mẫu), hiệu chuẩn xác suất **Temperature Scaling** (`T_BERT = 1.1454`, `T_RoBERTa = 1.3377`, `T_Longformer = 1.3900`) và dung hợp qua **Stacking Meta-Classifier** (trọng số tối ưu `ensemble_weights.json`: **BERT `46.61%`**, **RoBERTa `37.50%`**, **Longformer `15.89%`**):

| Mô hình / Chiến lược (`threshold = 0.5`) | Multi-Domain Acc | Precision | Recall | F1-Score | AUC-ROC | Zero-Shot TOEFL Acc | TOEFL Recall | TOEFL F1 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **BERT** (`bert-base-uncased`) | 93.92% | 91.76% | 96.50% | 94.07% | 98.50% | 81.75% | **100.00%** | 84.56% |
| **RoBERTa** (`roberta-base`) | 92.33% | 88.72% | **97.00%** | 92.68% | 96.70% | 75.40% | **100.00%** | 80.25% |
| **Longformer** (`longformer-base-4096`, 1024) | 90.83% | 86.57% | 96.67% | 91.34% | 98.30% | 75.79% | **100.00%** | 80.51% |
| **Ensemble (Simple Soft Voting)** | 93.17% | 90.09% | **97.00%** | 93.42% | **98.69%** | 76.59% | **100.00%** | 81.03% |
| **Ensemble (Weighted Soft Voting)** | 94.25% | 92.34% | 96.50% | 94.38% | 98.56% | 80.16% | **100.00%** | 83.44% |
| **Ensemble (Stacking + Temp Scaling)** | **95.08%** | **93.98%** | 96.33% | **95.14%** | 98.60% | **83.33%** | **100.00%** | **85.71%** |

> **Giá trị khoa học nổi bật:** So với mô hình Giai đoạn v1 đơn miền (vốn đạt `96.52%` trên miền tin tức nhưng giảm xuống `64.68%` ở ngưỡng mặc định `0.5` khi gặp bài luận TOEFL), kiến trúc **Ensemble Stacking + Temperature Scaling v2** vừa giữ vững độ chính xác đa miền **`95.08%`**, vừa đưa độ chính xác **Zero-Shot trên TOEFL tăng vọt `+18.65%` (lên `83.33%`)** mà không cần chỉnh tay ngưỡng, đồng thời bắt trúng **100% (126/126)** bài luận ChatGPT.

---

### 2. Tuyến Tiếng Việt Bản Địa Hóa (`PhoBERT base v2` + `PyVi` — v3.1 15.000 mẫu, 22 phân nhóm)

Nhằm triệt tiêu nguy cơ "nhiễm bẩn dữ liệu hậu ChatGPT" ở các nguồn web sau năm 2023 và chống chấm oan văn phong tự sự/kỹ thuật của người thật, tuyến Tiếng Việt được huấn luyện trên bộ dữ liệu **`vietnamese_v3_*.csv` (15.000 mẫu, 22 phân nhóm)**:

| Phiên bản Tuyến Tiếng Việt | Quy mô & Đa dạng Thể loại | Test Accuracy | Precision | Recall | F1-Score | ROC-AUC | Ghi chú cải tiến |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| *Giai đoạn 2 (`PhoBERT 8K Pre-2022`)* | 8,000 mẫu (12 thể loại) | 99.08% | 98.52% | 99.67% | 99.09% | 0.9991 | Tăng `+22.9%` đa thể loại so với bản 5K đời đầu |
| **Giai đoạn 3 (`PhoBERT v3.1 Pre-2022`)** | **15,000 mẫu (22 phân nhóm)** | **98.58%** | **97.89%** | **99.29%** | **98.59%** | **0.9989** | Bổ sung Blog tự thuật `C4-vi <=2020` (`96.67%`), CNTT thực tế (`96.00%`), Pháp luật/Giáo dục/Báo chí (`100%`), AI Humanized (`100%`), AI Paraphrase (`97.56%`); sai số hiệu chuẩn cực thấp `ECE = 0.0167` |

---

## Các Phân Hệ Kỹ Thuật Nổi Bật Của `VeriText AI`

### 1. Cơ Chế Cửa Sổ Trượt Đa Đoạn (`Sliding-Window Multi-Chunk Aggregation`)
- Tự động chia các bài tiểu luận / khóa luận dài vượt ngưỡng ngữ cảnh (`> 256` tokens với PhoBERT hoặc `> 1024` tokens với Longformer) thành các đoạn chồng lấp thông minh.
- Mỗi mô hình chấm các đoạn theo giới hạn ngữ cảnh riêng. Bộ phân loại cuối kết hợp điểm của các mô hình với đặc trưng ngôn ngữ để chấm toàn bài.
- Tự động bảo vệ các tiêu đề mục ngắn ($\le 4$ từ như `1. Mở đầu`, `Kết luận:`) ở trạng thái trung tính, tránh báo động giả.

### 2. Pháp Y Văn Bản (`Anti-Bypass`), Bộ Lọc Học Thuật, XAI & Công Cụ Đối Chiếu Chuyên Sâu
- **Anti-Bypass Detector (`text_forensics.py`):** Phát hiện và khôi phục tức thì các kỹ thuật qua mặt máy dò: chèn **ký tự tàng hình Zero-Width** (`ZWSP`, `ZWNJ`, `ZWJ`, `Soft Hyphen`, `Bidi`), tráo **ký tự đồng hình Cyrillic/Hy Lạp giả Latin** (`а`, `е`, `о`, `р`, `с`...) và khoảng trắng Unicode bất thường.
- **Smart Academic Filter & Domain Whitelist:** Tự động loại trừ trích dẫn nguyên văn trong ngoặc kép (`"..."` $\ge 8$ từ), mục *Tài liệu tham khảo / References* và các thuật ngữ chuyên ngành do người dùng khai báo để không chấm oan sinh viên.
- **Explainable AI (XAI) & Phân loại 4 Cấp độ:** Cung cấp bằng chứng minh bạch gồm **Burstiness Score** (nhịp câu), **Perplexity Proxy**, **MATTR** (đa dạng từ vựng), cụm từ khuôn mẫu LLM (EN/VI) và 4 cấp độ: *Tự viết hoàn toàn* -> *Nghi vấn AI biên tập* -> *Văn bản lai (Hybrid)* -> *AI sinh toàn phần*.
- **Bản đồ Chương/Mục, Đọc hiểu & So sánh 2 Phiên bản (`Version Diff`):** Tách tỷ lệ `% AI` theo từng Chương/Mục bài luận, đếm trích dẫn học thuật (APA/IEEE), đối chiếu mức giảm `% AI` giữa Bản cũ và Bản chỉnh sửa mới, kèm **Bảng Lệnh Nhanh (`Ctrl + K`)** trên Workspace.

### 3. Lớp Học & Kho Nộp Bài Trực Tuyến (Classroom Drive) Hợp Nhất Chấm Lô `.ZIP`
- **Vòng đời khép kín 1 nền tảng:** Giảng viên tạo lớp học phần (tự sinh mã mời như `VT-23D5`) và mở các thư mục đợt bài tập; Sinh viên tham gia lớp, tự kiểm tra rồi bấm **Nộp bản này vào bài tập…** (`source_scan_id`) hoặc nộp tệp `.DOCX/.PDF/.TXT`/ảnh OCR đa phiên bản (`v1 → v2`).
- **Hợp nhất `.ZIP` vào Đợt nộp (`POST /api/v1/assignments/{id}/import-zip`):** Giảng viên có thể nhập thẳng tệp `.ZIP` (tối đa `100` bài / `100 MB`, chống Zip Slip/Zip Bomb) từ Moodle/Email vào đúng đợt nộp để khớp MSSV/họ tên, lưu tệp gốc vào `backend/storage/submissions/`, phát hiện **trùng lặp chéo nội bộ lớp $\ge 75\%$** (TF-IDF Cosine) và xuất bảng điểm **Excel `.XLSX` 4 sheet** (*Bảng điểm, Chưa nộp, Trùng lặp chéo, Tổng quan* — chống Formula Injection), **`.CSV` UTF-8 BOM** hoặc tải trọn gói **`.ZIP` tệp gốc** (vẫn giữ nhánh chấm nhanh `.ZIP` độc lập xuất Excel 3 sheet).
- **Bảo mật & đồng bộ 2 chiều:** Bật/tắt ẩn điểm AI (`allow_student_see_ai`) khóa kín trên mọi API (`/assignments`, `/history`, `/history/export`, `/compare`, `/stats`, `/classes/summary`, `/report/pdf`, `/verify`), chặn sinh viên xóa lượt chấm của bài đã nộp (`403`), đồng bộ phê duyệt 2 chiều nguyên tử giữa `assignment_submissions` và `detection_history`, kèm thông báo **Unread Badge** (`/api/v1/notifications/summary`).

### 4. Biên Bản Kiểm Định PDF + Lời Phê Giảng Viên + Chữ Ký Số `HMAC-SHA256` & Mã QR
- Xuất chứng nhận PDF khổ A4 bằng `ReportLab` ArialVN đầy đủ Bold/Italic, tích hợp cảnh báo Anti-Bypass, bảng XAI, đóng góp từng mô hình PLM, câu tô màu và **Lời phê / Trạng thái phê duyệt chính thức của Giảng viên**.
- Gắn **Mã chứng thực `HMAC-SHA256`** (`VT-XXXXXX-XXXXXXXX`) kèm **QR Code** đối chiếu công khai (không cần đăng nhập) trực tiếp với SQL Server qua `GET /api/v1/verify/{audit_code}`.

### 5. Chrome Extension Manifest v3 (`v3.2.0` — Tinh Gọn Không Cần Đăng Nhập)
- Hoạt động tức thì ở chế độ **Kiểm tra nhanh không cần đăng nhập** (đồng nhất với chế độ Khách trên Web Workspace), không xả rác dữ liệu vào SQL Server.
- Hỗ trợ kiểm tra trực tiếp văn bản bôi đen, quét toàn trang và **tải tệp trực tiếp từ Popup (`.DOCX`, `.PDF` kể cả scan OCR, `.DOC`, `.TXT`, ảnh `.PNG`/`.JPG`)**, hiển thị `% AI` kèm mục giải thích **"Vì sao hệ thống kết luận như vậy?"** (XAI + Anti-Bypass) và bộ nhận diện **logo VeriText AI** đồng bộ trên icon, popup và nút nổi trên trang.

### 6. Mobile App Đa Nền Tảng (`frontend/mobile/` — React Native + Expo SDK 58)
- Tách riêng hoàn toàn khỏi Web nhưng **đồng bộ thời gian thực 100%** qua chung Backend FastAPI (`0.0.0.0:8000`) và SQL Server `VeriTextAI` (TanStack Query + `AppState` focus sync + JWT mã hóa trong `expo-secure-store`).
- **5 màn hình đồng bộ cho di động:** **Quét AI & Camera OCR** (kèm nút nộp thẳng kết quả tự kiểm tra vào đợt bài tập cho SV), **Tab Lớp học & Nộp bài** (có Badge thông báo hành động, tạo lớp/đợt nộp, nộp tệp/ảnh OCR/dán chữ, xem SV chưa nộp, đối chiếu `v1→v2`, duyệt nhanh), **Camera Quét QR** xác thực trực tiếp Biên bản PDF (`HMAC-SHA256`), **Lịch sử & KPI đồng bộ** (Guest Gate 0 lỗi `401`, Ghim/Xóa, So sánh 2 bản, Lời phê GV / Student Coach, Chia sẻ PDF + QR) và **Tài khoản & Cấu hình Server** (đổi IP LAN / USB `adb reverse` + Ping `/health` + Sáng/Tối).

---

## Danh Mục RESTful API Endpoints Chính (`backend/api.py`)

| Phương thức | Đường dẫn Endpoint | Quyền truy cập | Mô tả Chức năng |
| :---: | :--- | :---: | :--- |
| **`GET`** | `/` • `/workspace` | Công khai | Phục vụ trang **Showcase Editorial Minimal** và **Web Workspace SPA** (tự chuyển hướng `/?verify=...`) |
| **`GET`** | `/health` • `/api/v1/health` | Công khai | Trạng thái máy chủ, thiết bị (`CUDA GPU`/`CPU`) và tình trạng **8 mô hình Hybrid v4** |
| **`POST`** | `/api/v1/detect` • `/detect/sentences` | Khách / Đã đăng nhập | Dự đoán nhanh / cấp câu (Khách không lưu DB; tài khoản đăng nhập tự lưu lịch sử) |
| **`POST`** | `/api/v1/detect/web` | Khách / Đã đăng nhập | Phân tích toàn diện (Song ngữ + Sliding-Window + Anti-Bypass + XAI; Khách trả `guest_mode: true`) |
| **`POST`** | `/api/v1/detect/upload` | Khách / Đã đăng nhập | Tải lên & thẩm định `.PDF` (gồm OCR scan), `.DOCX`, `.DOC`, `.TXT`, ảnh `.PNG/.JPG/.WEBP` |
| **`POST`** | `/api/v1/detect/batch` | Khách / Đã đăng nhập | Phân tích hàng loạt tối đa 50 văn bản JSON trong một request |
| **`GET`** | `/api/v1/verify/{audit_code}` | Công khai | **Cổng Xác thực Chống giả mạo Biên bản** đối chiếu `HMAC-SHA256` với SQL Server |
| **`POST`** | `/api/v1/auth/register` • `login` • `google` | Công khai | Đăng ký, đăng nhập JWT + Bcrypt và **1-Click Google OAuth 2.0** |
| **`POST`** | `/api/v1/auth/forgot-password` • `reset-password` | Công khai | Khôi phục mật khẩu bằng **OTP 6 số băm HMAC-SHA256** (hiệu lực 10 phút, ẩn `demo_otp` mặc định trừ khi bật `ALLOW_LOCAL_DEMO_OTP=1`) |
| **`GET/PUT`** | `/api/v1/auth/me` • `profile` • `preferences` • `change-password` | Đã đăng nhập (`401`) | Hồ sơ (khóa chống tự nâng quyền RBAC `403`), cấu hình cá nhân hóa (**Domain Whitelist**) & đổi mật khẩu |
| **`GET/DEL`** | `/api/v1/history` • `/history/{id}` • `PATCH /history/{id}/pin` | Đã đăng nhập (`401`) | Nhật ký SQL Server lọc đa chiều (`q`, `class_code`, `language`, `verdict`, `review_status`, `date_from/to`, `pinned_only`) |
| **`GET`** | `/api/v1/history/export` • `/api/v1/stats` • `/api/v1/classes/summary` | Đã đăng nhập (`401`) | Xuất lịch sử đang lọc ra `.XLSX`/`.CSV`, thống kê KPI & tóm tắt theo lớp đúng chuẩn RBAC |
| **`POST`** | `/api/v1/compare` | Đã đăng nhập (`401`) | **So sánh 2 phiên bản bài viết (`Version Diff`)** theo 2 lượt quét lịch sử hoặc 2 đoạn văn bản |
| **`GET`** | `/api/v1/report/pdf/{id}` | Đã đăng nhập (`401`) | **Xuất Biên bản Kiểm định PDF A4** kèm Lời phê GV, QR Code & chữ ký số `HMAC-SHA256` |
| **`PATCH`** | `/api/v1/history/{id}/review` | Giảng viên (`403`) | Lưu **Trạng thái phê duyệt & Lời phê chính thức** lên SQL Server để in ra PDF |
| **`POST`** | `/api/v1/classroom/batch-scan` | Giảng viên (`403`) | **Chấm bài cả lớp (`.ZIP` / Multi-file)** kèm phát hiện **Trùng lặp chéo $\ge 75\%$** |
| **`GET/DEL`** | `/api/v1/classroom/batches` • `/batches/{id}` • `/batches/{id}/export` | Giảng viên (`403`) | Quản lý đợt chấm lớp `.ZIP` độc lập & **Xuất Bảng Điểm `.XLSX` (3 sheet) / `.CSV` (UTF-8 BOM)** |
| **`POST/GET/DEL`** | `/api/v1/courses` • `/courses/join` • `/courses/{id}` | SV / GV (RBAC) | Tạo lớp học phần sinh mã mời, tham gia lớp, xem danh sách lớp, đợt bài tập & sĩ số |
| **`POST/GET/PATCH/DEL`** | `/api/v1/courses/{id}/assignments` • `/assignments/{id}` • `/open-for-submit` | SV / GV (RBAC) | Mở/đóng đợt nộp, ẩn/hiện `% AI` với SV, lấy danh sách đợt đang mở để nộp thẳng từ Tự kiểm tra |
| **`POST/GET/PATCH`** | `/api/v1/assignments/{id}/submit` • `/import-zip` • `/export` | SV / GV (RBAC) | SV nộp tệp/văn bản/`source_scan_id` (`v1→v2`); GV nhập `.ZIP` vào đợt nộp & xuất Excel 4 sheet / CSV / ZIP tệp gốc |
| **`GET/PATCH`** | `/api/v1/submissions/{id}/download` • `/diff-previous` • `/review` | SV / GV (RBAC) | Tải tệp gốc, so sánh thay đổi `v1→v2`, phê duyệt + điểm + lời phê đồng bộ 2 chiều sang PDF QR |
| **`GET`** | `/api/v1/notifications/summary` | Đã đăng nhập (`401`) | Tổng hợp **Unread Badge** & danh sách bài tập chưa nộp / cần sửa `v2` / bài nộp mới chờ duyệt |

---

## Bộ Biểu Đồ Khoa Học 300 DPI (`docs/reports/figures/`)

### Biểu đồ thế hệ v4 mới nhất (trích trực tiếp từ JSON/CSV kiểm định FP16 & codebase thật)
1. `v4_11_gates_comparison.png` — Đối chiếu toàn bộ **11/11 cổng kiểm định** (v3 Baseline vs v4 Hybrid FP16 trên 10.602 đầu vào, gồm Qwen2.5 & Phi-3.5 S1/S2).
2. `v4_ablation_and_fpr.png` — Phân tích **Ablation** (mô hình đơn lẻ vs Hybrid v4) và kiểm soát tỷ lệ báo oan **FPR** (EN 1,67%, VI 3,02%, TOEFL 6,35%).
3. `v4_domain_unseen_heatmap.png` — Bản đồ nhiệt (Heatmap) độ bền vững theo **7 miền chính EN & 13 thể loại VI** trên tập gốc và Unseen LLM S2.
4. `v4_runtime_vram_latency.png` — Đo đạc thực tế **VRAM FP16** (đỉnh toàn GPU 1,80 GB ≤ 2,50 GB) và độ trễ suy luận trên RTX 3050 Laptop.
5. `v4_system_architecture.png` — Sơ đồ kiến trúc tổng thể đa nền tảng (53 REST endpoints, Classroom Drive + Chấm `.ZIP` & lõi AI Hybrid v4).
6. `v4_database_erd.png` — Lược đồ thực thể liên kết (ERD) **8 bảng chuẩn hóa** trên Microsoft SQL Server 2022 (`VeriTextAI`).

---

## Hồ Sơ Bảo Vệ, Slide Thuyết Trình & Hướng Dẫn Sử Dụng (`docs/`)

- **Hướng dẫn cài đặt & sử dụng toàn hệ thống:** [`docs/HUONG_DAN_SU_DUNG.md`](docs/HUONG_DAN_SU_DUNG.md) (kèm bản Word in ấn cục bộ `docs/Huong_Dan_Su_Dung_VeriText_AI_v4.docx`).
- **Bộ mẫu Demo v4 & Cẩm nang Phản biện (15 câu hỏi):** [`docs/KICH_BAN_DEMO_VA_PHAN_BIEN_V4.md`](docs/KICH_BAN_DEMO_VA_PHAN_BIEN_V4.md) và thư mục [`docs/demo_samples/`](docs/demo_samples/) (`8` tệp mẫu EN/VI/Anti-Bypass/OCR + `Lop_K16_TieuLuan_Demo_v4.zip` đã kiểm chứng với v4).
- **Hệ thống Sơ đồ Kỹ thuật Mermaid & Quyển Báo cáo v4:** [`docs/SO_DO_KY_THUAT_V4.md`](docs/SO_DO_KY_THUAT_V4.md), bản Word chuẩn HUTECH [`docs/Bao_Cao_Do_An_VeriText_AI_v4.docx`](docs/Bao_Cao_Do_An_VeriText_AI_v4.docx) và bản PDF nộp chính thức [`docs/BaoCaoDoAn_Nhom14.pdf`](docs/BaoCaoDoAn_Nhom14.pdf).
- **Bộ 12 Slide Bảo vệ v4 (Canva + `.pptx` dự phòng) & Cẩm nang bàn giao 2027:** [`docs/Slide_Bao_Ve_VeriText_AI_v4.pptx`](docs/Slide_Bao_Ve_VeriText_AI_v4.pptx), kịch bản lời nói [`docs/DAN_Y_SLIDE_VA_LOI_NOI_V4.md`](docs/DAN_Y_SLIDE_VA_LOI_NOI_V4.md) và [`docs/HANDOFF_2027.md`](docs/HANDOFF_2027.md).

### Biểu đồ lưu trữ các đợt nền tảng (v1–v3)
1. `roc_curves_comparison.png` — Đường cong ROC & AUC đối sánh các mô hình và chiến lược Ensemble.
2. `confusion_matrix_weighted_ensemble.png` — Ma trận nhầm lẫn chi tiết của mô hình kết hợp.
3. `confusion_matrices_all_models.png` — Lưới đối sánh 6 ma trận nhầm lẫn cạnh nhau.
4. `metrics_comparison_bar.png` — Biểu đồ cột so sánh 4 thang đo (Accuracy, Precision, Recall, F1).
5. `ensemble_weights_distribution.png` — Trực quan hóa đóng góp trọng số các mô hình thành phần.
6. `toefl_domain_shift_comparison.png` — Phân tích hiện tượng Dịch chuyển miền (Domain Shift) trên tập TOEFL.
7. `vietnamese_5k_vs_8k_genre_comparison.png` — Đối sánh bước nhảy vọt đa thể loại của tuyến Tiếng Việt Pre-2022.
8. `vietnamese_8k_confusion_and_roc.png` — Ma trận nhầm lẫn & đường cong ROC-AUC tuyến Tiếng Việt Pre-2022.
9. `length_sensitivity_analysis.png` — Phân tích độ nhạy theo độ dài văn bản (Short / Medium / Long) song ngữ Việt - Anh.
