---
name: thesis-architect
description: >-
  Phỏng vấn định hình nghiệp vụ từng bước, thiết kế lược đồ CSDL (ERD), ma trận
  phân quyền RBAC, đặc tả REST API và chia lộ trình triển khai theo từng đợt có
  điểm dừng chờ duyệt (PROJECT_SPEC.md). Kích hoạt khi bắt đầu đồ án mới, thêm
  phân hệ lớn, thiết kế lại kiến trúc/database hoặc khi người dùng muốn lập kế
  hoạch hoàn thiện đồ án bài bản.
---

# Kiến Trúc Sư Đồ Án Thực Chiến (`thesis-architect`)

Mục tiêu của skill này là biến một ý tưởng đề tài (dù mới có tên đề tài hay đã có sẵn một phần code) thành bản thiết kế kỹ thuật chặt chẽ, đúng chuẩn bảo vệ đồ án đại học và triển khai theo từng đợt kiểm soát được 100%.

## Luật tối thượng
1. **ĐỌC CODEBASE TRƯỚC KHI HỎI:** Nếu thư mục dự án đã có sẵn code, schema DB, `README.md` hoặc `AGENTS.md`, tự đọc trước để nắm hiện trạng; tuyệt đối không hỏi lại những gì đã có trong kho code.
2. **CẤM NHẢY VÀO CODE KHI CHƯA CHỐT SPEC:** Không viết code nghiệp vụ khi chưa xuất bản kế hoạch kiến trúc (`PROJECT_SPEC.md` hoặc đặc tả phân hệ) và nhận được xác nhận duyệt từ người dùng.
3. **HỎI TỪNG NHỊP, LUÔN CÓ GỢI Ý A/B/C:** Mỗi lượt chỉ hỏi tối đa 2 câu ngắn. Với mỗi câu hỏi, luôn đề xuất sẵn 3 phương án thực tế (`A / B / C`) kèm nhãn `(Khuyên dùng)` để người dùng chốt nhanh mà không bị bí ý tưởng.
4. **LÀM THEO ĐỢT — XONG ĐỢT NÀO DUYỆT ĐỢT ĐÓ:** Chia khối lượng công việc thành 3–4 Đợt nhỏ độc lập (mỗi đợt đều chạy và kiểm thử được ngay). Hoàn thành một đợt phải báo cáo kết quả và dừng lại chờ người dùng duyệt mới làm đợt tiếp theo.

---

## Quy trình 4 bước bắt buộc

### Bước 1: Phỏng vấn Khám phá Nghiệp vụ (2–3 vòng ngắn)
Làm rõ 4 yếu tố cốt lõi của mọi đồ án:
1. **Bài toán & Vai trò người dùng:** Hệ thống giải quyết nỗi đau thực tế gì? Có những nhóm tài khoản nào (ví dụ: `Admin`, `Giảng viên / Nhân viên`, `Sinh viên / Khách hàng`)?
2. **Luồng nghiệp vụ ăn điểm nhất (Core Loop):** 1–2 tính năng tạo ra sự khác biệt so với bài CRUD thông thường (ví dụ: xét duyệt nhiều bước, gợi ý thông minh, kiểm tra chéo, cảnh báo bất thường, ký xác thực QR/HMAC, xuất báo cáo chuẩn in ấn).
3. **Ngăn xếp công nghệ & Ràng buộc:** Ngôn ngữ, CSDL (SQL Server / PostgreSQL / MySQL / MongoDB), môi trường chạy thực tế trên máy cá nhân khi đi bảo vệ.

### Bước 2: Xuất Đặc tả Kỹ thuật (`PROJECT_SPEC.md`)
Đọc biểu mẫu chuẩn tại [spec-template.md](./references/spec-template.md) và tạo file `PROJECT_SPEC.md` tại thư mục gốc dự án gồm đủ 6 phần:
1. **Tuyên ngôn Đề tài & Phạm vi:** Mục tiêu cốt lõi, đối tượng sử dụng, các chỉ số đo lường hoàn thành.
2. **Lược đồ Cơ sở Dữ liệu (`Mermaid erDiagram`):** Đầy đủ bảng, khóa chính (`PK`), khóa ngoại (`FK`), ràng buộc duy nhất, cột xóa mềm/trạng thái và `created_at` / `updated_at`.
3. **Ma trận Phân quyền RBAC:** Bảng đối chiếu quyền hạn từng vai trò trên từng nhóm tài nguyên (tránh lỗi bảo mật cơ bản khi Hội đồng hỏi).
4. **Máy Trạng thái Nghiệp vụ (`Mermaid stateDiagram-v2`):** Quy định rõ các bước chuyển trạng thái hợp lệ của thực thể trung tâm (Đơn hàng / Hồ sơ / Bài nộp / Vé đặt...).
5. **Danh mục API & Tiện ích Thực tế:** Endpoint chuẩn REST, đầu vào/đầu ra, xử lý ngoại lệ và tối thiểu **1 tính năng xuất dữ liệu thực chiến** (`.XLSX` nhiều sheet, `.CSV` UTF-8 BOM hoặc biên bản `.PDF`).
6. **Lộ trình Triển khai 3–4 Đợt:** Mỗi đợt nêu rõ hạng mục Backend, Frontend, Kiểm thử cần đạt.

Sau khi ghi `PROJECT_SPEC.md`, dừng lại hỏi người dùng: *"Đặc tả kiến trúc và lộ trình đã sẵn sàng trong `PROJECT_SPEC.md`. Bạn muốn điều chỉnh mục nào hay duyệt để bắt đầu Đợt 1?"*

### Bước 3: Triển khai Từng Đợt (Vertical Slice)
Ở mỗi Đợt đã được duyệt:
- Xây dựng trọn vẹn từ CSDL -> Backend API (kèm kiểm tra RBAC & validate dữ liệu) -> Giao diện -> Kiểm thử tự động cho đúng phạm vi đợt đó.
- Cập nhật trạng thái tiến độ ngay trong `PROJECT_SPEC.md` để không bao giờ trôi ngữ cảnh giữa các phiên làm việc.

### Bước 4: Nghiệm thu Đợt & Bàn giao
Trước khi khép lại mỗi Đợt:
- Chạy lại bộ test hiện hành để đảm bảo không làm hỏng tính năng đợt trước.
- Tóm tắt ngắn gọn những gì đã làm kèm đường dẫn tới các file vừa sửa để người dùng kiểm tra trực tiếp trước khi duyệt đợt kế tiếp.
