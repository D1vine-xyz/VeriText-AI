# Hướng Dẫn Cài Đặt & Sử Dụng Toàn Bộ Hệ Thống — VeriText AI v4

> Tài liệu hướng dẫn chi tiết từng bước cài đặt môi trường, khởi chạy máy chủ, vận hành đầy đủ **4 nền tảng giao diện** (Showcase, Web Workspace, Chrome Extension `v3.2`, Mobile App Android/iOS), xác thực biên bản PDF QR HMAC-SHA256, chạy bộ kiểm thử tự động và xử lý sự cố cho đồ án **VeriText AI v4**.

---

## 1. Yêu Cầu Hệ Thống & Môi Trường

### 1.1. Phần cứng khuyến nghị
- **CPU:** Intel Core i5 / AMD Ryzen 5 trở lên.
- **RAM:** Tối thiểu `8 GB` (khuyến nghị `16 GB` để giữ mượt 8 mô hình v4 trên RAM CPU).
- **GPU (Khuyến nghị):** NVIDIA CUDA GPU `>= 4 GB VRAM` (đã kiểm chứng thực tế trên `NVIDIA GeForce RTX 3050 Laptop GPU 4 GB` với đỉnh VRAM FP16 chỉ `1,80 GB < 2,50 GB`). Máy không có GPU vẫn tự động chạy trên CPU (thời gian phản hồi lâu hơn).
- **Ổ cứng trống:** Tối thiểu `10 GB` (cho môi trường ảo `venv`, 27 tệp trọng số v4 trong `backend/output/` và bộ đệm HuggingFace).

### 1.2. Phần mềm nền tảng
- **Hệ điều hành:** Windows 10/11 (PowerShell 5.1+).
- **Python:** `3.11 – 3.13` (dự án dùng sẵn môi trường ảo tại `c:\DoAn\venv\Scripts\python.exe`, PyTorch `2.14.1+cu126`).
- **Cơ sở dữ liệu:** Microsoft SQL Server 2022 (`localhost`, Windows Authentication `Trusted_Connection=yes`) + **ODBC Driver 17/18 for SQL Server**.
- **Node.js:** `>= 18.x` (chỉ cần khi build lại trang Showcase hoặc chạy Mobile App Expo).
- **Trình duyệt & Di động:** Google Chrome / Edge (cho Chrome Extension `v3.2`), ứng dụng **Expo Go** trên điện thoại Android/iOS (cho Mobile App).

---

## 2. Cài Đặt & Cấu Hình Lần Đầu

### Bước 1: Tạo Cơ sở dữ liệu Microsoft SQL Server 2022
Mở **SQL Server Management Studio (SSMS)** hoặc chạy lệnh `sqlcmd` tạo CSDL trống mang tên `VeriTextAI`:
```sql
CREATE DATABASE VeriTextAI;
```
> Khi máy chủ FastAPI khởi động lần đầu, hàm `init_db()` trong `backend/database.py` sẽ tự động tạo đủ **8 bảng** (`users`, `detection_history`, `classroom_batches`, `password_reset_otps`, `courses`, `course_enrollments`, `assignments`, `assignment_submissions`), tạo các chỉ mục hiệu năng, nạp sẵn 2 tài khoản demo và lớp mẫu `23DTHD5` (mã mời `VT-23D5`).

### Bước 2: Cài đặt thư viện Python (nếu dựng mới từ đầu)
Mở PowerShell tại `c:\DoAn`:
```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
.\venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```
*(Nếu đã sao chép nguyên thư mục `c:\DoAn` có sẵn `venv/` và `backend/output/` gồm 27 tệp trọng số v4 thì bỏ qua bước này.)*

### Bước 3: Cấu hình biến môi trường (`.env`)
Sao chép tệp mẫu [`.env.example`](../.env.example) thành `.env` tại thư mục gốc `c:\DoAn\.env` và tùy chỉnh khi cần:

| Biến môi trường | Giá trị mặc định | Ý nghĩa |
| --- | --- | --- |
| `HOST` / `PORT` | `0.0.0.0` / `8000` | Địa chỉ và cổng máy chủ FastAPI |
| `DB_SERVER` / `DB_NAME` | `localhost` / `VeriTextAI` | Tên máy chủ và CSDL Microsoft SQL Server |
| `OCR_USE_GPU` | `auto` | `auto` tự động ép EasyOCR chạy CPU nếu VRAM GPU `<= 4 GB` để chống OOM |
| `MAX_OCR_PDF_PAGES` | `15` | Số trang tối đa chạy OCR trên mỗi tệp PDF scan |
| `JWT_SECRET_KEY` | *(chuỗi bí mật)* | Khóa ký token đăng nhập JWT HS256 |
| `AUDIT_HMAC_SECRET` | *(dùng `JWT_SECRET_KEY`)* | Khóa ký mã xác thực Biên bản PDF QR HMAC-SHA256 |
| `PUBLIC_BASE_URL` | `http://localhost:8000` | Đường dẫn gốc nhúng vào mã QR trên Biên bản PDF |
| `GOOGLE_CLIENT_ID` | *(tùy chọn)* | Client ID để bật nút đăng nhập Google OAuth 2.0 |
| `SMTP_HOST/EMAIL/APP_PASSWORD` | *(tùy chọn)* | Nếu để trống, mã OTP quên mật khẩu tự in ra console máy chủ (tiện demo offline) |
| `ALLOW_LOCAL_DEMO_OTP` | `0` (ẩn) | Chỉ đặt `1` khi muốn API trả thêm `demo_otp` phục vụ kiểm thử cục bộ |

---

## 3. Khởi Chạy Nhanh (1-Click) & Tài Khoản Demo

### 3.1. Khởi chạy Máy chủ Backend + Web + Showcase
- Nhấp đúp **`start_server.bat`** tại thư mục gốc `c:\DoAn\` (hoặc chạy `c:\DoAn\venv\Scripts\python.exe backend\run_server.py`).
- Chờ khoảng **`25 giây`** để `HybridRuntime` nạp trọn bộ 8 mô hình AI v4 (`BERT`, `RoBERTa`, `Longformer-1024`, `GPT-2`, `PhoBERT v4.4`, `PhoBERT Anchor`, `XLM-RoBERTa 512`, `GPT-2 VI`).
- Khi console hiện `Uvicorn running on http://0.0.0.0:8000`, truy cập kiểm tra ngay 4 địa chỉ sau:
  - **Trang Showcase giới thiệu:** `http://localhost:8000/`
  - **Trạm làm việc Web Workspace:** `http://localhost:8000/workspace`
  - **Kiểm tra trạng thái 8 mô hình:** `http://localhost:8000/api/v1/health` (xác nhận `"engine": "hybrid_v4"` và đủ 8 mô hình)
  - **Tài liệu API tương tác (Swagger UI):** `http://localhost:8000/docs`

### 3.2. Tài khoản mẫu có sẵn trong SQL Server
| Vai trò | Email đăng nhập | Mật khẩu | Quyền hạn chính |
| --- | --- | --- | --- |
| **Giảng viên (`teacher`)** | `giangvien@veritext.ai` | `123456` | Toàn quyền: tạo lớp/đợt nộp bài (Classroom Drive), nhập `.ZIP` vào đợt nộp hoặc chấm lô `.ZIP -> Excel`, xem sao chép chéo ≥ 75%, phê duyệt bài đồng bộ 2 chiều PDF QR, thống kê lớp |
| **Sinh viên (`student`)** | `sinhvien@veritext.ai` | `123456` | Tự kiểm tra → nộp thẳng vào đợt bài tập, tham gia lớp bằng mã `VT-23D5`, nộp lại `v1→v2`, xem lời phê GV, so sánh phiên bản, xuất PDF QR (bị khóa tạo lớp/chấm `.ZIP`/xóa bài nộp `403`) |
| **Khách (`Guest`)** | *Không cần đăng nhập* | — | Quét nhanh văn bản / tệp lẻ / Extension `v3.2`, xem Highlight XAI & Anti-Bypass (không lưu lịch sử) |

> **Xem nhanh dữ liệu SQL Server:** Nhấp đúp **`view_sql.bat`** để in thống kê nhanh số tài khoản, lịch sử quét và các lô chấm lớp trong CSDL `VeriTextAI`.

---

## 4. Hướng Dẫn Sử Dụng Chi Tiết 4 Nền Tảng

### 4.1. Trang Showcase Editorial Minimal (`http://localhost:8000/`)
- Trình diễn tổng quan hệ thống VeriText AI v4, số liệu thực nghiệm `11/11` cổng Unseen, `98,04%` VI / `95,67%` EN / `96,83%` TOEFL và mức đỉnh `1,80 GB` VRAM.
- Bấm nút **Mở Trạm làm việc / Dùng thử ngay** để đi thẳng sang `/workspace`.
- *(Dành cho lập trình viên khi chỉnh sửa `frontend/showcase/`):* Chạy lệnh build lại bản sản xuất:
  ```powershell
  Set-Location c:\DoAn\frontend\showcase ; npm run build
  ```

### 4.2. Trạm Làm Việc Web Workspace SPA (`http://localhost:8000/workspace`)

#### A. Quét văn bản & tệp lẻ (Khách / Sinh viên / Giảng viên)
1. Chọn nguồn đầu vào: **Dán trực tiếp văn bản** (khuyến nghị `>= 50` từ để đặc trưng thống kê hội tụ tốt) hoặc bấm **Tải tệp lên** (hỗ trợ `.DOCX`, `.PDF` thường, `.PDF` ảnh scan, `.TXT`, ảnh `.PNG`/`.JPG`/`.WEBP`).
2. Tùy chỉnh nhanh bộ lọc học thuật trước khi bấm **Kiểm tra nội dung AI** (`Ctrl + Enter`):
   - **Ngôn ngữ:** Để `Tự động` (hoặc ép `Tiếng Việt` / `Tiếng Anh`).
   - **Thể loại văn bản kiểm tra AI (8 cấu hình đồng bộ qua `GET /api/v1/presets`):** `Nghiên cứu khoa học (30%)` · `Khóa luận / Luận văn (35%)` · `Bài luận / Essay (40%)` · `Tiểu luận / Tổng quát (50% — mặc định)` · `Báo chí / Truyền thông (55%)` · `Hành chính / Pháp luật / Kỹ thuật (60%)` · `Bài văn / Văn học / Sáng tác (65%)` · `Blog / Tham khảo (70%)` (kèm thanh trượt tùy chỉnh và tự gợi ý bộ lọc phù hợp từng thể loại).
   - **Lọc trích dẫn (`filter_quotes`) & Lọc Tài liệu tham khảo (`filter_references`):** Nên bật khi kiểm tra tiểu luận/khóa luận để tránh chấm nhầm danh mục tham khảo.
3. Đọc kết quả phân tích trực quan:
   - **Cảnh báo Anti-Bypass (nếu có):** Thanh cảnh báo đỏ báo chính xác số ký tự tàng hình Zero-Width / chữ Cyrillic đồng hình đã bị bóc trần và tự động khôi phục trước khi chấm.
   - **Điểm xác suất AI & Phân tầng quyền tác giả:** Hiển thị % AI/Human, độ tin cậy, phân rã từng mô hình trong lõi Hybrid v4 (`BERT / RoBERTa / Longformer` hoặc `PhoBERT v4.4 / XLM-R / Anchor`).
   - **Bản đồ Highlight XAI từng câu:** Tô màu đỏ/vàng/xanh cho từng câu kèm chỉ số *Burstiness*, *MATTR* và nhận xét giải thích lý do.

#### B. Tính năng dành cho Sinh viên (`student`) và Giảng viên (`teacher`)
1. **Đăng nhập / Đăng ký:** Bấm góc trên hoặc thanh trái để đăng nhập bằng tài khoản demo, đăng ký tài khoản mới hoặc dùng Google OAuth 2.0.
2. **So sánh 2 phiên bản tài liệu (Tab So sánh):** Dán **Phiên bản 1 (Bản nháp cũ)** và **Phiên bản 2 (Bản đã tự viết lại)** -> bấm So sánh để xem mức giảm `% AI`, số câu đã thay đổi và phần chênh lệch chi tiết (có thể thử ngay với `docs/demo_samples/07_en_compare_v1_ai_rewrite.txt` và `08_en_compare_v2_human_orig.txt`).
3. **Lịch sử & Xuất dữ liệu (Tab Lịch sử):** Tìm kiếm theo từ khóa/ngôn ngữ/mức rủi ro, ghim bài quan trọng, xuất bảng lịch sử `.CSV` (UTF-8 BOM không lỗi font Excel) hoặc `.XLSX`, bấm mở chi tiết bất kỳ bản ghi nào để **Xuất Biên bản PDF ký số QR**.
4. **Cài đặt cá nhân hóa (Tab Hồ sơ / Cài đặt):** Thiết lập ngưỡng mặc định, khai báo **Từ điển thuật ngữ miễn trừ (`domain_whitelist`)** cho chuyên ngành hẹp, đổi mật khẩu hoặc chuyển chế độ Sáng/Tối. *(Lưu ý bảo mật: vai trò tài khoản bị khóa chỉnh sửa, sinh viên không thể tự nâng lên giảng viên.)*

#### C. Lớp Học & Kho Nộp Bài Trực Tuyến (Classroom Drive) & Chấm Lô `.ZIP`
1. Mở tab **Lớp Học & Nộp Bài** trên **thanh điều hướng phía trên** (hiện chấm đỏ Unread Badge khi có bài tập chưa nộp, yêu cầu sửa `v2` hoặc bài nộp mới chờ duyệt).
2. **Với Sinh viên (`sinhvien@veritext.ai`):**
   - Nhập mã mời lớp (ví dụ **`VT-23D5`**) để tham gia lớp học phần -> mở đợt bài tập -> kéo thả tệp (`.DOCX`, `.PDF`, `.TXT`, ảnh OCR) hoặc dán văn bản để nộp (`v1 → v2`), hoặc sau khi tự kiểm tra ở tab *Thẩm Định Văn Bản* bấm ngay nút **Nộp bản này vào bài tập…** để chuyển nộp thẳng không cần tải lại tệp.
   - Xem trạng thái duyệt, điểm tham khảo, lời phê Giảng viên, đối chiếu thay đổi `v1 → v2` và xuất Biên bản PDF QR (khi GV bật hiển thị `% AI`).
3. **Với Giảng viên (`giangvien@veritext.ai`):**
   - **Chế độ 1 — Lớp học & Thu bài trực tuyến (mặc định):** Tạo lớp sinh mã mời, mở đợt nộp bài, theo dõi danh sách sinh viên đã nộp/chưa nộp, bấm **Nhập `.ZIP` vào đợt nộp** (tối đa `100` tệp / `100 MB`, thử ngay với `docs/demo_samples/Lop_K16_TieuLuan_Demo_v4.zip`), xem cảnh báo trùng lặp chéo `≥ 75%` + nút **So sánh 2 bài**, chấm duyệt & ghi lời phê (đồng bộ 2 chiều sang PDF QR), tải tệp gốc từng SV / trọn bộ `.ZIP` và xuất bảng điểm **Excel `.XLSX` 4 sheet**.
   - **Chế độ 2 — Chấm nhanh `.ZIP` độc lập:** Chuyển công tắc sang **Chấm nhanh `.ZIP`** để kéo thả tối đa `100` bài nộp ngoài lớp học, xếp hạng rủi ro và xuất Excel 3 sheet.

#### D. Xem Kiến trúc Hệ thống & Thống kê
- **Tab Kiến trúc AI:** Tra cứu bảng thông số 8 mô hình v4 và bảng đối chiếu `11/11` cổng kiểm định Unseen LLM ngay trên giao diện.
- **Tab Thống kê:** Xem biểu đồ phân bố bài Human/AI, tỷ lệ cảnh báo Anti-Bypass và tổng hợp theo từng mã lớp học.

---

### 4.3. Chrome Extension `v3.2` (`frontend/extension/`)

#### Cách cài đặt lên Google Chrome / Microsoft Edge (1 phút)
1. Mở trình duyệt, gõ `chrome://extensions/` (hoặc `edge://extensions/`) vào thanh địa chỉ.
2. Bật công tắc **Developer mode (Chế độ dành cho nhà phát triển)** ở góc trên bên phải.
3. Bấm **Load unpacked (Tải tiện ích đã giải nén)** -> trỏ vào thư mục **`c:\DoAn\frontend\extension`**.
4. Ghim biểu tượng **VeriText AI** lên thanh công cụ Chrome.

#### Cách sử dụng Extension `v3.2` (Không cần đăng nhập)
- **Cách 1 — Quét nhanh ngay trên trang web:** Bôi đen đoạn văn bất kỳ trên báo điện tử, Wikipedia, Google Docs hoặc LMS -> bấm nút nổi **VeriText AI** (hoặc chuột phải chọn *Kiểm tra bằng VeriText AI*) để xem ngay xác suất AI và tô sáng từng câu qua Service Worker relay (hoạt động mượt ngay cả trên các trang HTTPS).
- **Cách 2 — Quét tệp trực tiếp trong Popup:** Bấm biểu tượng **VeriText AI** trên thanh Chrome -> dán văn bản hoặc kéo thả tệp `.DOCX`, `.PDF`, `.TXT`, ảnh chụp vào cửa sổ popup -> nhận kết quả chi tiết và giải thích lý do ngay lập tức.

---

### 4.4. Ứng Dụng Di Động Android / iOS (`frontend/mobile/`)

#### Bước 1: Chuẩn bị
- Đảm bảo Backend đang chạy (`start_server.bat`).
- Cài đặt ứng dụng **Expo Go** trên điện thoại Android (CH Play) hoặc iOS (App Store).
- Nếu chưa cài gói Node của Mobile lần đầu:
  ```powershell
  Set-Location c:\DoAn\frontend\mobile ; npm install
  ```

#### Bước 2: Khởi chạy & Kết nối (2 chế độ)
Nhấp đúp **`start_mobile.bat`** tại thư mục gốc `c:\DoAn\`:
- **Cách 1 — Cắm cáp USB Android (Khuyên dùng khi đi bảo vệ, không lo mất Wi-Fi):**
  - Bật *USB Debugging* trên điện thoại Android rồi cắm cáp vào laptop.
  - `start_mobile.bat` tự động chạy `adb reverse tcp:8000 tcp:8000` -> trên App giữ nguyên Server URL mặc định **`http://localhost:8000`**.
- **Cách 2 — Kết nối qua Wi-Fi cùng mạng LAN (Android & iOS):**
  - Laptop và điện thoại bắt cùng 1 mạng Wi-Fi (hoặc phát Hotspot từ điện thoại).
  - Xem địa chỉ IPv4 của laptop bằng `ipconfig` (ví dụ `192.168.1.15`).
  - Quét mã QR trên cửa sổ Metro bằng Expo Go -> vào tab **Tài khoản / Cài đặt** nhập `http://192.168.1.15:8000` -> bấm **Kiểm tra kết nối** (khi `/health` trả xanh, App tự động lưu Server URL và hiển thị trạng thái 8 mô hình v4).

#### Bước 3: Các tính năng chính trên Mobile App
- **Tab Quét (Scan):** Dán văn bản, chọn tệp tài liệu, hoặc bấm **Chụp ảnh / Chọn ảnh OCR** để chụp trực tiếp trang tiểu luận giấy -> EasyOCR trích xuất chữ và lõi v4 chấm điểm từng câu.
- **Tab Lịch sử & So sánh:** Đồng bộ trực tiếp với SQL Server `VeriTextAI` (bài chấm trên Web hiện ngay trên Mobile và ngược lại).
- **Tab Xác thực QR:** Mở camera quét thẳng **mã QR trên Biên bản PDF** để xác nhận biên bản thật/giả ngay tại chỗ.
- **Tab Lớp học & Nộp bài (Sinh viên & Giảng viên):** Nhập mã mời (`VT-23D5`), nộp trực tiếp tệp `.DOCX`/`.PDF`/`.TXT` vào thư mục đợt bài tập, xem lời phê của Giảng viên; Giảng viên theo dõi tiến độ nộp bài, cảnh báo trùng lặp chéo và duyệt nhanh ngay trên điện thoại (đồng bộ tức thì với Web & Biên bản PDF QR).

---

## 5. Xác Thực Biên Bản PDF Ký Số QR (HMAC-SHA256)

1. Từ màn hình kết quả hoặc **Tab Lịch sử** trên Web/Mobile, bấm nút **Xuất Biên bản PDF**.
2. Tệp PDF xuất ra chứa: thông tin phiên thẩm định, bảng điểm phân rã lõi Hybrid v4, chi tiết câu nghi vấn, **Mã chứng thực `VT-<scan_id>-<HMAC>`** và **Mã QR** gắn ở góc trang.
3. Khi quét mã QR (bằng điện thoại hoặc Mobile App) hoặc truy cập `http://localhost:8000/api/v1/verify/<mã_xác_thực>`:
   - Nếu chữ ký HMAC-SHA256 khớp dữ liệu gốc trong SQL Server -> trả kết quả **HỢP LỆ (Authentic)** kèm điểm AI, số từ và thời điểm chấm gốc.
   - Nếu tệp PDF bị chỉnh sửa số điểm hoặc mã bị sửa đổi -> hệ thống cảnh báo **KHÔNG HỢP LỆ / Có dấu hiệu giả mạo**.

---

## 6. Kiểm Thử Tự Động & Tái Kiểm Định Mô Hình

| Mục đích | Lệnh chạy chuẩn trên PowerShell (từ `c:\DoAn`) | Kết quả chuẩn |
| --- | --- | --- |
| Chạy 51 test hệ thống (Classroom Drive, API, 8 thể loại AI, Google OAuth 2.0, LRU Cache/GZip/SQL Index, RBAC, Anti-Bypass, ZIP, PDF QR) | `Set-Location c:\DoAn\backend ; ..\venv\Scripts\python.exe -m unittest test_classroom_drive.py test_forensics.py test_batch.py test_api.py -v` | `51/51 PASS` |
| Kiểm tra TypeScript & Unit Test của Mobile App | `Set-Location c:\DoAn\frontend\mobile ; npx tsc --noEmit ; node --test src/utils/__tests__/utils.test.mjs` | `0` lỗi TS, `16/16 PASS` |
| Kiểm tra VRAM FP16 & độ trễ 8 mô hình trên RTX 3050 | `.\venv\Scripts\python.exe backend\verify_v4_runtime.py --models_dir backend\output --report backend\output\v4_candidate\recheck_vram.json` | Đỉnh `<= 2,50 GB` (thực đo `1,80 GB`) |
| Tái kiểm định trọn bộ 11 cổng trên 10.602 đầu vào *(chỉ chạy khi GPU rảnh)* | `.\venv\Scripts\python.exe backend\evaluate_full_unseen_gate.py --mode v4_candidate --models_dir backend\output --holdout_dir backend\data\unseen_holdout --device cuda --batch_size 2 --longformer_batch_size 2 --output_json backend\output\v4_candidate\recheck.json --error_csv backend\output\v4_candidate\recheck_errors.csv` | `11/11 PASS` (~15 phút) |

> **Cảnh báo an toàn GPU:** Trên laptop RTX 3050 4 GB VRAM, **không chạy cùng lúc 2 tiến trình CUDA** (ví dụ: phải tắt `start_server.bat` trước khi chạy `evaluate_full_unseen_gate.py` hoặc `verify_v4_runtime.py`).

---

## 7. Xử Lý Sự Cố Thường Gặp (Troubleshooting)

| Sự cố | Nguyên nhân phổ biến | Cách khắc phục nhanh |
| --- | --- | --- |
| Lỗi kết nối SQL Server (`Login failed` / `Named Pipes`) | Dịch vụ `MSSQLSERVER` chưa chạy hoặc chưa tạo CSDL `VeriTextAI` | Mở `services.msc` -> Start dịch vụ **SQL Server (MSSQLSERVER)** -> tạo DB `VeriTextAI` rồi bật lại `start_server.bat` |
| Lỗi thiếu ODBC Driver | Chưa cài Microsoft ODBC Driver 17 hoặc 18 | Tải và cài *Microsoft ODBC Driver 17 for SQL Server* (Windows x64), sau đó khởi chạy lại |
| Báo lỗi cổng `8000` đang được sử dụng (`Address already in use`) | Còn một cửa sổ `start_server.bat` cũ đang chạy ngầm | Đóng cửa sổ cũ hoặc chạy `Get-NetTCPConnection -LocalPort 8000` tìm PID để dừng tiến trình cũ |
| Lượt quét đầu tiên hơi chậm (`3–5 giây`) | Lần chạy đầu CUDA biên dịch kernel và EasyOCR nạp bộ đọc CPU | Bình thường — từ lượt thứ 2 trở đi thời gian chấm chỉ còn `0,5s – 1,8s`. Nên bấm quét nháp 1 lần trước khi demo |
| Mobile App không gọi được API qua Wi-Fi LAN | Windows Defender Firewall chặn cổng `8000` hoặc Wi-Fi trường chặn giao tiếp thiết bị nội bộ (AP Isolation) | Mở cổng Inbound TCP `8000` trong Windows Firewall, hoặc **phát Hotspot từ điện thoại**, hoặc cắm dây USB Android dùng `adb reverse` |
| Chrome Extension báo không kết nối được máy chủ | Chưa bật `start_server.bat` tại `localhost:8000` | Bật `start_server.bat`, vào `http://localhost:8000/api/v1/health` thấy `healthy` rồi bấm Reload trong `chrome://extensions` |
| Quên mật khẩu không nhận được email OTP | Chưa cấu hình SMTP Gmail hoặc phòng bảo vệ chặn cổng `587` | Xem ngay cửa sổ terminal của `start_server.bat` — hệ thống tự động in mã OTP 6 số (Local Demo Fallback) |
| Tải ảnh/PDF scan báo không đọc được chữ | Ảnh chụp quá mờ, chữ bị xoay ngược hoặc trang PDF trắng | Chụp rõ thẳng trang tài liệu dưới đủ ánh sáng; thử đối chiếu với mẫu chuẩn `docs/demo_samples/06_vi_scan_ocr_demo.png` |
| Báo `CUDA Out of Memory` khi chạy script đánh giá | Vẫn đang để `start_server.bat` mở chiếm GPU | Tắt `start_server.bat` để giải phóng hoàn toàn GPU RTX 3050 rồi chạy lại |
| Không thấy công cụ tạo lớp / chấm `.ZIP` | Đang đăng nhập bằng tài khoản `student` hoặc ở chế độ `Guest` | Sinh viên dùng tab **Lớp Học & Nộp Bài** để nhập mã `VT-23D5` nộp bài; để tạo lớp & chấm `.ZIP`, đăng nhập tài khoản Giảng viên `giangvien@veritext.ai` / `123456` |
