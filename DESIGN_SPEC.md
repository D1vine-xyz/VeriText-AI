# DESIGN_SPEC.md — VeriText AI Showcase (MotionSites Edition)

> Tài liệu khóa thiết kế theo quy trình `motionsites-architect` trước khi triển khai 3-Pass Build.

---

## 1. Concept & Tuyên ngôn (Manifesto)

- **Tên hiển thị:** `VERITEXT AI` — *Bilingual Academic Forensics*
- **Tuyên ngôn H1 (tối đa 6 chữ):**
  - **VI:** `Chuẩn mực liêm chính học thuật.` *(6 chữ)*
  - **EN:** `Academic integrity, forensically verified.` *(4 chữ)*
- **Ngôn ngữ hiển thị:** Song ngữ **VI / EN** (Chuyển đổi tức thì qua nút HUD góc trên phải; mặc định khởi động tiếng Việt chuẩn dấu).
- **Đối tượng & Mục tiêu số 1:** Giảng viên chấm đồ án, Hội đồng bảo vệ, Nhà tuyển dụng — gây ấn tượng chuẩn biên tập tạp chí học thuật trong 5 giây đầu và dẫn thẳng vào trạm thử nghiệm thật tại `/workspace`.

---

## 2. Hệ thị giác (Visual Archetype: Editorial Minimal)

### Bảng màu chính xác (HEX)
| Vai trò | Mã màu | Mô tả |
|---|---|---|
| **Nền chính (Paper Canvas)** | `#F5F4F0` | Trắng kem giấy tạp chí, ấm và sang trọng |
| **Bề mặt phụ (Card / Band)** | `#EAE8E1` | Kem trầm tạo phân tầng không cần viền thô |
| **Chữ chính (Ink Black)** | `#111111` | Đen mực in sắc nét, tương phản > 15:1 |
| **Chữ phụ (Muted Graphite)** | `#666660` | Xám đá cho chú thích, nhãn HUD |
| **Đường kẻ mảnh (Hairline)** | `rgba(17, 17, 17, 0.12)` | Phân cách `1px` kiểu lưới biên tập |
| **Điểm nhấn 1 (Verified Human)** | `#007A4D` | Xanh ngọc lục bảo đậm — xác nhận văn bản Người viết |
| **Điểm nhấn 2 (AI / Bypass Alert)** | `#D92D20` | Đỏ son học thuật — cảnh báo AI & ký tự ngụy trang |

### Hệ Font chuẩn tiếng Việt
- **Display / H1 / Tiêu đề chương:** `Be Vietnam Pro` (Weights: `600`, `700`, `800`) — hỗ trợ đầy đủ glyph tiếng Việt, không lệch dấu.
- **Body / Nội dung ngắn:** `Be Vietnam Pro` (Weights: `400`, `500`).
- **HUD 4 góc / Thông số / Log pháp y:** `JetBrains Mono` (Weights: `400`, `500`, `600`).

### Tỷ lệ chữ & Chi tiết bề mặt
- **H1 Hero:** `clamp(3rem, 8.8vw, 8.5rem)`, `line-height: 0.92`, `letter-spacing: -0.04em`.
- **H2 Chương:** `clamp(2.25rem, 5.2vw, 5rem)`, `line-height: 0.98`, `letter-spacing: -0.03em`.
- **Nhãn 4 góc khung hình (HUD Editorial Frame):** `11px`, `uppercase`, `letter-spacing: 0.14em`, `JetBrains Mono`, `opacity: 0.6`.
- **Độ sâu bề mặt:** Lớp phủ `SVG fractalNoise` toàn màn hình (`opacity: 0.028`, `pointer-events: none`) tạo chất liệu giấy in cao cấp.

---

## 3. Tâm điểm Hero (Centerpiece — Option C: Real Product `clip-path` Expand)

Không đặt form nhập liệu hay dropzone thô lên Hero. Thay vào đó:
1. **Lớp trên Hero:** Tiêu đề H1 cực đại với **Masked Line Reveal**, phụ đề 1 dòng sắc gọn, nút CTA từ tính **"Mở Phòng Thẩm Định →"** dẫn sang `/workspace`, và 4 nhãn HUD ở 4 góc (`VERITEXT // PHÁP Y VĂN BẢN V4.0`, `VI 98.04% · EN 95.67% · 11/11 UNSEEN`, `CUỘN ĐỂ KHÁM PHÁ`, `SQL SERVER 2022 · FP16 1.80 GB`).
2. **Khung sản phẩm thu gọn ở trung tâm đáy Hero:** Bản dựng mô phỏng sắc nét giao diện **Biên bản XAI & Quét câu VeriText AI** nằm trong khung `clip-path: inset(8% 12% 8% 12% round 20px)`.
3. **Khi cuộn xuống Section 2 (`ScrollTrigger` + `pin: true`, `scrub: 1`):** Khung `clip-path` bung mượt thành `inset(0% 0% 0% 0% round 0px)` tràn 100% chiều ngang, phóng lớn phần bóc tách từng câu AI / Người viết và thanh nhãn xác suất để hội đồng nhìn rõ ngay giá trị sản phẩm thật.

---

## 4. Bản đồ 5 Section & Biên đạo Chuyển động

| # | Tên Section | Nội dung & Chức năng | Cơ chế chuyển động (Trigger / Start / End / Easing) |
|---|---|---|---|
| **0** | **Preloader & Hero** | Rèm `#F5F4F0` đếm `00 → 100` (1.0s), vén lên để lộ H1 cực đại, nút CTA từ tính sang `/workspace` & khung sản phẩm thu gọn. | `Preloader`: `clip-path: inset(0 0 100% 0)`, `power4.inOut`. `Hero H1`: `yPercent: 110 → 0`, `stagger: 0.07`, `power4.out`. |
| **1** | **Clip-Path Cinema Expand** | Khung giao diện XAI thật phóng tràn màn hình, hiển thị mẫu câu tiếng Việt & tiếng Anh được tô màu trực quan theo độ tin cậy. | `ScrollTrigger` (`trigger: #hero-expand`, `start: "top top"`, `end: "+=110%"`, `pin: true` trên desktop `>= 768px`, `scrub: 1`, `power2.out`). |
| **2** | **Chương A: Trước / Sau (Anti-Bypass & XAI)** | So sánh 2 lớp bằng thanh trượt & cuộn: Bên trái là văn bản bị chèn ký tự ẩn `Zero-Width` / `Homoglyph Cyrillic` đánh lừa detector thường; bên phải là lớp giải mã sạch & tô sáng XAI của VeriText. | `ScrollTrigger` (`start: "top 75%"`, `end: "bottom 45%"`, `scrub: 0.8`) cập nhật CSS variable `--compare-pos` trực tiếp (`0` React re-render) kết hợp thanh kéo `<input type="range">` hỗ trợ bàn phím. |
| **3** | **Chương B: 4 Tình Huống Thực Tế** | **Sticky Stacking Cards** (`82vh` mỗi thẻ):<br>1. *Lớp học & Kho nộp bài trực tuyến (Classroom Drive) hợp nhất `.ZIP` → Excel 4 sheet* (trùng lặp chéo ≥ 75%, nộp `v1→v2`, EasyOCR).<br>2. *Định tuyến Hybrid v4 (8 mô hình)* vượt `11/11` cổng Unseen Qwen2.5 & Phi-3.5 trong `1,80 GB` FP16 VRAM.<br>3. *Biên bản PDF ký số HMAC-SHA256 & QR Code* in lời phê Giảng viên.<br>4. *Đa nền tảng Web Workspace, Mobile App Expo SDK 58 (5 tab) & Chrome Extension `v3.2`* kèm Version Diff & `Ctrl + K`. | `position: sticky; top: 5vh` + `ScrollTrigger` (`scrub: true`): khi thẻ kế tiếp trượt lên, thẻ trước thu về `scale(0.92)` và giảm sáng `brightness(0.45)`. Tắt `sticky/pin` dưới `768px`. |
| **4** | **Chương E: Thông Số Thực Nghiệm v4 & CTA Cuối** | Lưới số liệu khổ lớn trên nền `#EAE8E1`: **`98.04%`** (Hybrid Blend v4 VI, FPR `3.02%`, AUC `99.83%`), **`95.67%`** (Hybrid Stacking v4 EN, FPR `1.67%`, AUC `98.74%`), **`96.83%`** (TOEFL Zero-Shot, Recall `100.00%`, AUC `99.76%`), **`11/11`** cổng Unseen PASS (`43/43` Backend + `68/68` Model + `13/13` Mobile PASS). Kết bằng CTA từ tính sang `/workspace`. | `ScrollTrigger` (`start: "top 80%"`, `once: true`) kích hoạt đếm số mượt (`power3.out`) và đường kẻ `scaleX(0 → 1)` theo `stagger: 0.08`. |

---

## 5. Cơ chế gọi tính năng lõi (Option C: Separate Workspace Route)

- **Trang chủ (`/`):** Phục vụ bản build tĩnh tối ưu từ **Vite + React 19 + TypeScript + Tailwind CSS v4 + GSAP (`@gsap/react` + `quickTo`) + Lenis** (`frontend/showcase/dist`, chia `manualChunks` không vượt 500 kB).
- **Trạm làm việc thật (`/workspace`):** Giữ nguyên toàn bộ **VeriText AI Dashboard SPA** (`frontend/web/index.html`, `style.css`, `app.js`) phục vụ qua FastAPI — bao gồm Thẩm định văn bản, EasyOCR, Chấm lớp `.ZIP`, Lịch sử SQL Server 2022, RBAC JWT/Google OAuth 2.0, Xác thực PDF QR.
- Mọi nút CTA **"Mở Phòng Thẩm Định / Open Workspace"** và **"Xem xác thực PDF QR / Thử ngay"** trên trang Showcase đều điều hướng trực tiếp sang `/workspace` (hỗ trợ đầy đủ query `?action=verify`, `?verify=VT-...`, `?action=auth`, `?tab=...`, `?lang=vi|en`).

---

## 6. Danh sách Anti-Patterns cần né

- [x] Không đặt form nhập liệu, dropzone hay thanh tìm kiếm cồng kềnh ngay giữa màn hình Hero.
- [x] Không dùng Bento Grid viền xám bo tròn giống nhau kiểu SaaS đại trà.
- [x] Không dùng gradient tím-xanh-hồng năm 2023.
- [x] Không nhồi nhét văn bản dài dòng (mỗi mô tả tối đa 2 dòng ngắn).
- [x] Không gắn `opacity: 0, y: 20` giống hệt nhau cho mọi section; mỗi section dùng đúng 1 cơ chế chuyển động chủ đạo.
- [x] Không kẹt phần tử Hero ở `opacity: 0` khi tải lại trang; luôn gọi `ScrollTrigger.refresh()` sau khi font/media tải xong.
- [x] Tắt `pin` của `ScrollTrigger` trên màn hình `< 768px` và tôn trọng `prefers-reduced-motion`.
- [x] Không xóa hay ghi đè checkpoint `backend/output/*_best.pt` hoặc làm vỡ bộ kiểm thử tự động (`43/43` Backend + `68/68` Model + `13/13` Mobile tests).
