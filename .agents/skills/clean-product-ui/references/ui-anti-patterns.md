# Checklist Chống "Vibecode" & Quy Chuẩn Chi Tiết UI (`clean-product-ui`)

## 1. Các dấu hiệu "AI Vibecode" bị cấm tuyệt đối
- Rải emoji màu (`🚀`, `🎯`, `💡`, `🔒`, `📈`, `✨`) ở đầu mỗi tiêu đề thẻ hoặc bên trong `<button>`.
- Dùng 4–5 màu cầu vồng khác nhau cho 4 thẻ thống kê KPI cạnh nhau (thay vào đó: giữ nền thẻ đồng nhất, chỉ nhấn màu ở chấm trạng thái hoặc con số thực sự cần cảnh báo).
- Bo góc quá đà thiếu nhất quán (trộn lẫn `border-radius: 32px` với `4px` lung tung). Quy chuẩn khuyên dùng:
  - Hộp thoại / Thẻ chính (Modal, Main Card): `12px – 16px`
  - Thẻ phụ / Ô nhập / Nút bấm chuẩn: `8px – 10px`
  - Nhãn trạng thái nhỏ (Badge / Pill): `6px` hoặc `999px` (đồng nhất toàn hệ thống)
- Viết chữ hoa toàn bộ (`UPPERCASE`) cho những câu mô tả dài gây khó đọc (chỉ dùng `uppercase` cỡ `11px` + `letter-spacing: 0.04em` cho nhãn nhóm ngắn 2–3 từ).
- Để thanh cuộn trắng chói mặc định của trình duyệt đè lên hộp thoại nền tối (`Dark Mode`) — luôn thêm `scrollbar-width: thin; scrollbar-color: rgba(148,163,184,0.35) transparent;`.

## 2. Quy chuẩn Bảng Dữ liệu & Bộ lọc (ơi dễ vỡ giao diện nhất khi bảo vệ)
- Cột số thứ tự, Mã ID, Ngày tạo, Trạng thái, Điểm/Số tiền: căn lề nhất quán, dùng `tabular-nums` để các hàng thẳng tắp từ trên xuống dưới.
- Thanh bộ lọc có nhiều hơn 4 điều kiện (Từ khóa + Danh mục + Trạng thái + Từ ngày/Đến ngày + Nút Xuất Excel): tách thành **2 hàng có cấu trúc rõ ràng** hoặc nhóm gọn kèm nút `Đặt lại bộ lọc` chỉ hiện khi đang có bộ lọc kích hoạt.
- Menu thả xuống (`.dropdown-menu`, datepicker) nằm trong thẻ có bo góc: kiểm tra kỹ `overflow: visible` trên thẻ cha để menu xổ xuống không bị cắt mất nửa dưới.

## 3. Tiện ích Trải nghiệm Cộng điểm Lớn cho Đồ án
- Phím tắt hữu ích có chú thích `<kbd>` tinh tế (`Ctrl + K` mở bảng tìm lệnh nhanh, `Ctrl + Enter` gửi biểu mẫu chính, `Esc` đóng mọi hộp thoại đang mở).
- Nút **Sao chép nhanh 1 chạm** hoặc **Tải dữ liệu mẫu** giúp thao tác thử nghiệm trên lớp/hội đồng diễn ra chỉ trong 2 giây.
