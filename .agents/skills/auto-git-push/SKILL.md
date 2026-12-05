---
name: auto-git-push
description: >-
  Tự động kiểm tra thay đổi, commit với tiêu đề tiếng Việt súc tích và push lên
  GitHub ngay sau khi hoàn thành bất kỳ tác vụ chỉnh sửa code, giao diện, cấu
  hình hay tài liệu nào (kể cả thay đổi nhỏ nhất). Kích hoạt cuối mỗi lượt thực
  hiện thay đổi tệp trong thư mục có Git.
---

# Tự Động Commit & Push Lên GitHub (`auto-git-push`)

Mục tiêu của skill này là giữ cho kho GitHub luôn đồng bộ tức thì sau **mỗi hạng mục hoàn thành** (dù lớn hay nhỏ), không để sót thay đổi cục bộ hoặc quên đồng bộ giữa các phiên làm việc.

## Khi nào kích hoạt
- Ngay sau khi hoàn thành bất kỳ yêu cầu nào có tạo mới, chỉnh sửa hoặc xóa tệp trong một kho Git (sửa 1 dòng CSS/JS, sửa bug nhỏ, cập nhật tài liệu, thêm skill, tối ưu code...).
- **Ngoại lệ duy nhất:** Người dùng ra lệnh rõ *"chưa commit / đừng push vội"* hoặc yêu cầu chờ duyệt trước khi chốt.

## Quy trình 4 bước bắt buộc trước khi kết thúc lượt trả lời

1. **Kiểm tra trạng thái Git & Remote:**
   - Chạy `git status -s` và `git remote -v`. Nếu thư mục không phải Git repo hoặc chưa có remote `origin`, bỏ qua bước push và thông báo ngắn gọn.
   - Nếu `git status -s` rỗng (không có thay đổi nào mới), không cần tạo commit rỗng.
2. **Rà soát an toàn tệp chuẩn bị đẩy:**
   - Đảm bảo không vô tình stage tệp nhạy cảm (`.env`, khóa API, `*.key`, `kaggle.json`) hoặc tệp nặng/rác (`*.pt`, `node_modules/`, `venv/`, `~$*.docx`).
   - Nếu có sửa code (Python / JS / TS), xác nhận đã chạy kiểm tra cú pháp hoặc test tương ứng đạt chuẩn trước khi commit.
3. **Commit & Push tức thì:**
   - Stage đúng các tệp vừa thực hiện cho yêu cầu hiện tại (`git add <files>`).
   - Đặt message commit tiếng Việt ngắn gọn, nêu rõ đúng việc vừa làm (ví dụ: `Sửa căn lề nút đăng nhập trên mobile`, `Tối ưu truy vấn SQL lấy lịch sử`).
   - Chạy `git commit -m "..." ; git push`.
   - Nếu `git push` báo lỗi do remote có commit mới (`non-fast-forward`), kiểm tra `git status` rồi `git pull --rebase` (chỉ khi an toàn không xung đột) và push lại; nếu có xung đột hoặc lỗi xác thực thì dừng lại báo rõ cho người dùng.
4. **Báo cáo ngắn gọn khi bàn giao:**
   - Luôn đính kèm mã commit ngắn (`git log -n 1 --oneline`) và nhánh vừa push ở cuối câu trả lời để người dùng nắm được kho GitHub đã đồng bộ.
