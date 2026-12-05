---
name: qa-hardening-gate
description: >-
  Kiểm thử tự động đa lớp, bọc thép chống sập khi demo trực tiếp trước Hội đồng,
  thiết lập nhánh dự phòng ngoại tuyến (Offline Fallback) và tạo dữ liệu mẫu
  tiếng Việt thực tế. Kích hoạt trước khi commit mốc quan trọng, sau khi sửa
  API/RBAC/CSDL, hoặc khi người dùng yêu cầu test tổng thể, rà lỗi và chuẩn bị
  bảo vệ đồ án.
---

# Cổng Bọc Thép Chất Lượng & Chống Sập Demo (`qa-hardening-gate`)

Skill này ngăn chặn kịch bản tệ nhất của sinh viên làm đồ án: *"Ở nhà chạy ngon, lên bục bảo vệ bấm một nút văng lỗi 500 hoặc mất mạng phòng thi làm treo toàn bộ hệ thống."*

## 4 Chốt chặn Bắt buộc Trước Khi Đóng Gói / Commit Lớn

### 1. Bộ Kiểm thử Tự động 4 Lớp (Zero-Guesswork Testing)
Không bao giờ chỉ kiểm tra thủ công một trường hợp thuận lợi. Mọi phân hệ quan trọng phải có test tự động (`unittest` / `pytest` / `vitest` / `jest`) kiểm chứng đủ 4 lớp:
- **Lớp 1 — Luồng chuẩn (Happy Path):** Tạo mới, đọc chi tiết, cập nhật, thống kê và xuất tệp báo cáo (`.PDF`, `.XLSX`, `.CSV`) trả đúng mã HTTP và lưu bền vững vào CSDL.
- **Lớp 2 — Khóa chặt Phân quyền (RBAC & Anti-IDOR):**
  - Chưa đăng nhập gọi API bảo vệ -> bắt buộc trả `401`.
  - Tài khoản vai trò thấp gọi API của Quản trị/Giảng viên hoặc cố đọc/sửa bản ghi của người dùng khác qua ID -> bắt buộc trả `403` hoặc `404`.
- **Lớp 3 — Dữ liệu Biên & Đặc thù Tiếng Việt:**
  - Chuỗi rỗng, chỉ chứa khoảng trắng, chuỗi rất dài, tiếng Việt có dấu dựng sẵn/tổ hợp (`NFC/NFD`) và tìm kiếm không dấu.
  - Escape an toàn các ký tự đại diện trong câu lệnh tìm kiếm SQL `LIKE` (`%`, `_`, `[`).
  - Tệp tải lên rỗng (`0 byte`), sai định dạng, tên tệp chứa ký tự lạ hoặc đường dẫn nén độc hại (`Zip Slip` `../`).
- **Lớp 4 — Chống Hồi quy (Regression Gate):** Chạy lại toàn bộ suite test cũ và mới đạt **100% PASS** trước khi báo cáo hoàn tất.

Xem chi tiết danh sách các lỗ hổng hay gặp ở đồ án tại [hardening-checklist.md](./references/hardening-checklist.md).

### 2. Cơ chế Dự phòng Ngoại tuyến khi Bảo vệ (Offline / Local Fallback)
Phòng bảo vệ đồ án thường có Wi-Fi yếu, chặn cổng SMTP (`587/465`) hoặc giới hạn mạng. Do đó:
- Mọi lời gọi ra dịch vụ bên ngoài (gửi email OTP, OAuth, cổng thanh toán sandbox, API bên thứ 3) bắt buộc đặt `timeout` ngắn (`<= 5–8 giây`).
- Luôn cài đặt nhánh **Local Demo Fallback** an toàn khi chưa cấu hình khóa ngoài hoặc mất kết nối mạng (ví dụ: vẫn lưu mã OTP đã băm vào CSDL và in mã OTP rõ ràng ra terminal máy chủ cục bộ để người demo lấy mã nhập ngay trong 3 giây mà không sập luồng).
- Font chữ, icon hoặc thư viện quan trọng ưu tiên đóng gói cục bộ hoặc có fallback hệ thống để mất Internet giao diện vẫn không bị vỡ.

### 3. Dữ liệu Mẫu Thực tế & Đăng nhập Nhanh 1 Chạm
- **Cấm dữ liệu rác phản cảm:** Không để các bản ghi kiểu `test`, `abc`, `123`, `ádà`, `user1` xuất hiện trên màn hình Lịch sử hay Thống kê.
- Xây dựng script khởi tạo dữ liệu mẫu (`seed`) **idempotent** (chạy lại nhiều lần không sinh trùng bản ghi) gồm:
  - Các tài khoản demo đại diện đủ vai trò (ví dụ: Giảng viên / Quản trị & Sinh viên / Khách hàng) kèm nút điền nhanh trên màn hình đăng nhập ở môi trường phát triển.
  - Từ 15–30 bản ghi có họ tên, tiêu đề, nội dung tiếng Việt tự nhiên, phân bổ đủ các mức trạng thái và mốc ngày để biểu đồ Dashboard và bộ lọc hoạt động sống động ngay khi mở máy.

### 4. An toàn Kho Mã nguồn & Tài sản Quan trọng
- Kiểm tra `.gitignore` luôn loại trừ `.env`, mật khẩu CSDL, khóa bí mật, thư mục môi trường ảo (`venv/`, `node_modules/`), bộ nhớ đệm và file rác.
- **Quy tắc bảo vệ tài sản:** Tuyệt đối không xóa hoặc ghi đè các file trọng số mô hình đã huấn luyện (`*_best.pt`, `.onnx`, `.pkl`), bản sao lưu CSDL hoặc thư mục kết quả thực nghiệm khi chưa có xác nhận rõ ràng của người dùng.
