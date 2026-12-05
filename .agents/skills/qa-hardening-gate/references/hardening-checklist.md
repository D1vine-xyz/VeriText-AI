# Checklist Rà Lỗi Thực Chiến Trước Ngày Bảo Vệ (`qa-hardening-gate`)

## 1. 10 Lỗi "Chết Người" Khi Lên Bục Demo & Cách Chặn
1. **Thứ tự khai báo Route bị đè (FastAPI / Express / NestJS):**
   - Các đường dẫn tĩnh như `/items/export` hoặc `/items/summary` bắt buộc đặt **TRƯỚC** đường dẫn động `/items/{item_id}` để tránh lỗi `422 Unprocessable Entity` (ép kiểu `"export"` sang số nguyên).
2. **Lỗi Encoding Tiếng Việt khi Xuất CSV / PDF:**
   - Xuất `.CSV` cho Microsoft Excel trên Windows bắt buộc ghi kèm **UTF-8 BOM (`\ufeff`)** ở đầu file để mở lên không bị lỗi font chữ tượng hình.
   - Xuất `.PDF` bắt buộc nhúng font Unicode TrueType (`Arial`, `DejaVuSans`, `Roboto`...) thay vì font mặc định `Helvetica` của ReportLab/PDFKit.
3. **UTF-8 BOM ở đầu tệp `.TXT` tải lên:**
   - Tệp lưu từ Windows Notepad thường có ký tự `\ufeff` ở vị trí `0` — cần lột sạch ở bước tiền xử lý để không làm sai lệch bộ phân tích văn bản hoặc parser JSON/CSV.
4. **Chia cho 0 khi Bảng Dữ liệu Rỗng:**
   - Khi tài khoản mới đăng ký chưa có bản ghi nào (`total = 0`), mọi phép tính tỷ lệ trung bình, phần trăm tăng trưởng và biểu đồ phải trả về `0.0` êm ái thay vì `ZeroDivisionError` / `NaN%`.
5. **Bấm đúp Nút Gửi (Double Submit):**
   - Khóa `button.disabled = true` trong khối `try ... finally` ngay khi bắt đầu gọi `fetch` để tránh tạo 2 bản ghi giống hệt nhau hoặc trừ tiền/chấm điểm 2 lần.
6. **Rò rỉ Kết nối hoặc Khóa File Tạm trên Windows:**
   - Trên Windows, `NamedTemporaryFile` hoặc file giải nén `.ZIP` phải đóng file handle trước khi đọc lại hoặc xóa trong khối `finally` (`shutil.rmtree(..., ignore_errors=True)`).
7. **Lệch Múi giờ (`UTC` vs `UTC+7`):**
   - Thống nhất định dạng thời gian lưu trữ và hiển thị (`dd/MM/yyyy HH:mm`) để bộ lọc *"Từ ngày — Đến ngày"* không bỏ sót bản ghi vừa tạo trong ngày hôm nay.
8. **Mật khẩu & Mã xác thực lưu dạng rõ (Plaintext):**
   - Mật khẩu phải băm bằng `bcrypt` / `argon2`; mã OTP đặt lại mật khẩu và mã chống giả mạo biên bản phải băm/ký bằng `HMAC-SHA256` kèm thời hạn hết hạn rõ ràng.
9. **Không giới hạn Kích thước Upload:**
   - Kiểm tra dung lượng tối đa ngay khi đọc luồng tải lên để tránh tràn RAM máy cá nhân khi thử nghiệm tệp lớn.
10. **Tài nguyên Trình duyệt Bị Cache Cũ:**
    - Khi cập nhật `style.css` hoặc `app.js` tĩnh, luôn tăng tham số phiên bản (`?v=...`) trong `index.html` để trình duyệt nạp ngay bản mới nhất mà không cần xóa lịch sử duyệt web.
