---
name: thesis-defense-kit
description: >-
  Trích xuất trực tiếp kiến trúc, sơ đồ ERD/Sequence/Flowchart (Mermaid), bảng
  đặc tả module và số liệu thực nghiệm thật từ codebase để viết quyển báo cáo
  đồ án/khóa luận, dựng dàn ý slide thuyết trình, kịch bản demo 5 phút và bộ 15
  câu hỏi phản biện Hội đồng. Kích hoạt khi người dùng viết báo cáo, vẽ sơ đồ
  chương 2-3-4, làm slide hoặc chuẩn bị bảo vệ đồ án.
---

# Bộ Công Cụ Báo Cáo Luận Văn & Phản Biện Hội Đồng (`thesis-defense-kit`)

Skill này giúp chuyển hóa toàn bộ công sức lập trình trong kho mã nguồn thành cuốn báo cáo học thuật chặt chẽ, slide thuyết trình súc tích và sự chủ động tuyệt đối trước mọi câu hỏi xoáy của Hội đồng chấm đồ án.

## Nguyên tắc Vàng: Trung thực Tuyệt đối với Code Thật
1. **ĐỌC TỪ MÃ NGUỒN & FILE KẾT QUẢ THẬT:** Trước khi sinh bất kỳ sơ đồ, bảng biểu hay nhận xét thực nghiệm nào, bắt buộc đọc trực tiếp các tệp định nghĩa CSDL, API, thuật toán và các tệp kết quả kiểm thử/đánh giá (`.json`, `.csv`, kết quả chạy test) hiện có trong dự án.
2. **CẤM BỊA HOẶC SUY ĐOÁN SỐ LIỆU:** Không bao giờ tự nghĩ ra độ chính xác, thời gian phản hồi, số lượng bảng hay số lượng test. Mọi con số nêu ra phải trích dẫn kèm đường dẫn file thực tế.
3. **VĂN PHONG HỌC THUẬT TIẾNG VIỆT CHUẨN MỰC:** Diễn đạt khách quan, rõ ràng, thuật ngữ chuyên ngành thống nhất (không dùng ngôn ngữ quảng cáo phô trương kiểu *"siêu việt"*, *"hoàn hảo tuyệt đối"*).

---

## 4 Gói Đầu ra Phục vụ Báo cáo & Bảo vệ

Đọc khung cấu trúc chi tiết tại [report-and-defense-structure.md](./references/report-and-defense-structure.md) và cung cấp đúng gói mà người dùng đang cần:

### Gói 1: Hệ thống Sơ đồ Kỹ thuật từ Codebase Thật (`Mermaid`)
Sinh mã `Mermaid` chuẩn cú pháp (bọc ngoặc kép cho nhãn có ký tự đặc biệt, không dùng thẻ HTML trong nhãn) để dán thẳng vào báo cáo hoặc xuất ảnh nét cao:
- **Sơ đồ Kiến trúc Tổng thể (`flowchart TB` / `LR`):** Thể hiện rõ tầng Giao diện, tầng API & Bảo mật, tầng Xử lý Nghiệp vụ / Mô hình và tầng Lưu trữ.
- **Lược đồ Thực thể Liên kết (`erDiagram`):** Khớp chính xác 100% tên bảng, cột khóa chính/ngoại và kiểu dữ liệu thực tế trong code.
- **Sơ đồ Tuần tự (`sequenceDiagram`):** Mô tả chi tiết 3–4 luồng chức năng giá trị nhất (bao gồm cả bước kiểm tra JWT/RBAC, truy vấn CSDL và trả kết quả).
- **Sơ đồ Phân rã Chức năng theo Vai trò:** Dành cho Chương Phân tích & Thiết kế hệ thống.

### Gói 2: Nội dung Các Chương Báo cáo & Bảng Đối chứng Thực nghiệm
- Tổng hợp bảng mô tả các bảng CSDL (Tên trường, Kiểu dữ liệu, Ràng buộc, Ý nghĩa).
- Tổng hợp bảng đặc tả các API chính và giải thích chi tiết các thuật toán / kỹ thuật khó nhất đã cài đặt (kèm chỉ dẫn file & dòng code để sinh viên dễ tra cứu khi thầy cô yêu cầu mở code xem trực tiếp).
- Tổng hợp bảng kết quả kiểm thử tự động (số test pass, thời gian chạy, các kịch bản biên đã vượt qua) và bảng đánh giá hiệu năng / độ chính xác (nếu là đồ án AI/Data/Hệ thống lớn).

### Gói 3: Dàn ý Slide Bảo vệ (10–12 Slide) & Kịch bản Demo 5 Phút
- Cô đọng toàn bộ đề tài vào 10–12 slide ít chữ, giàu sơ đồ và số liệu trực quan (mỗi slide ghi rõ: *Tiêu đề — Hình/Bảng cần đặt lên slide — 3 ý nói miệng trong 45 giây*).
- Thiết kế **Kịch bản Demo Trực tiếp 5 phút** theo trình tự không có giây chết:
  1. *Phút 0:00 – 0:45:* Mở màn ấn tượng & đặt bối cảnh bài toán.
  2. *Phút 0:45 – 3:00:* Thực hiện luồng nghiệp vụ trung tâm với dữ liệu chuẩn bị sẵn 1 chạm.
  3. *Phút 3:00 – 4:15:* Trình diễn tính năng ăn điểm mở rộng (đối chiếu chéo, kiểm tra quyền theo vai trò, xuất biên bản PDF/Excel và kiểm chứng).
  4. *Phút 4:15 – 5:00:* Mở màn hình Thống kê tổng hợp & chốt giá trị thực tiễn.

### Gói 4: Bộ 15 Câu hỏi Phản biện "Sát sườn" Kèm Đáp án Chuẩn Kỹ thuật
Tự rà soát chính codebase hiện tại để tìm ra những chỗ giảng viên phản biện chắc chắn sẽ xoáy vào, chia làm 3 nhóm (5 câu mỗi nhóm):
1. **Nhóm Lý giải Thiết kế:** Tại sao chọn công nghệ/kiến trúc/mô hình này thay vì các phương án phổ biến khác?
2. **Nhóm Độ sâu Kỹ thuật & Bảo mật:** Cơ chế phân quyền, chống giả mạo, xử lý lỗi biên, hiệu năng khi quy mô dữ liệu lớn hoạt động cụ thể ở hàm nào trong code?
3. **Nhóm Giới hạn Thực tế & Hướng phát triển:** Nhận diện trung thực những điểm hiện tại còn giới hạn trên quy mô đồ án và hướng dẫn cách trả lời cầu thị, thuyết phục, nối mượt vào phần *"Hướng phát triển tiếp theo"*.
