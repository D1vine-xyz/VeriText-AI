# Kịch Bản Phỏng Vấn 5 Vòng (Dành Cho Người Chưa Có Ý Tưởng)

## Cách giao tiếp khi phỏng vấn
- Nói thẳng, ngắn gọn, không dùng từ sáo rỗng kiểu marketing.
- Ở mỗi vòng, luôn gắn nhãn **[Khuyên dùng cho dự án của bạn]** vào 1 phương án dựa trên thông tin bạn đã biết về dự án.
- Nếu người dùng trả lời "tùy bạn" hoặc "chọn giúp tôi", tự chốt phương án tối ưu nhất, giải thích ngắn trong 1 câu lý do, rồi sang thẳng vòng tiếp theo.

---

## Vòng 1: Dự án này là gì & Ai sẽ mở nó?
(Bỏ qua câu đầu nếu đã đọc rõ từ README/codebase)
1. Người mở trang web này đầu tiên là ai?
   - **A.** Nhà tuyển dụng / Giảng viên chấm đồ án (cần gây choáng trong 5 giây đầu + test được ngay).
   - **B.** Người dùng cuối / Khách hàng (cần hiểu giá trị nhanh + đăng ký/mua/dùng thử).
   - **C.** Lập trình viên / Cộng đồng open-source (cần xem kiến trúc, demo kỹ thuật, link GitHub).
2. Hành động quan trọng nhất bạn muốn họ làm trên web là gì? (VD: Thả file test model, gõ prompt thử, tải app, đặt lịch...).

## Vòng 2: Chọn "Chất" thị giác (Visual Archetype)
Đưa 4 lựa chọn đối lập rõ rệt (lấy chi tiết từ `visual-archetypes.md`):
- **A. Dark Forensic / Obsidian:** Nền đen tuyệt đối, 1–2 màu tín hiệu gắt (đỏ/xanh ngọc), cảm giác thiết bị công nghệ cao, bí ẩn, sắc lạnh.
- **B. Editorial Minimal (Trắng/Kem tạp chí):** Nền sáng tối giản kiểu Apple/Awwwards studio, chữ cực to, khoảng trống rộng, ảnh/video sắc nét đặt giữa khung.
- **C. Kinetic Brutalist / Dev-First:** Tương phản đen-trắng gắt, đường kẻ lưới mảnh `1px`, font Mono kỹ thuật, chữ chạy ngang khổ lớn, cảm giác "hàng kỹ sư làm".
- **D. Chrome & Glass 3D:** Ánh sáng khúc xạ, vật thể kim loại/thủy tinh 3D nổi khối giữa nền tối, mang hơi hướng tương lai.

## Vòng 3: Chọn "Cú đấm thị giác" ở màn hình đầu tiên (Hero)
Giải thích ngắn rằng đây là thứ quyết định 70% độ "đắt tiền" của trang:
- **A. Thuần code 100% (Three.js + GLSL Shader):** Dựng 1 vật thể 3D trừu tượng (khối cầu kim loại lỏng, trường hạt, sóng địa hình...) uốn lượn theo chuột và dữ liệu thật của app. Không cần chuẩn bị file ngoài.
- **B. Video 3D điện ảnh tua theo thanh cuộn (Khuyên dùng nếu muốn giống MotionSites nhất):** Tôi viết sẵn prompt để bạn tạo 1 video 5 giây bằng Kling AI/Veo/Runway, rồi tách thành chuỗi ảnh WebP tua mượt 60fps khi cuộn chuột.
- **C. Ảnh/Video giao diện sản phẩm thật mở rộng (`clip-path`):** Phù hợp nếu bạn đã có ảnh chụp/video quay màn hình sản phẩm cực nét muốn khoe trực diện.

## Vòng 4: Đặt tính năng thật của dự án ở đâu?
Giải thích ngắn: *Đặt form nhập liệu hay khung upload ngay giữa Hero sẽ phá hỏng toàn bộ cảm giác điện ảnh.*
- **A. Full-screen Overlay (Khuyên dùng cho công cụ AI/Demo):** Hero luôn thoáng sạch; bấm nút nổi ở đáy màn hình sẽ bung lớp kính mờ kín 100% màn hình để dùng tính năng thật, giữ nguyên vật thể 3D chạy phía sau.
- **B. Trạm tương tác riêng ở Section 2:** Hero dùng để tạo ấn tượng và kể câu chuyện; cuộn 1 nhịp xuống là vào thẳng khu vực tương tác.
- **C. Không có form phức tạp:** Chỉ cần các nút chuyển hướng (Live Demo, GitHub, Tải xuống) kèm hiệu ứng từ tính.

## Vòng 5: Chốt kịch bản cuộn (3–4 chương) & Ngôn ngữ
1. Ngôn ngữ hiển thị: Tiếng Việt, Tiếng Anh, hay Song ngữ?
2. Chọn 3 chương muốn kể khi người dùng cuộn xuống (chọn 3 trong danh sách hoặc thêm ý riêng):
   - **So sánh Trước / Sau** (Clip-path quét ngang hoặc phóng to toàn màn hình).
   - **3 tình huống thực tế** (Sticky Stacking Cards xếp chồng có chiều sâu).
   - **Giải phẫu cách hệ thống hoạt động** (Pin màn hình + cuộn đến đâu giải thích từng bước đến đó).
   - **Kho mẫu thử 1 chạm** (Bấm vào mẫu là tự cuộn lên và chạy demo thật).
   - **Thông số hiệu năng & Kiến trúc lõi** (Số lớn chạy đếm + lưới tối giản).