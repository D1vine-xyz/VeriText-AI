# VeriText AI Mobile (Expo SDK 58 + React Native)

Ứng dụng di động đồng hành của hệ thống **VeriText AI** — phát hiện văn bản do AI sinh song ngữ Anh/Việt, trích xuất chữ viết từ ảnh chụp tài liệu bằng EasyOCR, quét mã QR xác thực Biên bản PDF (HMAC-SHA256) và đồng bộ dữ liệu thời gian thực với Web Workspace (`/workspace`) cùng cơ sở dữ liệu Microsoft SQL Server (`VeriTextAI`).

---

## 1. Kiến trúc 5 Tab & Phân quyền Phương án 2 (RBAC)

Ứng dụng được thiết kế theo phong cách tối giản **Paper & Graphite** (Light/Dark tự động, không emoji), gồm 5 phân hệ chính:

1. **Tab 1 — Quét AI (`index`)**:
   - Dán trực tiếp văn bản tiếng Anh/tiếng Việt, tải tệp (`.txt`, `.pdf`, `.docx`, `.png`, `.jpg`), hoặc chụp/chọn ảnh bài viết để chạy **EasyOCR** từ Backend.
   - Hiển thị Xác suất AI, nhãn phân tầng tác giả (`AI_PURE`, `HYBRID_MIXED`, `AI_ASSISTED`, `HUMAN_PURE`), chỉ số pháp y (Perplexity/Burstiness/Anti-Bypass), giải thích từng câu (XAI) và nút **Nộp vào bài tập** để sinh viên chuyển nộp thẳng vào đợt nộp đang mở.
2. **Tab 2 — Lớp học (`classroom`, kèm Unread Badge)**:
   - Đồng bộ trực tiếp Classroom Drive (`/api/v1/courses`, `/api/v1/assignments`, `/api/v1/notifications/summary`): Sinh viên nhập mã mời (`VT-23D5`), nộp tệp/ảnh OCR/dán chữ đa phiên bản (`v1→v2`), xem đối chiếu `v1→v2` và lời phê GV; Giảng viên tạo lớp/đợt nộp, đóng/mở đợt, ẩn/hiện `% AI`, xem danh sách SV chưa nộp và chấm duyệt nhanh ngay trên điện thoại.
3. **Tab 3 — Quét QR (`verify-qr`)**:
   - Quét trực tiếp mã QR trên Biên bản PDF bằng Camera (`expo-camera`) hoặc nhập thủ công mã chứng thực chuẩn `VT-XXXXXX-XXXXXXXX`.
   - Hỗ trợ trích xuất mã tự động từ URL đầy đủ (ví dụ `http://localhost:8000/workspace?verify=VT-000532-1D5D9C34`) và đối chiếu chữ ký **HMAC-SHA256** với Backend (`/api/v1/verify/{audit_code}`).
4. **Tab 4 — Lịch sử (`history`)**:
   - Đồng bộ trực tiếp các lần thẩm định từ SQL Server (`/api/v1/history`), hỗ trợ lọc theo rủi ro/ngôn ngữ, xem chi tiết kết quả, chia sẻ Biên bản PDF và theo dõi nhận xét/trạng thái duyệt bài của Giảng viên (`approved`, `revise`, `interview`).
5. **Tab 5 — Tài khoản (`account`)**:
   - Cấu hình **Server URL** linh hoạt (`http://localhost:8000` khi dùng USB `adb reverse`, hoặc `http://<IP-LAN>:8000` khi dùng Wi-Fi), kiểm tra sức khỏe Backend (`/health`), đồng bộ lớp học phần từ Classroom Drive, từ điển miễn trừ, chuyển đổi giao diện Sáng/Tối và đăng nhập/đăng xuất tài khoản.

### Phân quyền Phương án 2 (Zero 401 Errors)
- **Khách (Chưa đăng nhập)**: Sử dụng đầy đủ **Thẩm định văn bản**, **OCR ảnh chụp** và **Quét QR xác thực PDF** công khai. Mọi truy vấn yêu cầu xác thực (như Lịch sử cá nhân, Hậu kiểm Giảng viên) đều được chặn cục bộ trước khi gửi HTTP để đảm bảo không phát sinh lỗi `401 Unauthorized`.
- **Sinh viên (`sinhvien@veritext.ai` / `123456`)**: Toàn bộ kết quả thẩm định từ Mobile tự động lưu vào SQL Server và đồng bộ tức thời sang Web Workspace.
- **Giảng viên (`giangvien@veritext.ai` / `123456`)**: Có thêm quyền xem danh sách bài nộp và cập nhật trạng thái hậu kiểm (`Đạt yêu cầu`, `Cần chỉnh sửa`, `Yêu cầu giải trình`).

---

## 2. Cài đặt & Khởi chạy song song với Backend

### Bước 1: Cài đặt thư viện Mobile (chạy 1 lần)
Mở PowerShell tại thư mục gốc `c:\DoAn`:

```powershell
cd c:\DoAn\frontend\mobile
npm install
```

### Bước 2: Khởi động Backend FastAPI
Chạy file `start_server.bat` ở thư mục gốc `c:\DoAn` (hoặc `c:\DoAn\venv\Scripts\python.exe backend\run_server.py`). Chờ server báo sẵn sàng trên cổng `8000`.

### Bước 3: Khởi động Mobile (1-Click Launcher)
Chạy trực tiếp file **`start_mobile.bat`** tại `c:\DoAn\start_mobile.bat`:
- **Phương án ưu tiên (Cắm cáp USB Android + ADB)**: Script tự động phát hiện `adb` và chạy `adb reverse tcp:8000 tcp:8000`. Điện thoại cắm USB kết nối thẳng tới `http://localhost:8000` với độ trễ bằng 0, không phụ thuộc Wi-Fi phòng họp.
- **Phương án Wi-Fi LAN (Android / iOS qua Expo Go)**: Đảm bảo điện thoại và máy tính chung mạng Wi-Fi, xem IPv4 LAN của máy tính (`ipconfig`), sau đó mở **Tab Cài đặt** trên ứng dụng để nhập `http://<IP-LAN>:8000` và bấm kiểm tra kết nối `/health`.

---

## 3. Kiểm thử tự động (Unit Tests & Typecheck)

Kiểm thử hàm phân tích mã QR (`qrParser.ts`) và chuẩn hóa dữ liệu (`formatters.ts`) bằng `node:test` tích hợp sẵn của Node 24 (không cần cài thêm thư viện ngoài):

```powershell
node --test c:\DoAn\frontend\mobile\src\utils\__tests__\utils.test.mjs
```

Kiểm tra kiểu TypeScript toàn dự án:

```powershell
cd c:\DoAn\frontend\mobile
npx tsc --noEmit
```

---

## 4. Kịch bản Demo 3 phút trước Hội đồng (Đồng bộ Web <-> Mobile)

1. **Chuẩn bị trước giờ trình bày (15 giây)**:
   - Bật `start_server.bat` (đã nạp xong 8 mô hình Hybrid v4 EN/VI + EasyOCR, CUDA FP16 ≤ 1,80 GB VRAM).
   - Bật `start_mobile.bat` (cắm cáp USB Android với `adb reverse` sẵn sàng hoặc Wi-Fi LAN ổn định).
   - Mở sẵn trình duyệt Web Workspace tại `http://localhost:8000/workspace` đăng nhập tài khoản Giảng viên (`giangvien@veritext.ai` / `123456`).
   - Trên Mobile, đăng nhập tài khoản Sinh viên (`sinhvien@veritext.ai` / `123456`) ở **Tab Cài đặt**.

2. **Phút 1 — Chụp ảnh OCR & Thẩm định từ Mobile (Camera -> Backend -> SQL Server)**:
   - Trên điện thoại, mở **Tab Thẩm định**, chọn **Chụp ảnh / Chọn ảnh** một đoạn bài luận in trên giấy hoặc màn hình.
   - Bấm phân tích: hệ thống gửi ảnh lên EasyOCR, trích xuất văn bản và chấm xác suất AI ngay trên GPU, đồng thời lưu bản ghi kèm mã chứng thực `VT-...` vào SQL Server.

3. **Phút 2 — Đồng bộ tức thời lên Web & Giảng viên hậu kiểm (Mobile -> Web)**:
   - Quay sang màn hình máy tính (**Web Workspace**), tải lại tab **Lịch sử / Lớp học**: bản ghi sinh viên vừa quét từ điện thoại xuất hiện ngay lập tức.
   - Giảng viên mở chi tiết bản ghi đó trên Web, chọn trạng thái hậu kiểm (ví dụ: **Cần chỉnh sửa** hoặc **Đạt yêu cầu**), nhập nhận xét ngắn và bấm lưu.
   - Chuyển lại về điện thoại, kéo làm mới **Tab Lịch sử**: trạng thái và nhận xét của Giảng viên hiển thị đồng bộ ngay trên Mobile.

4. **Phút 3 — Xuất Biên bản PDF & Quét QR chống giả mạo (Web PDF -> Mobile Camera Verify)**:
   - Trên Web (hoặc từ Mobile), xuất **Biên bản PDF** có nhúng mã QR HMAC-SHA256.
   - Trên điện thoại, chuyển sang **Tab Quét QR**, đưa camera quét trực tiếp mã QR trên màn hình máy tính (hoặc bản in PDF).
   - Ứng dụng tự động giải mã `VT-XXXXXX-XXXXXXXX`, gọi `/verify/{code}` và trả về chứng nhận hợp lệ kèm chữ ký mật mã HMAC-SHA256 khớp hoàn toàn với dữ liệu gốc trong SQL Server.
