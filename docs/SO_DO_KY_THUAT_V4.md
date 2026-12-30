# Hệ Thống Sơ Đồ Kỹ Thuật Từ Codebase Thực Tế — VeriText AI v4

> Trích xuất trực tiếp từ mã nguồn thực tế của hệ thống: `backend/database.py`, `backend/classroom_db.py`, `backend/storage_manager.py`, `backend/api.py`, `backend/auth.py`, `backend/inference.py`, `backend/hybrid_runtime.py`, `backend/vi_blend.py`, `backend/text_forensics.py`, `backend/ocr_engine.py`, `backend/batch_processor.py`, `backend/pdf_report.py` và 4 tầng giao diện trong `frontend/`. Tất cả sơ đồ đều tuân thủ chuẩn cú pháp Mermaid để nhúng trực tiếp vào báo cáo, slide hoặc GitHub.

---

## 1. Sơ Đồ Kiến Trúc Tổng Thể Đa Nền Tảng (System Architecture)

```mermaid
flowchart TB
    subgraph ClientLayer["Tầng Giao Diện Đa Nền Tảng (4 Thin Clients)"]
        SC["Trang Showcase Editorial (/)\nReact 19 + Vite + Tailwind v4 + GSAP + Lenis"]
        WEB["Web Workspace SPA (/workspace)\nHTML5 + CSS3 + Vanilla JS (Classroom Drive + Badge)"]
        EXT["Chrome Extension v3.2\nManifest V3 + Service Worker Relay"]
        MOB["Mobile App Android / iOS\nReact Native + Expo SDK 58 (TS · 5 Tab)"]
    end

    subgraph ApiLayer["Tầng API Gateway & Bảo Mật (FastAPI — backend/api.py)"]
        AUTH["Xác Thực & Phân Quyền (backend/auth.py)\nJWT Bearer + Bcrypt + OTP HMAC-SHA256 + Google OAuth 2.0\nRBAC (Khách / Sinh viên / Giảng viên) + Chống rò rỉ ẩn AI"]
        ROUTER["56 REST API Routes (55 Handlers) + Selective GZip\n/presets, /detect*, /compare, /history*, /auth/google*,\n/courses*, /assignments*, /submissions*, /notifications/summary, /report/pdf, /verify"]
    end

    subgraph CoreLayer["Tầng Nghiệp Vụ & Lõi AI Song Ngữ v4"]
        FOR["Pháp Y Văn Bản (backend/text_forensics.py)\nAnti-Bypass (Zero-Width / Homoglyph) · 8 Thể loại AI (30%–70%)\nCảnh báo văn bản ngắn (< 35 từ) & trộn song ngữ, XAI, Compare"]
        OCR["OCR Ngoại Tuyến (backend/ocr_engine.py)\nEasyOCR CPU (<= 4GB VRAM) + PyMuPDF"]
        AI["Hybrid AI Runtime v4 + BoundedInferenceCache\n6 PLM + 2 Causal LM Zero-Shot · LRU Cache (< 12 ms)\nSwap CPU <-> GPU FP16 dưới khóa _DEVICE_LOCK\nĐỉnh VRAM RTX 3050: 1,80 GB"]
        BATCH["Classroom Drive & Chấm Lớp\nclassroom_db.py + storage_manager.py (v1->v2, Import .ZIP)\nbatch_processor.py (Excel 3-4 sheet + Similarity >= 75%)\npdf_report.py (Biên bản PDF + QR HMAC-SHA256)"]
    end

    subgraph StorageLayer["Tầng Lưu Trữ & Trọng Số"]
        SQL[("Microsoft SQL Server 2022\nCSDL: VeriTextAI (8 bảng · 25 chỉ mục nóng)\nusers, detection_history, classroom_batches, password_reset_otps,\ncourses, course_enrollments, assignments, assignment_submissions")]
        DISK[("Hybrid File Storage\nbackend/storage/submissions/\nLưu tệp bài nộp gốc + SHA-256")]
        CKPT[("Kho Trọng Số Sản Xuất v4\nbackend/output/ (27 artifacts)\nKhóa toàn vẹn SHA-256")]
    end

    SC --> ROUTER
    WEB --> ROUTER
    EXT --> ROUTER
    MOB --> ROUTER

    ROUTER --> AUTH
    AUTH --> SQL
    ROUTER --> OCR
    OCR --> FOR
    ROUTER --> FOR
    FOR --> AI
    AI --> CKPT
    ROUTER --> BATCH
    BATCH --> FOR
    BATCH --> AI
    BATCH --> SQL
    BATCH --> DISK
    ROUTER --> SQL
```

---

## 2. Sơ Đồ Luồng Xử Lý Lõi AI Song Ngữ Hybrid Ensemble v4 (8 Mô Hình)

```mermaid
flowchart LR
    IN["Văn bản đầu vào\n(Text / DOCX / PDF / Ảnh OCR)"] --> CLEAN["Anti-Bypass & Lọc học thuật\ndetect_bypass_attempts\napply_academic_filters"]
    CLEAN --> LANG{"Định tuyến ngôn ngữ\ndetect_language"}

    LANG -->|"Tiếng Anh (en)"| EN_PLM["3 PLM Sliding-Window (680 từ, gối 80)\nBERT-base (512, T=0.9866)\nRoBERTa-base (512, T=1.1619)\nLongformer (1024, T=1.1750)"]
    LANG -->|"Tiếng Anh (en)"| EN_ZS["Causal LM: gpt2\n21 đặc trưng Zero-Shot & XAI\n(Curvature, LL, Log-Rank, Entropy,\nBurstiness, MATTR)"]
    EN_PLM --> EN_META["EN Hybrid Stacking (31 đặc trưng)\nHistGradientBoosting hiệu chuẩn\nÁnh xạ ngưỡng 0,66 -> 0,50"]
    EN_ZS --> EN_META

    LANG -->|"Tiếng Việt (vi)"| VI_PLM["3 PLM Sliding-Window\nPhoBERT v4.4 (PyVi, 256, T=1.1382)\nPhoBERT Anchor (PyVi, 256, T=1.2869)\nXLM-RoBERTa (512, T=0.9687)"]
    LANG -->|"Tiếng Việt (vi)"| VI_ZS["Causal LM: NlpHUST/gpt2-vietnamese\n21 đặc trưng Zero-Shot & XAI\n+ Đặc trưng từ vựng/nhịp câu Train\n+ Nhánh thống kê phân phối"]
    VI_PLM --> VI_META["VietnameseBlend (114 đặc trưng)\n25% specialists + 75% v4.6 (nhánh gốc)\nNhánh viết lại v4.6 + cổng bất thường 0,47\nHiệu chuẩn từng đoạn -> Ngưỡng API 0,50"]
    VI_ZS --> VI_META

    EN_META --> OUT["Kết quả chuẩn hóa JSON\nXác suất AI/Human, Confidence,\nXAI từng câu, Model Breakdown"]
    VI_META --> OUT
```

---

## 3. Lược Đồ Thực Thể Liên Kết — CSDL Microsoft SQL Server 2022 (`erDiagram`)

> Khớp 100% tên bảng, cột, khóa chính (`PK`), khóa ngoại (`FK`) và kiểu dữ liệu được khai báo trong `init_db()` tại `backend/database.py`.

```mermaid
erDiagram
    users ||--o{ detection_history : "sở hữu (ON DELETE SET NULL)"
    users ||--o{ classroom_batches : "tạo lô chấm (teacher_id, CASCADE)"
    users ||--o{ password_reset_otps : "nhận mã OTP (CASCADE)"
    users ||--o{ courses : "phụ trách (teacher_id)"
    users ||--o{ course_enrollments : "ghi danh (student_id)"
    users ||--o{ assignments : "mở đợt nộp (teacher_id)"
    users ||--o{ assignment_submissions : "nộp bài (student_id)"
    classroom_batches ||--o{ detection_history : "gắn lô bài (batch_id)"
    courses ||--o{ course_enrollments : "gồm thành viên (CASCADE)"
    courses ||--o{ assignments : "chứa đợt bài (CASCADE)"
    assignments ||--o{ assignment_submissions : "thu bài nộp (CASCADE)"
    detection_history ||--o{ assignment_submissions : "kết quả AI (scan_id, SET NULL)"

    users {
        INT id PK "IDENTITY(1,1)"
        NVARCHAR email UK "NOT NULL UNIQUE (255)"
        NVARCHAR password_hash "Bcrypt hash (255)"
        NVARCHAR full_name "NOT NULL (255)"
        NVARCHAR role "student | teacher (50)"
        NVARCHAR auth_provider "local | google (30)"
        NVARCHAR google_id "NULL (255)"
        NVARCHAR avatar_url "NVARCHAR(MAX) NULL"
        BIT is_active "DEFAULT 1"
        DATETIME2 last_login "NULL"
        NVARCHAR school_name "NULL (255)"
        NVARCHAR department_name "NULL (255)"
        NVARCHAR academic_code "MSSV/MSGV (60)"
        NVARCHAR class_name "NULL (120)"
        NVARCHAR managed_classes "JSON lớp quản lý (MAX)"
        NVARCHAR default_preset "8 thể loại AI (strict..lenient)"
        NVARCHAR preferences "JSON cấu hình cá nhân"
        DATETIME2 created_at "DEFAULT GETDATE()"
    }

    detection_history {
        INT id PK "IDENTITY(1,1)"
        INT user_id FK "NULL -> users(id)"
        INT batch_id FK "NULL -> classroom_batches(id)"
        NVARCHAR title "NULL (255)"
        NVARCHAR text_snippet "NOT NULL (MAX)"
        NVARCHAR full_text "NULL (MAX)"
        NVARCHAR language "en | vi (10)"
        NVARCHAR label "AI-generated | Human-written"
        FLOAT ai_probability "NOT NULL"
        FLOAT human_probability "NOT NULL"
        NVARCHAR confidence "NVARCHAR(100)"
        INT word_count "NOT NULL"
        INT char_count "NOT NULL"
        INT sentence_count "NOT NULL"
        NVARCHAR model_breakdown "JSON điểm từng mô hình"
        NVARCHAR sentences_data "JSON kết quả từng câu"
        FLOAT perplexity_score "NULL"
        FLOAT burstiness_score "NULL"
        BIT has_bypass_warning "DEFAULT 0"
        NVARCHAR bypass_details "JSON chi tiết lách luật"
        NVARCHAR authorship_tier "Phân tầng tác giả (60)"
        NVARCHAR xai_metrics "JSON chỉ số XAI (MAX)"
        NVARCHAR student_label "Nhãn sinh viên từ tên tệp"
        NVARCHAR risk_level "safe | moderate | high"
        NVARCHAR class_code "Mã lớp học (60)"
        NVARCHAR review_status "approved | revise | interview"
        NVARCHAR teacher_note "Nhận xét giảng viên"
        NVARCHAR reviewed_by "Tên người duyệt"
        NVARCHAR reviewed_by_org "Đơn vị duyệt"
        DATETIME2 reviewed_at "NULL"
        BIT is_pinned "DEFAULT 0"
        FLOAT inference_time_ms "NOT NULL"
        DATETIME2 created_at "DEFAULT GETDATE()"
    }

    classroom_batches {
        INT id PK "IDENTITY(1,1)"
        INT teacher_id FK "NOT NULL -> users(id)"
        NVARCHAR batch_name "NOT NULL (255)"
        NVARCHAR class_code "NULL (60)"
        INT total_files "DEFAULT 0"
        INT high_risk_count "DEFAULT 0"
        INT moderate_risk_count "DEFAULT 0"
        INT safe_count "DEFAULT 0"
        INT bypass_count "DEFAULT 0"
        FLOAT avg_ai_probability "DEFAULT 0.0"
        NVARCHAR similarity_report "JSON cặp sao chép chéo"
        DATETIME2 created_at "DEFAULT GETDATE()"
    }

    password_reset_otps {
        INT id PK "IDENTITY(1,1)"
        INT user_id FK "NOT NULL -> users(id)"
        NVARCHAR email "NOT NULL (255)"
        NVARCHAR otp_hash "HMAC-SHA256 hex (64)"
        INT attempts "DEFAULT 0"
        BIT is_used "DEFAULT 0"
        DATETIME2 expires_at "NOT NULL"
        DATETIME2 created_at "DEFAULT GETDATE()"
    }

    courses {
        INT id PK "IDENTITY(1,1)"
        INT teacher_id FK "NOT NULL -> users(id)"
        NVARCHAR course_code "NOT NULL (60)"
        NVARCHAR course_name "NOT NULL (255)"
        NVARCHAR semester "NVARCHAR(60)"
        NVARCHAR join_code UK "UNIQUE (20)"
        NVARCHAR description "NVARCHAR(MAX)"
        BIT is_archived "DEFAULT 0"
        DATETIME2 created_at "DEFAULT GETDATE()"
    }

    course_enrollments {
        INT id PK "IDENTITY(1,1)"
        INT course_id FK "NOT NULL -> courses(id) CASCADE"
        INT student_id FK "NOT NULL -> users(id)"
        DATETIME2 enrolled_at "DEFAULT GETDATE()"
    }

    assignments {
        INT id PK "IDENTITY(1,1)"
        INT course_id FK "NOT NULL -> courses(id) CASCADE"
        INT teacher_id FK "NOT NULL -> users(id)"
        NVARCHAR title "NOT NULL (255)"
        NVARCHAR instructions "NVARCHAR(MAX)"
        DATETIME2 due_at "DATETIME2 NULL"
        FLOAT threshold "DEFAULT 0.5"
        NVARCHAR strictness_preset "8 thể loại AI (strict..lenient)"
        BIT filter_quotes "DEFAULT 0"
        BIT filter_references "DEFAULT 1"
        BIT allow_student_see_ai "DEFAULT 1"
        BIT allow_resubmit "DEFAULT 1"
        NVARCHAR similarity_report "JSON trùng lặp chéo"
        NVARCHAR status "open | closed"
        DATETIME2 created_at "DEFAULT GETDATE()"
    }

    assignment_submissions {
        INT id PK "IDENTITY(1,1)"
        INT assignment_id FK "NOT NULL -> assignments(id) CASCADE"
        INT student_id FK "NOT NULL -> users(id)"
        INT scan_id FK "NULL -> detection_history(id) SET NULL"
        INT version_number "DEFAULT 1"
        NVARCHAR original_filename "NOT NULL (255)"
        NVARCHAR stored_rel_path "NOT NULL (500)"
        BIGINT file_size_bytes "DEFAULT 0"
        NVARCHAR file_sha256 "SHA-256 hex (64)"
        NVARCHAR mime_type "NVARCHAR(120)"
        BIT is_late "DEFAULT 0"
        NVARCHAR submission_status "submitted|approved|revise|interview"
        NVARCHAR teacher_grade "NVARCHAR(30)"
        NVARCHAR teacher_feedback "NVARCHAR(MAX)"
        NVARCHAR reviewed_by "NVARCHAR(255)"
        DATETIME2 reviewed_at "DATETIME2 NULL"
        BIT is_latest "DEFAULT 1"
        DATETIME2 submitted_at "DEFAULT GETDATE()"
    }
```

---

## 4. Các Sơ Đồ Tuần Tự Luồng Nghiệp Vụ Trọng Tâm (`sequenceDiagram`)

### 4.1. Luồng Thẩm Định Văn Bản / Tệp OCR & Lưu Lịch Sử Có Bảo Mật JWT

```mermaid
sequenceDiagram
    autonumber
    actor User as Người dùng (Web / Mobile / Extension)
    participant API as FastAPI (backend/api.py)
    participant Auth as Auth & RBAC (auth.py)
    participant OCR as OCR & Forensics (ocr_engine / text_forensics)
    participant AI as HybridRuntime v4 (CUDA FP16)
    participant DB as SQL Server (VeriTextAI)

    User->>API: POST /api/v1/detect/web hoặc /detect/upload (+ Bearer JWT tùy chọn)
    API->>Auth: Giải mã JWT & kiểm tra tài khoản active
    Auth-->>API: User (teacher/student) hoặc Guest (None)
    alt Tệp ảnh PNG/JPG hoặc PDF scan
        API->>OCR: ocr_image_bytes / ocr_pdf_bytes (EasyOCR CPU)
        OCR-->>API: Văn bản thô đã trích xuất
    end
    API->>OCR: detect_bypass_attempts & apply_academic_filters
    OCR-->>API: sanitized_text + cảnh báo Zero-Width / Homoglyph
    API->>AI: predict() + predict_sentences() dưới khóa _DEVICE_LOCK
    Note over AI: Nạp tuần tự từng mô hình CPU -> GPU FP16 (đỉnh 1,80 GB VRAM)
    AI-->>API: ai_probability, model_breakdown, sentences_data, XAI metrics
    alt Đã đăng nhập (student hoặc teacher)
        API->>DB: INSERT INTO detection_history (...)
        DB-->>API: scan_id
    else Chế độ Khách (Guest)
        Note over API: Không ghi CSDL, trả trực tiếp kết quả quét nhanh
    end
    API-->>User: JSON 200 OK (điểm AI, Highlight từng câu, XAI, cảnh báo Anti-Bypass)
```

### 4.2. Luồng Chấm Hàng Loạt Lớp Học `.ZIP` & Kiểm Tra Sao Chép Chéo (Chỉ Giảng Viên)

```mermaid
sequenceDiagram
    autonumber
    actor GV as Giảng viên (teacher)
    participant API as FastAPI (/api/v1/classroom/batch-scan)
    participant RBAC as require_role(["teacher"])
    participant BP as batch_processor.py
    participant AI as HybridRuntime v4
    participant DB as SQL Server (VeriTextAI)

    GV->>API: POST /api/v1/classroom/batch-scan (file .ZIP + Bearer JWT)
    API->>RBAC: Kiểm tra JWT & role == "teacher"
    alt Không phải giảng viên (student / Guest)
        RBAC-->>GV: HTTP 401 / 403 Forbidden
    end
    API->>BP: extract_files_from_uploads()
    Note over BP: Kiểm tra Zip Slip (_is_safe_zip_member), giới hạn 100 tệp / 100 MB
    BP-->>API: Danh sách tài liệu hợp lệ (DOCX, PDF, TXT, ảnh OCR)
    loop Từng bài nộp của sinh viên
        API->>AI: Anti-Bypass + predict() -> classify_risk_level()
        AI-->>API: Điểm AI, mức rủi ro (safe/moderate/high), cảnh báo Bypass
    end
    API->>BP: detect_cross_student_similarity(docs)
    BP-->>API: Danh sách cặp bài trùng lặp bất thường (similarity_report)
    API->>DB: INSERT classroom_batches + INSERT detection_history (gắn batch_id)
    DB-->>API: batch_id
    API-->>GV: JSON bảng tổng hợp lớp học
    GV->>API: GET /api/v1/classroom/batches/{batch_id}/export?format=xlsx
    API->>BP: generate_batch_excel_bytes() (+ chống CSV Formula Injection)
    BP-->>GV: Tệp .XLSX tô màu rủi ro sẵn sàng tải xuống
```

### 4.3. Luồng Xuất Biên Bản PDF Ký Số QR & Kiểm Chứng Chống Làm Giả

```mermaid
sequenceDiagram
    autonumber
    actor User as Sinh viên / Giảng viên / Hội đồng
    participant API as FastAPI (backend/api.py)
    participant Auth as auth.py (HMAC-SHA256)
    participant PDF as pdf_report.py (ReportLab + QR)
    participant DB as SQL Server (detection_history)

    User->>API: GET /api/v1/report/pdf/{scan_id} (+ Bearer JWT)
    API->>DB: Truy vấn bản ghi & kiểm tra chủ sở hữu (Anti-IDOR)
    DB-->>API: Dữ liệu scan_record đầy đủ
    API->>Auth: compute_audit_code(scan_id, ai_probability, word_count)
    Auth-->>API: Mã xác thực VT-{id}-{HMAC_HEX}
    API->>PDF: generate_pdf_report(scan_data + QR trỏ tới /workspace?verify={code})
    PDF-->>User: Tệp Biên bản Thẩm định PDF (nhúng font Unicode Arial)

    Note over User,DB: Sau đó, bất kỳ ai quét mã QR trên bản in hoặc file PDF:
    User->>API: GET /api/v1/verify/{audit_code} (Công khai, không cần đăng nhập)
    API->>DB: Tra cứu bản ghi gốc theo scan_id trong mã
    API->>Auth: parse_and_verify_audit_code(audit_code, scan_record)
    alt Chữ ký HMAC-SHA256 trùng khớp 100%
        API-->>User: Xác thực HỢP LỆ + đối chiếu điểm AI, thời gian, số từ gốc
    else Bị chỉnh sửa hoặc mã không tồn tại
        API-->>User: Cảnh báo KHÔNG HỢP LỆ / Có dấu hiệu giả mạo
    end
```

---

## 5. Sơ Đồ Phân Rã Chức Năng Theo 3 Vai Trò Người Dùng (`flowchart LR`)

```mermaid
flowchart LR
    SYS["Hệ Thống VeriText AI v4"]

    SYS --> R1["Khách (Chưa đăng nhập)"]
    SYS --> R2["Sinh viên (role = student)"]
    SYS --> R3["Giảng viên (role = teacher)"]

    R1 --> G1["Quét nhanh văn bản & tệp lẻ (DOCX/PDF/TXT/Ảnh OCR)"]
    R1 --> G2["Xem Highlight XAI từng câu & cảnh báo Anti-Bypass"]
    R1 --> G3["Dùng Chrome Extension v3.2 không cần đăng nhập"]
    R1 --> G4["Quét mã QR xác thực công khai Biên bản PDF"]

    R2 --> S1["Toàn bộ quyền của Khách + Lưu lịch sử cá nhân SQL Server"]
    R2 --> S2["Tham gia lớp (VT-23D5), nộp bài v1->v2 hoặc nộp thẳng từ Tự kiểm tra"]
    R2 --> S3["So sánh 2 phiên bản tài liệu (/compare & /diff-previous)"]
    R2 --> S4["Nhận thông báo Badge lời phê GV, tải bài gốc & Xuất PDF QR"]
    R2 --> S5["Cấu hình ngưỡng mặc định, từ điển miễn trừ & Mobile App 5 tab"]

    R3 --> T1["Toàn bộ quyền của Sinh viên"]
    R3 --> T2["Tạo lớp học phần, mở đợt nộp & nhập tệp .ZIP (tối đa 100 bài/đợt)"]
    R3 --> T3["Phát hiện sao chép chéo >= 75% giữa sinh viên trong lớp"]
    R3 --> T4["Xuất bảng điểm lớp học Excel 4 sheet (.XLSX) & tải .ZIP bài gốc"]
    R3 --> T5["Phê duyệt đồng bộ 2 chiều (Đạt/Sửa/Trao đổi), ẩn/hiện % AI & Thông báo Badge"]
```
