# Cẩm Nang Bàn Giao & Sẵn Sàng Bảo Vệ Đồ Án Năm 2027 — VeriText AI v4

> **Hồ sơ khóa chuẩn (Defense-Ready Snapshot — 30/12/2026 → Đầu năm 2027)**
> - **Đề tài:** Hệ thống VeriText AI phát hiện văn bản do Mô hình Ngôn ngữ Lớn tạo ra hoặc viết lại ứng dụng kết hợp các mô hình tiền huấn luyện (Song ngữ Anh – Việt).
> - **Sinh viên thực hiện:** Phạm Nguyễn Hải Quân — MSSV: `2380601838` — Lớp: `23DTHD5` (Nhóm 14).
> - **Giảng viên hướng dẫn:** ThS. Bùi Phú Khuyên (Ngành Công nghệ Thông tin — Chuyên ngành Công nghệ Phần mềm, HUTECH).
> - **Kho mã nguồn:** `https://github.com/D1vine-xyz/VeriText-AI.git` (nhánh `main`).

---

## 1. Kiến Trúc Cốt Lõi & Trạng Thái Khóa Chuẩn

1. **Lõi AI Song Ngữ Hybrid Ensemble v4 (`8` mô hình — `11/11` cổng PASS trên `10.602` đầu vào CUDA FP16):**
   - **Tiếng Anh (`31` đặc trưng):** `BERT-base` (`T = 0.9866`) + `RoBERTa-base` (`T = 1.1619`) + `Longformer-1024` (`T = 1.1750`) + `21` đặc trưng Zero-Shot/XAI từ `gpt2` → bộ xếp chồng `HistGradientBoosting` hiệu chuẩn (ánh xạ đơn điệu `0,66 → 0,50`). Kết quả: **EN gốc `95,67%` (FPR `1,67%`)**, **TOEFL Zero-Shot `96,83%`**, **Qwen2.5 S1/S2 `99,83% / 93,00%`**, **Phi-3.5 S1/S2 `99,83% / 98,67%`**.
   - **Tiếng Việt (`114` đặc trưng):** `PhoBERT v2 v4.4` (`T = 1.1382`) + `PhoBERT v3 Anchor` (`T = 1.2869`) + `XLM-RoBERTa-base 512` (`T = 0.9687`) + `21` đặc trưng Zero-Shot/XAI từ `NlpHUST/gpt2-vietnamese` + đặc trưng từ vựng/nhịp câu → `VietnameseBlend` (`25%` specialists + `75%` v4.6, cổng bất thường `0,47`). Kết quả: **VI gốc `98,04%` (FPR `3,02%`)**, **Qwen2.5 S1/S2 `99,29% / 84,90%`**, **Phi-3.5 S1/S2 `91,81% / 84,64%`**.
   - **Quản trị GPU RTX 3050 Laptop (4 GB VRAM):** Cư trú trên RAM CPU, nạp tuần tự lên CUDA FP16 dưới khóa `_DEVICE_LOCK`; đỉnh toàn GPU thực đo **`1,80 GB`** (`1.721 MiB <= 2,50 GB`).
2. **Hệ sinh thái 4 Giao diện Thin Client + `56` Tuyến FastAPI + `8` Bảng SQL Server 2022 (`25` chỉ mục nóng):**
   - **Showcase Editorial (`/`)** + **Web Workspace SPA (`/workspace`)** + **Chrome Extension `v3.2`** + **Mobile App Android/iOS (React Native + Expo SDK 58 + TypeScript Strict, 5 tab)**.
   - **8 thể loại văn bản kiểm tra AI (`GET /api/v1/presets`):** Nghiên cứu khoa học (`30%`) → Khóa luận (`35%`) → Bài luận (`40%`) → Tiểu luận (`50%`) → Báo chí (`55%`) → Pháp luật/Kỹ thuật (`60%`) → Bài văn/Văn học (`65%`) → Blog/Tham khảo (`70%`).
   - **Vòng đời Classroom Drive khép kín:** Tạo lớp sinh mã mời (`VT-23D5`) → mở/chỉnh sửa đợt nộp bài → Sinh viên tự kiểm tra nộp thẳng (`source_scan_id`) hoặc nộp đa phiên bản `v1 → v2` → Giảng viên lọc bài nộp theo MSSV/trạng thái/rủi ro, nhập `.ZIP` vào đợt nộp, quét trùng lặp chéo `>= 75%`, phê duyệt đồng bộ 2 chiều, xuất **Excel 4 sheet** & **Biên bản PDF QR HMAC-SHA256**.
   - **Pháp y & Bọc thép tình huống biên:** Anti-Bypass (Zero-Width, Homoglyph Cyrillic/Hy Lạp), EasyOCR ngoại tuyến (CPU), cảnh báo minh bạch văn bản ngắn (`< 35` từ) & trộn song ngữ Anh–Việt, đọc `.TXT` đa bảng mã (`UTF-8 / BOM / UTF-16 / CP1258`), `.DOCX` chỉ có Header/Bảng, tên tệp tiếng Việt dài trong `.ZIP`, chặn sạch `.PDF`/`.DOCX` hỏng bằng HTTP `400`.

---

## 2. Bảng Đối Chiếu Định Lượng Trước vs Sau Tối Ưu Hóa Hệ Thống

Số liệu trích xuất trực tiếp từ [`backend/output/v4_system_optimization_benchmark.json`](../backend/output/v4_system_optimization_benchmark.json) và [`backend/output/v4_runtime_fp16.json`](../backend/output/v4_runtime_fp16.json):

| Hạng mục đo lường | Trước tối ưu | Sau tối ưu | Mức cải thiện / Ghi chú kiểm chứng |
| --- | ---: | ---: | --- |
| **Độ trễ quét lặp / đổi thể loại Tiếng Việt** | `3.461,95 ms` | **`4,25 ms`** | **Nhanh gấp `814,6x`** (`BoundedInferenceCache` LRU 256 mục, TTL 30 phút) |
| **Độ trễ quét lặp / đổi thể loại Tiếng Anh** | `1.837,79 ms` | **`11,70 ms`** | **Nhanh gấp `157,1x`** (lưu xác suất thần kinh độc lập ngưỡng `30% ↔ 70%`) |
| **Sai lệch xác suất AI khi qua LRU Cache** | `0,9806` (VI) / `0,9927` (EN) | **`0,9806` (VI) / `0,9927` (EN)** | **`0,0000%` sai lệch** (`bit_identical = true`) |
| **Dung lượng JSON `/api/v1/detect/web`** | `4.805 Bytes` | **`2.183 Bytes`** | **Giảm `-54,57%`** (`SelectiveGZipMiddleware`, bỏ qua PDF/XLSX/ZIP nhị phân) |
| **Dung lượng JSON `/api/v1/history?limit=30`** | `26.389 Bytes` | **`5.158 Bytes`** | **Giảm `-80,45%`** băng thông truyền tải Web & Mobile |
| **Độ trễ truy vấn Lịch sử SQL Server** | `39,99 ms` | **`34,42 ms`** | Tăng từ **`20` → `25` chỉ mục nóng** tự động trên 8 bảng `VeriTextAI` |
| **Đỉnh VRAM toàn GPU (RTX 3050 4 GB)** | `1,80 GB` | **`1,80 GB`** (`1.721 MiB`) | An toàn tuyệt đối dưới trần `2,50 GB` (8 mô hình FP16) |
| **Tổng bài kiểm thử tự động PASS** | `128` bài (`46+68+14`) | **`139/139` bài PASS** | **`51/51` Backend + `68/68` Model v4 (`+4` GPU = `72/72`) + `16/16` Mobile** |

---

## 3. Hướng Dẫn 2 Phút Kích Hoạt Đăng Nhập Google OAuth 2.0 Thật

Hệ thống đã tích hợp trọn vẹn cả 4 luồng Google OAuth 2.0 (**Đăng nhập**, **Đăng ký chọn vai trò Sinh viên/Giảng viên**, **Liên kết thủ công** và **Hủy liên kết** trong Hồ sơ). Khi chưa dán Client ID, giao diện tự hiện khung hướng dẫn lịch sự không báo lỗi đỏ. Để bật nút Google thật trước buổi bảo vệ:

1. Truy cập **Google Cloud Console** → `APIs & Services` → `Credentials` → `Create Credentials` → **`OAuth client ID`**.
2. Chọn `Application type`: **`Web application`**.
3. Tại mục **`Authorized JavaScript origins`**, thêm đúng 2 dòng:
   - `http://localhost:8000`
   - `http://127.0.0.1:8000`
4. Sao chép chuỗi Client ID (dạng `xxxx-yyyy.apps.googleusercontent.com`), mở tệp `c:\DoAn\.env` và dán vào dòng:
   ```env
   GOOGLE_CLIENT_ID=xxxx-yyyy.apps.googleusercontent.com
   ```
5. Khởi động lại `start_server.bat` → mở `http://localhost:8000/workspace` bấm **Đăng nhập / Đăng ký** hoặc **Hồ sơ cá nhân** sẽ thấy nút **Google Sign-In chính chủ** kích hoạt ngay lập tức (và màn `Xác thực` trên Mobile App cũng tự báo `Google OAuth 2.0: Đã bật`).

---

## 4. Kịch Bản 15 Phút Chuẩn Bị Trước Giờ Lên Bàn Bảo Vệ (Đầu Năm 2027)

Thực hiện tuần tự 5 bước sau trước khi vào phòng Hội đồng **15 phút**:

1. **Phút `-15` — Kiểm tra dịch vụ SQL Server 2022:**
   - Mở `services.msc` xác nhận **`SQL Server (MSSQLSERVER)`** đang `Running` (hoặc nhấp đúp `view_sql.bat` thấy kết nối xanh).
2. **Phút `-12` — Khởi chạy máy chủ & làm nóng CUDA + LRU Cache:**
   - Nhấp đúp **`start_server.bat`** (đợi ~25 giây tới khi hiện `Uvicorn running on http://0.0.0.0:8000`).
   - Mở trình duyệt vào `http://localhost:8000/` (Showcase) và `http://localhost:8000/workspace` (Workspace).
   - Bấm chọn 1 **Văn bản mẫu** Tiếng Việt + 1 Tiếng Anh rồi nhấn `Ctrl + Enter` quét nháp 1 lượt để làm nóng kernel CUDA FP16.
3. **Phút `-08` — Kết nối Mobile App không lo rớt Wi-Fi phòng thi:**
   - Cắm cáp USB điện thoại Android đã bật *USB Debugging* vào laptop → nhấp đúp **`start_mobile.bat`** (script tự chạy `adb reverse tcp:8000 tcp:8000`, dùng thẳng `http://localhost:8000` không phụ thuộc mạng Wi-Fi trường).
4. **Phút `-05` — Mở sẵn các tệp nộp & gói mẫu Demo:**
   - Mở sẵn File Explorer tại `c:\DoAn\docs\demo_samples\` (gồm mẫu Văn học Vũ Trọng Phụng `09_vi_van_hoc_tan_van_human.txt`, mẫu NCKH `10_vi_nghien_cuu_khoa_hoc_ai.txt`, ảnh OCR `06_vi_scan_ocr_demo.png` và gói lớp `Lop_K16_TieuLuan_Demo_v4.zip`).
   - Mở sẵn quyển PDF chính thức [`docs/BaoCaoDoAn_Nhom14.pdf`](./BaoCaoDoAn_Nhom14.pdf) (69 trang) và bộ Slide [`docs/Slide_Bao_Ve_VeriText_AI_v4.pptx`](./Slide_Bao_Ve_VeriText_AI_v4.pptx) (12 slide).
5. **Phút `-02` — Kiểm tra tài khoản Demo 1 chạm:**
   - **Giảng viên:** `giangvien@veritext.ai` / `123456` (Lớp mẫu `23DTHD5` · Mã mời `VT-23D5`).
   - **Sinh viên:** `sinhvien@veritext.ai` / `123456`.
   - Lưu ý khi Hội đồng yêu cầu dán 1 câu cực ngắn (`10–20` từ) để thử nóng: hệ thống đã có sẵn hộp cảnh báo vàng minh bạch **`< 35` từ** giải thích rõ độ hội tụ thống kê ngay trên màn hình để bảo vệ kết luận của bạn.

---

## 5. Danh Mục Hồ Sơ Bàn Giao Đã Đồng Bộ 100%

- **Quyển Báo cáo Word gốc & PDF chính thức (69 trang chuẩn HUTECH):** [`docs/Bao_Cao_Do_An_VeriText_AI_v4.docx`](./Bao_Cao_Do_An_VeriText_AI_v4.docx) và [`docs/BaoCaoDoAn_Nhom14.pdf`](./BaoCaoDoAn_Nhom14.pdf).
- **Slide thuyết trình 12 trang:** [`docs/Slide_Bao_Ve_VeriText_AI_v4.pptx`](./Slide_Bao_Ve_VeriText_AI_v4.pptx) và kịch bản lời nói [`docs/DAN_Y_SLIDE_VA_LOI_NOI_V4.md`](./DAN_Y_SLIDE_VA_LOI_NOI_V4.md).
- **Kịch bản bấm Demo 5 phút & 20 câu hỏi phản biện:** [`docs/KICH_BAN_DEMO_VA_PHAN_BIEN_V4.md`](./KICH_BAN_DEMO_VA_PHAN_BIEN_V4.md).
- **Sơ đồ kiến trúc, luồng xử lý & ERD 8 bảng:** [`docs/SO_DO_KY_THUAT_V4.md`](./SO_DO_KY_THUAT_V4.md).
- **Hướng dẫn cài đặt & xử lý sự cố toàn hệ thống:** [`docs/HUONG_DAN_SU_DUNG.md`](./HUONG_DAN_SU_DUNG.md).
