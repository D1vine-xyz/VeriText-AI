---
name: clean-product-ui
description: >-
  Thiết kế, nâng cấp và kiểm duyệt giao diện phần mềm phẳng, sắc nét theo chuẩn
  sản phẩm thực tế (Linear, Stripe, Shadcn), loại bỏ hoàn toàn dấu hiệu "AI
  vibecode" và emoji 3D, đảm bảo đủ 4 trạng thái tương tác và tự kiểm thử trình
  duyệt không tràn ngang. Kích hoạt khi làm mới UI, chỉnh sửa CSS/HTML/React/App
  hoặc làm đẹp giao diện đồ án.
---

# Chuẩn Giao Diện Sản Phẩm Chống "Vibecode" (`clean-product-ui`)

Skill này áp đặt kỷ luật thiết kế của các phần mềm thương mại thực thụ (SaaS / EdTech / FinTech / Enterprise) để giao diện đồ án nhìn sạch, đĩnh đạc và đáng tin cậy ngay từ cái nhìn đầu tiên của Hội đồng.

## 5 Quy tắc Thiết kế Bất khả xâm phạm

1. **CẤM TUYỆT ĐỐI EMOJI 3D TRONG GIAO DIỆN:**
   - Không dùng bất kỳ ký tự emoji màu nào (`🚀`, `✨`, `🔥`, `📊`, `🎉`, `✅`, `⚠️`, `🔍`, cờ quốc gia...) trong nút bấm, tiêu đề, thẻ KPI, nhãn trạng thái, placeholder hay toast.
   - Thay thế 100% bằng **icon SVG đường nét mảnh đồng bộ** (`viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`, `stroke-width="1.8"`) và chấm tròn trạng thái kích thước `6px–8px`.
2. **BẢNG MÀU KIỀM CHẾ & PHÂN CẤP RÕ RÀNG:**
   - Tránh xa nền gradient tím-hồng-xanh neon hoặc thẻ kính mờ lòe loẹt thiếu tương phản.
   - Chỉ sử dụng: hệ màu nền trung tính 3 lớp (`Canvas` -> `Card` -> `Subtle Hover`), viền mảnh `1px`, **1 màu nhấn chính (Accent)** nhất quán và 3 màu ngữ nghĩa (`Xanh lá: Đạt/An toàn`, `Vàng hổ phách: Cảnh báo`, `Đỏ: Lỗi/Rủi ro cao`).
   - Đọc thêm danh sách lỗi thị giác cần tránh tại [ui-anti-patterns.md](./references/ui-anti-patterns.md).
3. **TYPOGRAPHY CHUẨN DẤU TIẾNG VIỆT:**
   - Chỉ chọn các bộ font hỗ trợ đầy đủ dấu tiếng Việt không bị nhảy độ cao chữ (`Inter`, `Be Vietnam Pro`, `Plus Jakarta Sans`), kết hợp font đơn cách (`JetBrains Mono` / `Fira Code`) kèm `font-variant-numeric: tabular-nums` cho cột số tiền, tỷ lệ %, mã đơn/mã hồ sơ và ngày giờ.
4. **BẮT BUỘC ĐỦ 4 TRẠNG THÁI CHO MỌI MÀN HÌNH:**
   - `Loading`: Khóa nút bấm kèm spinner gọn hoặc hiển thị skeleton khi đang tải API (chống bấm đúp gửi trùng request).
   - `Empty`: Khi danh sách rỗng phải có khung hướng dẫn lịch sự kèm nút hành động gợi ý, không để bảng trắng trơn.
   - `Error`: Thông báo lỗi tiếng Việt rõ nguyên nhân ngay gần trường nhập; **cấm dùng `window.alert()` hay `window.confirm()`** mặc định của trình duyệt (dùng modal xác nhận phẳng riêng cho thao tác xóa/đăng xuất).
   - `Success`: Phản hồi bằng toast gọn nhẹ tự đóng hoặc cập nhật huy hiệu trạng thái ngay trên dòng dữ liệu.
5. **BỐ CỤC CHỐNG VỠ KHUNG TRÊN MÀN HÌNH LAPTOP (`1280px` – `1440px`):**
   - Thanh điều hướng trên cùng (Navbar), dải bộ lọc và bảng dữ liệu phải căn thẳng hàng, không rớt dòng lộn xộn.
   - Mọi tiêu đề cột bảng (`<th>`), nhãn trạng thái và nút hành động nhỏ phải có `white-space: nowrap`; các cột tên dài/email/tiêu đề phải đặt `max-width` + `overflow: hidden` + `text-overflow: ellipsis`.
   - Nếu có chế độ Sáng / Tối (`Light / Dark Mode`), phải kiểm tra độ tương phản của nút đang chọn (`.active`), viền ô nhập và màu thanh cuộn (`scrollbar-color`) ở cả hai chế độ.

---

## Quy trình Nghiệm thu Trực quan Bắt buộc (Self-Audit)

Sau khi chỉnh sửa giao diện, **không được báo hoàn thành ngay** mà phải thực hiện đủ 3 bước kiểm tra:
1. **Kiểm tra tĩnh:** Kiểm tra cú pháp JS/TS/Build và chạy lệnh quét đảm bảo `0` ký tự emoji 3D cũng như cân bằng ngoặc CSS.
2. **Kiểm tra trên trình duyệt thật (nếu dự án đang chạy web/app):**
   - Kiểm tra ở độ phân giải chuẩn `1440×900` (và thu thử về `1280×800` với thanh điều hướng nhiều mục).
   - Xác nhận `document.documentElement.scrollWidth <= window.innerWidth` (**0 tràn ngang**).
   - Xác nhận **0 lỗi Console** và **0 lỗi Network `4xx/5xx`** khi chuyển qua lại giữa các tab, mở modal, lọc bảng và đổi Sáng/Tối.
3. **Chụp & Tự đối chiếu:** Quan sát ảnh chụp giao diện thật để sửa ngay các chi tiết lệch dòng, chữ bị cắt cụt bất thường hoặc khoảng đệm không đều trước khi bàn giao cho người dùng.
