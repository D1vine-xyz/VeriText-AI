# 4 Khuôn Mẫu Thị Giác & Hệ Font Chuẩn

## 1. Bảng màu & Khí chất
| Archetype | Nền chính | Bề mặt phụ | Màu chữ | Màu điểm nhấn (Tối đa 2) | Phù hợp nhất với |
|---|---|---|---|---|---|
| **A. Dark Forensic** | `#050507` | `#0D0E12` | `#F4F4F6` / `#8A8A98` | `#00E599` & `#FF2A55` (hoặc `#FF4D00`) | AI, Bảo mật, Âm thanh, Phân tích dữ liệu |
| **B. Editorial Minimal** | `#F5F4F0` | `#EAE8E1` | `#111111` / `#666660` | `#111111` & 1 màu thương hiệu đậm | Portfolio, Thương hiệu, Sản phẩm tiêu dùng |
| **C. Kinetic Brutalist** | `#0A0A0A` | `#141414` | `#EDEDED` / `#787878` | `#D4FF00` (Acid Lime) hoặc `#FF3B00` | DevTool, Backend, CLI, Open-source |
| **D. Chrome & Glass 3D** | `#03040A` | `rgba(255,255,255,0.04)` | `#FFFFFF` / `#9BA1B0` | Ánh sáng khúc xạ trắng lạnh / xanh băng | 3D, Media AI, Hardware, Game |

## 2. Khóa Font (Bắt buộc hỗ trợ dấu tiếng Việt nếu dùng tiếng Việt)
Không bao giờ dùng các font chỉ có bảng mã Latin cơ bản (như Clash Display, Syne, Neue Montreal bản thiếu dấu) cho tiếng Việt. Luôn chọn trong bộ đã kiểm chứng dấu chuẩn:
- **Tiêu đề cực đại (Editorial / Display):** `Be Vietnam Pro` (ExtraBold/Black), `Bricolage Grotesque`, `Plus Jakarta Sans`, hoặc `Big Shoulders Display` (cho kiểu Brutalist chữ cao hẹp).
- **Nội dung ngắn:** `Be Vietnam Pro` hoặc `Inter`.
- **Thông số, tọa độ 4 góc, số đếm, log kỹ thuật:** `JetBrains Mono` hoặc `IBM Plex Mono`.

## 3. Tỷ lệ chữ tạo cảm giác "Đắt tiền"
- **H1 Hero:** `clamp(3rem, 10vw, 9.5rem)`, `line-height: 0.88` đến `0.94`, `letter-spacing: -0.04em`.
- **Nhãn 4 góc khung hình (HUD/Editorial Frame):** `11px`, `uppercase`, `letter-spacing: 0.14em`, font Mono, độ mờ 60%.
- **Độ sâu bề mặt nền tối:** Luôn phủ 1 lớp SVG fractalNoise cố định toàn màn hình (`opacity: 0.03`, `pointer-events: none`) để nền đen không bị phẳng lì như nhựa.

## 4. Gợi ý Vật thể 3D (Hero Centerpiece) theo loại dự án
- **Âm thanh / Giọng nói / Nhạc:** Khối cầu Ferrofluid đen lỏng biến dạng theo tần số `AnalyserNode`.
- **AI / Dữ liệu / Mạng lưới:** Trường 10.000+ hạt 3D (`Points` + Simplex noise shader) co tụ và xoáy theo con trỏ chuột.
- **Video / Thị giác máy tính / OCR:** Video 3D trừu tượng tua theo thanh cuộn kèm lưới tia quét laser mảnh.
- **Sản phẩm vật lý / 3D / Nội thất:** Chuỗi ảnh `.webp` tách từ video render 360 độ vẽ lên Canvas theo `ScrollTrigger`.