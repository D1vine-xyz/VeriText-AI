# Frontend - VeriText AI

Thư mục này chứa toàn bộ mã nguồn giao diện người dùng (Client-side) của nền tảng **VeriText AI**:

## 1. `showcase/` - Trang Giới thiệu Điện ảnh (Editorial Minimal tại `/`)
- **Công nghệ:** Vite + React 19 + TypeScript + Tailwind CSS v4 + GSAP (`@gsap/react` + `ScrollTrigger`) + Lenis Smooth Scroll (`DESIGN_SPEC.md`).
- **Tính năng cốt lõi:**
  - Chuyển đổi **Song ngữ `VI | EN`** tức thì, font `Be Vietnam Pro` & `JetBrains Mono` chuẩn dấu tiếng Việt.
  - Preloader kéo rèm `clip-path`, Hero H1 Masked Line Reveal, Khung xem trước sản phẩm XAI phóng to (`clip-path` Expand), Thanh đối chiếu Trước/Sau Anti-Bypass, 4 Sticky Stacking Cards giới thiệu đầy đủ các phân hệ nghiệp vụ và bộ đếm thông số thực nghiệm (`43/43` Backend + `68/68` Model + `13/13` Mobile kiểm thử tự động PASS).
  - Mọi nút CTA từ tính điều hướng trực tiếp sang trạm làm việc thật tại `/workspace` (hỗ trợ `?action=verify`, `?lang=vi|en`).
- **Build sản xuất:**
  ```powershell
  Set-Location c:\DoAn\frontend\showcase
  npm install
  npm run build
  ```

## 2. `web/` - Web Application Workspace Dashboard (SPA tại `/workspace`)
- **Công nghệ:** HTML5, Modern CSS (Minimalist Paper & Graphite Dark/Light Mode với View Transitions API, CSS Variables, không emoji 3D), Vanilla JavaScript (ES6+), Google Identity Services (OAuth 2.0).
- **Tính năng cốt lõi:**
  - **Phân tầng Phương án 2 (Khách / Sinh viên / Giảng viên):** Khách chưa đăng nhập dùng kiểm tra nhanh + XAI (0 lỗi `401`, không lưu DB) kèm cổng mở khóa sạch; đăng nhập mở khóa đầy đủ lịch sử SQL Server, PDF QR, So sánh 2 bản, Bản đồ Chương/Mục, Đọc hiểu/Trích dẫn, Từ điển miễn trừ và Chấm lớp `.ZIP` (Giảng viên).
  - **Thẩm định Văn bản Song ngữ, Đa định dạng & OCR Ngoại tuyến:** Nhập trực tiếp hoặc kéo thả tệp `.txt` (UTF-8 BOM), `.docx` (kèm bảng biểu), `.doc`, `.pdf` (tự động OCR trang ảnh scan qua PyMuPDF + EasyOCR), và ảnh chụp `.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.tif`; nút `Scan` gọn gàng kèm phím tắt `Ctrl + Enter` và `Ctrl + K` (Bảng Lệnh Nhanh).
  - **Pháp y Văn bản (Anti-Bypass) & Explainable AI (XAI):** Cảnh báo ký tự tàng hình Zero-Width & đồng hình Cyrillic/Hy Lạp giả Latin; hiển thị Burstiness, Perplexity Proxy, MATTR, cụm từ khuôn mẫu LLM, phân loại 4 mức độ can thiệp và mạch văn gốc tô màu kiểu Turnitin.
  - **Lớp Học & Kho Nộp Bài Trực Tuyến (Classroom Drive) Hợp Nhất Chấm `.ZIP`:** Tạo lớp sinh mã mời (`VT-23D5`), Sinh viên tự kiểm tra → bấm nộp thẳng vào đợt bài (`v1→v2`) & nhận thông báo Unread Badge; Giảng viên nhập lô `.ZIP` thẳng vào đợt nộp hoặc chấm nhanh `.ZIP` (tối đa `100` tệp), phát hiện **Trùng lặp chéo nội bộ lớp $\ge 75\%$** và xuất bảng điểm `.XLSX` (4 sheet cho Đợt nộp / 3 sheet cho `.ZIP` độc lập, chống Formula Injection) hoặc `.CSV` (UTF-8 BOM) & tải `.ZIP` tệp gốc.
  - **Thanh công cụ bên trái & Biên Bản PDF + QR:** Hồ sơ cá nhân, Lớp học phần, Tiện ích & Domain Whitelist, Lượt quét gần đây, Cẩm nang nhanh, **Kiến trúc Hệ thống** và Cổng tra cứu xác thực mã `VT-XXXXXX-XXXXXXXX` công khai.
- **Cách sử dụng:** Được máy chủ FastAPI tự động phục vụ tại `http://localhost:8000/workspace` (và có nút `← Giới thiệu` quay về `/`).

## 3. `extension/` - Chrome Extension (Manifest v3 — `v3.2.0` Tinh Gọn)
- **Công nghệ:** Chrome Extensions Manifest V3 (Service Worker, Content Script, Context Menus, `web_accessible_resources`).
- **Tính năng cốt lõi:**
  - **Kiểm tra nhanh không cần đăng nhập:** Đồng nhất với chế độ Khách trên Web — không yêu cầu đăng nhập, không lưu rác vào CSDL.
  - **Hỗ trợ tải tệp trực tiếp từ Popup:** Kéo thả hoặc chọn tệp `.DOCX`, `.PDF` (cả bản scan OCR), `.DOC`, `.TXT` và ảnh chụp `.PNG/.JPG/.WEBP`, hoặc dán văn bản / quét toàn trang chỉ với 1 bấm.
  - **Hiển thị kết quả + Giải thích "Vì sao?":** Trả về `% AI`, phân loại 4 mức, cảnh báo Anti-Bypass và các lý do ngôn ngữ học (Burstiness, MATTR, Perplexity, cụm từ khuôn mẫu LLM).
  - **Quét Bôi Đen Tức Thì (`In-Page Selection`):** Nút nổi gắn logo **VeriText AI** đồng bộ (icon, popup và khung nổi) cùng Context Menu chuột phải với Modal kết quả cô lập CSS.
- **Cách cài đặt:**
  1. Khởi chạy Backend tại `http://localhost:8000` (`start_server.bat` hoặc `backend/run_server.py`).
  2. Mở Chrome, truy cập `chrome://extensions/` và bật **Developer mode**.
  3. Bấm **Load unpacked** và chọn thư mục `c:\DoAn\frontend\extension`.

## 4. `mobile/` - Ứng dụng Di động Android/iOS (React Native + Expo SDK 58 + TypeScript)
- **Công nghệ:** React Native `0.88`, Expo SDK `58`, Expo Router, TypeScript `6.0` Strict, TanStack Query v5, Zustand, `expo-secure-store`, `expo-camera`, `expo-image-picker`, `expo-image-manipulator`, `expo-document-picker`, `expo-file-system`, `expo-sharing`, `lucide-react-native`.
- **Tính năng cốt lõi:**
  - **Tách riêng & Đồng bộ 100% với Web:** Dùng chung Backend FastAPI (`0.0.0.0:8000`) & SQL Server `VeriTextAI`, hỗ trợ cấu hình động Server URL (`localhost:8000` qua USB `adb reverse` hoặc IP Wi-Fi LAN) kèm nút Ping `/health`.
  - **Chụp ảnh Camera OCR & Quét Camera QR:** Chụp bài giấy/màn hình tự nén đẩy lên `/api/v1/detect/upload` (EasyOCR), và dùng Camera quét thẳng mã QR trên Biên bản PDF (`VT-...`) không cần đăng nhập.
  - **Chuẩn Phương án 2 (0 lỗi `401`):** 5 tab đồng bộ (`Quét AI`, `Lớp học` có Badge thông báo, `Quét QR`, `Lịch sử`, `Tài khoản`); Khách quét nhanh + XAI + Quét QR công khai; đăng nhập mở khóa nộp bài thẳng từ Tự kiểm tra, tạo lớp/đợt nộp, đối chiếu `v1→v2`, duyệt nhanh, Lịch sử đồng bộ, Chia sẻ Biên bản PDF + QR, So sánh 2 phiên bản, Từ điển miễn trừ và xem Đợt chấm lớp $\ge 75\%$.
- **Cách khởi chạy:** Xem chi tiết tại `frontend/mobile/README.md` hoặc chạy 1-click `c:\DoAn\start_mobile.bat` song song với `start_server.bat`.
