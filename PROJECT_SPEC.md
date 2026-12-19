# ĐẶC TẢ KIẾN TRÚC & LỘ TRÌNH: NÂNG CẤP PHÂN HỆ LỚP HỌC & KHO NỘP BÀI TRỰC TUYẾN (VERITEXT AI CLASSROOM DRIVE)

> Đặc tả kỹ thuật cho **Phương án A** (Giữ nguyên **Microsoft SQL Server 2022** + Tách tầng **File Storage kiểu Google Drive** + Luồng nộp bài & chấm bài khép kín **Sinh viên ↔ Giảng viên** giống Google Classroom), đảm bảo **0% ảnh hưởng tới 8 mô hình AI v4** và **giữ nguyên 100% bộ kiểm thử 38/38 unittest hiện có**.

---

## 1. Tổng Quan & Giá Trị Thực Tiễn
- **Vấn đề giải quyết:** Trước nâng cấp, tài khoản Sinh viên (tự quét bài lẻ) và tài khoản Giảng viên (tự gom `.ZIP` chấm lớp) hoạt động rời rạc, chưa nối thành một vòng khép kín thực tế.
- **Giải pháp (Kiến trúc Hybrid Storage kiểu Google Classroom / Drive):**
  - **Tầng lưu trữ tệp vật lý (`backend/storage/submissions/course_<id>/assign_<id>/`):** Lưu nguyên bản tệp bài nộp (`.DOCX`, `.PDF`, `.TXT`, ảnh scan) kèm mã băm `SHA-256`, tránh phình CSDL — hỗ trợ tải file gốc bất kỳ lúc nào và tải gọn toàn bộ bài nộp 1 đợt ra `.ZIP`.
  - **Tầng Metadata & Nghiệp vụ (`Microsoft SQL Server 2022 — VeriTextAI`):** Bổ sung 4 bảng chuẩn hóa (`courses`, `course_enrollments`, `assignments`, `assignment_submissions`) liên kết trực tiếp với bảng `users` và `detection_history` sẵn có.
  - **Tự động khớp lõi AI v4:** Ngay khi Sinh viên tải file nộp bài, lõi AI v4 tự chạy Anti-Bypass + chấm `% AI` + tô màu câu XAI; Giảng viên mở đợt bài là thấy ngay toàn bộ bài đã nộp, xem cặp sao chép chéo, tải file gốc, ghi điểm/lời phê -> **Sinh viên thấy ngay phản hồi và nộp lại bản v2** (nếu được yêu cầu sửa).
- **Nguyên tắc giao diện "Dễ thao tác nhất" (`clean-product-ui`):**
  - Giữ đúng **3 tab chính** trên thanh điều hướng Web Workspace (đổi tên tab `Chấm Bài Lớp Học` thành **`Lớp Học & Nộp Bài`**), không làm rối thanh menu.
  - **Sinh viên:** Nhập mã lớp 1 ô -> Bấm vào bài tập -> Kéo thả file bấm **Nộp bài** -> Xem ngay trạng thái & lời phê của Giảng viên (3 bước tối đa).
  - **Giảng viên:** 2 tab con gọn ngay đầu trang: **(1) Lớp Học & Thu Bài Trực Tuyến** (mặc định) và **(2) Chấm Nhanh Tệp .ZIP (Nhập từ LMS)**. Mọi màn hình đều có khung lưu ý *"Kết quả AI chỉ mang tính tham khảo"*.

---

## 2. Lược Đồ Cơ Sở Dữ Liệu Mở Rộng (SQL Server 2022 — `erDiagram`)

> Giữ nguyên 4 bảng cốt lõi hiện có (`users`, `detection_history`, `classroom_batches`, `password_reset_otps`) và mở rộng thêm 4 bảng mới khởi tạo idempotent trong `init_db()` tại `backend/database.py`:

```mermaid
erDiagram
    users ||--o{ courses : "tạo lớp (teacher_id)"
    users ||--o{ course_enrollments : "tham gia (student_id)"
    courses ||--o{ course_enrollments : "danh sách SV"
    courses ||--o{ assignments : "thư mục đợt nộp bài"
    assignments ||--o{ assignment_submissions : "kho bài nộp"
    users ||--o{ assignment_submissions : "sinh viên nộp"
    detection_history ||--o| assignment_submissions : "kết quả AI v4 (scan_id)"

    courses {
        INT id PK "IDENTITY(1,1)"
        INT teacher_id FK "NOT NULL -> users(id)"
        NVARCHAR course_code "Mã môn/lớp (60)"
        NVARCHAR course_name "Tên lớp học phần (255)"
        NVARCHAR semester "Học kỳ (60)"
        NVARCHAR join_code UK "Mã tham gia 6-8 ký tự (20)"
        NVARCHAR description "Mô tả ngắn (MAX)"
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
        NVARCHAR title "Tên đợt bài tập (255)"
        NVARCHAR instructions "Yêu cầu đề bài (MAX)"
        DATETIME2 due_at "Hạn nộp NULL"
        FLOAT threshold "Ngưỡng chấm mặc định 0.5"
        NVARCHAR strictness_preset "strict|balanced|lenient"
        BIT filter_quotes "DEFAULT 0"
        BIT filter_references "DEFAULT 1"
        BIT allow_student_see_ai "Cho SV xem % AI (DEFAULT 1)"
        BIT allow_resubmit "Cho nộp lại trước hạn (DEFAULT 1)"
        NVARCHAR similarity_report "JSON trùng lặp chéo (MAX)"
        NVARCHAR status "open | closed (20)"
        DATETIME2 created_at "DEFAULT GETDATE()"
    }

    assignment_submissions {
        INT id PK "IDENTITY(1,1)"
        INT assignment_id FK "NOT NULL -> assignments(id) CASCADE"
        INT student_id FK "NOT NULL -> users(id)"
        INT scan_id FK "NULL -> detection_history(id) SET NULL"
        INT version_number "Phiên bản nộp: 1, 2, 3..."
        NVARCHAR original_filename "Tên tệp gốc (255)"
        NVARCHAR stored_rel_path "Đường dẫn trong storage/ (500)"
        BIGINT file_size_bytes "Dung lượng tệp"
        NVARCHAR file_sha256 "Mã băm SHA-256 toàn vẹn (64)"
        NVARCHAR mime_type "Định dạng MIME (120)"
        BIT is_late "Nộp sau hạn (DEFAULT 0)"
        NVARCHAR submission_status "submitted|approved|revise|interview"
        NVARCHAR teacher_grade "Điểm GV nhập tùy chọn (30)"
        NVARCHAR teacher_feedback "Lời phê giảng viên (MAX)"
        NVARCHAR reviewed_by "Tên người duyệt (255)"
        DATETIME2 reviewed_at "DATETIME2 NULL"
        BIT is_latest "Đánh dấu bản nộp mới nhất (1)"
        DATETIME2 submitted_at "DEFAULT GETDATE()"
    }
```

---

## 3. Ma Trận Phân Quyền RBAC & Chống IDOR

| Chức năng / Tài nguyên | Khách (`Guest`) | Sinh viên (`student`) | Giảng viên (`teacher`) |
| :--- | :---: | :---: | :---: |
| Tạo / Sửa / Đóng Lớp học (`courses`) & Đợt bài tập (`assignments`) | `401` | `403 Forbidden` | Toàn quyền trên lớp của mình |
| Tham gia lớp bằng Mã mời (`join_code`) | `401` | Có | Không cần (xem lớp của mình) |
| Xem danh sách Lớp & Đợt bài tập | `401` | Chỉ các lớp đã tham gia | Chỉ các lớp mình phụ trách |
| Nộp bài / Nộp lại bản sửa (`v2`, `v3`) lên Đợt bài tập | `401` | Chỉ vào lớp đã tham gia | — |
| Xem danh sách bài nộp của cả lớp & Quét trùng lặp chéo | `401` | `403 Forbidden` | Toàn quyền trên đợt bài của mình |
| Tải tệp gốc của sinh viên (`download`) | `401` | Chỉ tệp bài của chính mình (`403` bài bạn khác) | Tải từng tệp hoặc tải cả đợt `.ZIP` |
| Chấm điểm, Phê duyệt (`Đạt/Sửa lại/Mời trao đổi`) & Ghi lời phê | `401` | `403 Forbidden` | Có (cập nhật tức thì sang màn hình SV) |
| Xem kết quả `% AI` bài mình đã nộp | `401` | Theo cấu hình `allow_student_see_ai` của GV | Luôn xem đầy đủ |
| Xuất Bảng điểm Excel (`.XLSX`) / CSV của đợt bài tập | `401` | `403 Forbidden` | Có (tô màu rủi ro + chống Formula Injection) |

---

## 4. Chu Trình Trạng Thái Bài Nộp (`stateDiagram-v2`)

```mermaid
stateDiagram-v2
    [*] --> NotSubmitted: Giảng viên mở đợt bài tập
    NotSubmitted --> Submitted: Sinh viên tải tệp nộp bài (v1) + AI v4 tự quét
    Submitted --> Approved: Giảng viên duyệt Đạt (+ điểm/lời phê)
    Submitted --> Revise: Giảng viên yêu cầu sửa lại (+ lời phê)
    Submitted --> Interview: Giảng viên mời trao đổi giải trình
    Revise --> Submitted: Sinh viên nộp bản cập nhật (v2) + đối chiếu giảm % AI
    Interview --> Approved: Xác minh đạt sau trao đổi
    Approved --> [*]
```

---

## 5. Danh Mục REST API Mới (`backend/api.py`) & Bảo Mật Kho Lưu Trữ

### 5.1. An toàn tầng File Storage (`backend/storage_manager.py`)
- Thư mục gốc lưu tệp: `c:\DoAn\backend\storage\submissions\` (đã loại khỏi Git trong `.gitignore` để không đẩy bài nộp nặng lên GitHub).
- Đường dẫn chuẩn hóa chống Path Traversal (`../`), đổi tên tệp lưu trữ theo UUID + đuôi tệp hợp lệ (`.docx`, `.doc`, `.pdf`, `.txt`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`), kiểm tra dung lượng `<= 15 MB/tệp`, tính mã băm `SHA-256`.

### 5.2. Nhóm REST API Lớp Học & Kho Nộp Bài
- **Quản lý Lớp học:**
  - `POST /api/v1/courses` (`teacher`): Tạo lớp mới, tự sinh `join_code` duy nhất (ví dụ `VT-23D5`).
  - `GET /api/v1/courses` (`student` | `teacher`): Trả danh sách lớp phụ trách (GV) hoặc lớp đã tham gia (SV) kèm số đợt bài & số bài đã nộp.
  - `POST /api/v1/courses/join` (`student`): Nhập `join_code` tham gia lớp ngay lập tức.
  - `GET /api/v1/courses/{course_id}` (`student` | `teacher`): Chi tiết lớp + danh sách Đợt bài tập + danh sách thành viên (GV).
  - `DELETE /api/v1/courses/{course_id}` (`teacher`): Xóa hoặc lưu trữ lớp học.
- **Quản lý Đợt bài tập (Thư mục thu bài kiểu Drive):**
  - `POST /api/v1/courses/{course_id}/assignments` (`teacher`): Tạo đợt bài tập mới (tên, yêu cầu, hạn nộp, ngưỡng AI, bật/tắt `allow_student_see_ai`).
  - `GET /api/v1/assignments/{assignment_id}` (`student` | `teacher`): Chi tiết đợt bài tập (GV nhận toàn bộ bảng bài nộp mới nhất của cả lớp + cặp trùng lặp chéo; SV nhận bài nộp các phiên bản của mình + lời phê GV).
  - `PATCH /api/v1/assignments/{assignment_id}` (`teacher`): Đóng/mở đợt nộp, đổi hạn nộp hoặc bật/tắt quyền xem `% AI`.
  - `DELETE /api/v1/assignments/{assignment_id}` (`teacher`): Xóa đợt bài tập và dọn sạch tệp vật lý liên quan.
- **Nộp bài, Nhập `.ZIP`, Chấm duyệt, Tải tệp gốc, Thông báo & Xuất Excel:**
  - `GET /api/v1/assignments/open-for-submit` (`student`): Lấy danh sách đợt bài đang mở để chuyển nộp thẳng từ kết quả Tự kiểm tra.
  - `GET /api/v1/notifications/summary` (`student` | `teacher`): Tổng hợp Unread Badge và danh sách mục cần xử lý mới nhất.
  - `POST /api/v1/assignments/{assignment_id}/submit` (`student`): Nộp bài (tải tệp, dán văn bản hoặc `source_scan_id` từ Tự kiểm tra) -> lưu file gốc vào `storage/`, tự chạy Anti-Bypass + OCR + AI v4 -> lưu `detection_history` & `assignment_submissions` (`version_number` tự tăng) -> tự cập nhật ma trận trùng lặp chéo của đợt bài.
  - `POST /api/v1/assignments/{assignment_id}/import-zip` (`teacher`): Nhập trực tiếp tệp `.ZIP`/nhiều tệp (Moodle/Email) vào đúng đợt nộp (tự khớp MSSV/tên hoặc tạo hồ sơ sinh viên nhập khẩu & ghi danh vào lớp).
  - `GET /api/v1/submissions/{submission_id}/diff-previous` (`student` sở hữu khi không ẩn AI | `teacher` phụ trách): Đối chiếu chi tiết sự thay đổi & mức giảm `% AI` giữa hai phiên bản liên tiếp (`v1 → v2`).
  - `PATCH /api/v1/submissions/{submission_id}/review` (`teacher`): Lưu trạng thái (`approved | revise | interview`), điểm số tùy chọn và lời phê giảng viên (đồng bộ 2 chiều nguyên tử với `detection_history` và PDF QR).
  - `GET /api/v1/submissions/{submission_id}/download` (`student` sở hữu | `teacher` phụ trách): Tải về đúng tệp `.DOCX`/`.PDF` gốc sinh viên đã nộp.
  - `GET /api/v1/assignments/{assignment_id}/export?format=xlsx|csv|zip` (`teacher`): Xuất Bảng điểm Excel (`.XLSX` 4 sheet tô màu rủi ro) / `.CSV` UTF-8 BOM / tải trọn bộ tệp gốc cả lớp thành 1 file `.ZIP` kiểu Google Drive.

---

## 6. Lộ Trình Triển Khai 3 Đợt Gọn & An Toàn (Vertical Slices)

- [x] **Đợt 1 — Tầng CSDL SQL Server + Kho File Storage + Toàn bộ REST API & Kiểm thử RBAC:**
  - Thêm `backend/storage_manager.py`, mở rộng `init_db()` thêm 4 bảng mới (`courses`, `course_enrollments`, `assignments`, `assignment_submissions`) trong `backend/database.py` + `backend/classroom_db.py`, kèm seed idempotent lớp mẫu `23DTHD5` (mã mời `VT-23D5`) và 2 đợt bài tập sẵn sàng demo.
  - Bổ sung 14 REST API `/api/v1/courses`, `/api/v1/assignments`, `/api/v1/submissions` (kèm đối chiếu tự động `v1 → v2`, xuất Excel 4 sheet, CSV UTF-8 BOM & tải `.ZIP` tệp gốc) vào `backend/api.py` & `backend/batch_processor.py`.
  - Viết bộ test mới `backend/test_classroom_drive.py` kiểm chứng toàn bộ luồng Sinh viên nộp -> Giảng viên chấm -> Đồng bộ PDF QR -> Tải file gốc -> Chống IDOR/RBAC `401/403` -> Chạy xanh **40/40 PASS** cùng `38/38` test cũ.
- [x] **Đợt 2 — Giao Diện Web Workspace "Dễ Thao Tác Nhất" (`frontend/web/`):**
  - Nâng cấp tab **`Lớp Học & Nộp Bài`** với 2 góc nhìn tách bạch siêu trực quan:
    - **Giao diện Sinh viên:** Ô nhập Mã lớp 1 chạm -> Thẻ lớp -> Thẻ đợt bài tập -> Khung kéo thả nộp bài kiểu Drive -> Hiện rõ trạng thái duyệt, lời phê GV, đối chiếu `v1 → v2`, nút tải lại bài gốc, Biên bản PDF QR và nút nộp bản sửa `v2`.
    - **Giao diện Giảng viên:** Tab con 1 (*Lớp Học & Thu Bài Trực Tuyến*: Tạo lớp + nút Copy mã lớp, Tạo đợt bài, Bảng bài nộp có nút Xem XAI / Tải file gốc / So sánh `v1→v2` / Duyệt nhanh / Xuất Excel 4 sheet / Tải toàn bộ `.ZIP`) và Tab con 2 (*Chấm nhanh tệp .ZIP từ LMS* giữ nguyên 100%).
  - Đã kiểm duyệt trực quan trên trình duyệt (1440×900 & 1280×800, Sáng/Tối, `0px` tràn ngang, `0` lỗi console, `0` emoji 3D).
- [x] **Đợt 3 — Đồng Bộ Mobile App (`frontend/mobile/`) & Cập Nhật Tài Liệu Bảo Vệ:**
  - Thêm màn hình **Lớp học & Nộp bài** (`app/courses.tsx`, `app/assignment/[id].tsx`, `src/api/courses.ts`) trên Mobile App (Sinh viên nhập mã lớp, chọn tệp `.DOCX/.PDF/.TXT` nộp thẳng vào đợt bài tập, xem lời phê GV; Giảng viên xem KPI, trùng lặp chéo và duyệt nhanh ngay trên điện thoại).
  - Đã kiểm thử `npx tsc --noEmit` (`0` lỗi TypeScript Strict) + `13/13` unit test Mobile PASS + đồng bộ tài liệu hướng dẫn & `README.md` lên `origin/main`.
