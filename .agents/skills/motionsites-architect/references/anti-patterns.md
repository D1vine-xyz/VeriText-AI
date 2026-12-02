# Danh Sách Cấm (Anti-Patterns) — Soi Lỗi Trước Khi Bàn Giao

## Lỗi bố cục biến web thành "SaaS đại trà"
- [ ] Đặt khung Dropzone, form nhập liệu, thanh tìm kiếm hay nhóm nhiều nút bấm ngay giữa màn hình Hero.
- [ ] Dùng Bento Grid viền xám bo tròn giống nhau khắp trang kiểu template Shadcn mặc định.
- [ ] Dùng gradient tím-xanh-hồng kiểu web AI đại trà năm 2023.
- [ ] Nhồi nhét chữ giải thích dài dòng (mỗi đoạn mô tả không quá 2 dòng; ưu tiên chữ to ít từ).

## Lỗi thị giác & chuyển động "phèn"
- [ ] Dùng Canvas 2D vẽ vài đường sin đơn điệu làm nền Hero thay cho WebGL Shader hoặc Video 3D.
- [ ] Gắn cùng một kiểu hiệu ứng `opacity: 0, y: 20` fade-in đều chằn chặn cho mọi section.
- [ ] Quá 2 loại hiệu ứng lớn tranh nhau sự chú ý trong cùng 1 khung màn hình.
- [ ] Chữ tiếng Việt bị lệch dấu, lỗi nặng/nhạt do dùng sai font không hỗ trợ đủ glyph tiếng Việt.

## Lỗi kỹ thuật làm hỏng trải nghiệm
- [ ] Phần tử Hero bị chớp trắng hoặc kẹt cứng ở `opacity: 0` khi tải lại trang.
- [ ] Cuộn nhanh lên xuống làm `pin-spacer` bị lệch, đè chữ lên section bên dưới.
- [ ] Bị rò rỉ bộ nhớ WebGL (quên `dispose()` geometry/material/renderer khi unmount) hoặc lag nặng do không giới hạn `dpr`.
- [ ] Đưa tọa độ chuột vào `useState` khiến React re-render 60 lần/giây.