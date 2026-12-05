# Khung Chuẩn Báo Cáo, Slide & Chiến Thuật Phản Biện (`thesis-defense-kit`)

## 1. Cấu trúc Bố cục Báo cáo Đồ án / Khóa luận Chuẩn (4–5 Chương)
- **Mở đầu:** Lý do chọn đề tài (nêu số liệu/bối cảnh thực tế), Mục tiêu & Đối tượng nghiên cứu, Phạm vi đề tài, Ý nghĩa khoa học & thực tiễn, Bố cục khóa luận.
- **Chương 1 — Tổng quan & Cơ sở Lý thuyết:**
  - Khảo sát bài toán thực tế và phân tích ưu/nhược điểm của 2–3 hệ thống/công cụ hiện có (lập bảng so sánh trực quan để làm nổi bật khoảng trống mà đề tài giải quyết).
  - Chỉ trình bày những nền tảng lý thuyết **thực sự được sử dụng trong code** (tránh chép lý thuyết lan man không dùng tới — Hội đồng rất hay bắt lỗi này).
- **Chương 2 — Phân tích & Thiết kế Hệ thống:**
  - Xác định tác nhân (Actors) và phân rã chức năng theo vai trò.
  - Sơ đồ kiến trúc tổng thể phân tầng.
  - Sơ đồ tuần tự (`Sequence Diagram`) cho các quy trình trọng tâm.
  - Thiết kế cơ sở dữ liệu: Sơ đồ `ERD` + Bảng đặc tả chi tiết từng bảng.
- **Chương 3 — Hiện thực hóa Hệ thống & Các Kỹ thuật Trọng tâm:**
  - Môi trường cài đặt, cấu trúc thư mục mã nguồn.
  - Đi sâu giải thích 3–5 giải pháp kỹ thuật đắt giá nhất của đề tài (luồng xử lý lõi, tối ưu hóa, bảo mật, xuất báo cáo).
  - Hình chụp giao diện thực tế kèm thuyết minh ngắn gọn theo quy trình sử dụng.
- **Chương 4 — Kiểm thử, Thực nghiệm & Đánh giá Kết quả:**
  - Kịch bản và kết quả chạy bộ kiểm thử tự động (Unit / API / RBAC / E2E).
  - Số liệu đo đạc thực tế (độ chính xác, thời gian xử lý, tài nguyên CPU/RAM/VRAM tiêu thụ).
- **Kết luận & Hướng phát triển:**
  - Những kết quả chính đã đạt được (đối chiếu lại với mục tiêu ở phần Mở đầu).
  - Hạn chế hiện tại (nêu trung thực, khách quan).
  - Hướng phát triển khả thi ở giai đoạn tiếp theo (Mobile/Desktop App, triển khai Cloud/Docker, mở rộng tập dữ liệu...).

---

## 2. Khung 12 Slide Bảo vệ Gọn & Sắc (Thời lượng 10–12 phút)
1. **Trang bìa:** Tên trường/khoa, tên đề tài ngắn gọn rõ nét, GVHD, sinh viên thực hiện.
2. **Đặt vấn đề:** Nỗi đau thực tế trong 3 gạch đầu dòng ngắn + hình minh họa trực quan.
3. **So sánh Giải pháp hiện có & Mục tiêu đề tài:** Bảng ma trận dấu tích làm bật điểm mới của đồ án.
4. **Kiến trúc Tổng thể Hệ thống:** 1 sơ đồ khối lớn, sạch, nhìn 5 giây hiểu luồng dữ liệu.
5. **Thiết kế CSDL & Phân quyền:** Lược đồ ERD rút gọn các bảng cốt lõi + cơ chế bảo mật.
6. **Điểm nhấn Kỹ thuật #1 (Lõi xử lý / Thuật toán / Mô hình):** Sơ đồ luồng xử lý, không dán cả trang chữ.
7. **Điểm nhấn Kỹ thuật #2 (Tiện ích thực chiến / Chống gian lận / Xuất biên bản):** Giải pháp tạo giá trị thực tế cho người dùng.
8. **Chuyển sang Demo Trực tiếp (Slide đệm):** Liệt kê 3 kịch bản sẽ thao tác trực tiếp trên máy trong 5 phút.
9. **Kết quả Thực nghiệm & Kiểm thử:** Bảng số liệu thật + tỷ lệ pass bộ test tự động.
10. **Đánh giá Ưu điểm & Hạn chế:** Cân bằng, trung thực, thể hiện tư duy kỹ sư.
11. **Hướng phát triển Tiếp theo:** 3 bước nâng cấp cụ thể, khả thi.
12. **Lời cảm ơn & Mời Hội đồng Đặt câu hỏi:** Kèm sẵn thông tin/mã QR nếu có bản chạy thử.

---

## 3. Công thức Trả lời Phản biện 3 Bước (Ngắn — Trúng — Vững)
Khi nhận câu hỏi từ Hội đồng, luôn cấu trúc câu trả lời theo 3 nhịp trong 45–60 giây:
1. **Trả lời thẳng vào trọng tâm ngay câu đầu tiên:** *"Dạ có ạ / Dạ hiện tại hệ thống xử lý vấn đề này bằng cơ chế..."* hoặc *"Dạ trong phạm vi đồ án hiện tại em mới dừng ở mức..., chưa mở rộng sang..."* (tuyệt đối không vòng vo).
2. **Dẫn chứng bằng đúng cơ chế thật trong code:** Nêu rõ tên bảng/tên module/thuật toán và kết quả test đã kiểm chứng (ví dụ: *"Cụ thể ở tầng API em đã khóa middleware kiểm tra vai trò và có test tự động xác nhận trả mã 403..."*).
3. **Chốt mở rộng cầu thị (nếu bị hỏi điểm hạn chế):** Nêu giải pháp kỹ thuật chuẩn sẽ áp dụng nếu đưa lên môi trường sản xuất lớn (ví dụ: hàng đợi bất đồng bộ Redis/Celery, đánh chỉ mục phân mảnh, lưu trữ đối tượng S3...).
