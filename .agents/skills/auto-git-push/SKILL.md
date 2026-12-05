---
name: auto-git-push
description: >-
  Tự động commit và push từng hạng mục một (atomic commit) lên GitHub NGAY LẬP
  TỨC sau khi hoàn thành mỗi việc nhỏ hoặc mỗi lần sửa lẻ, kể cả khi một prompt
  có nhiều hạng mục cần làm liên tiếp. Không dồn nhiều thay đổi vào một commit
  cuối lượt.
---

# Tự Động Commit & Push Từng Hạng Mục Một (`auto-git-push`)

Mục tiêu của skill này là đồng bộ GitHub theo nguyên tắc **1 việc xong = 1 commit gọn = push ngay lập tức**, giúp lịch sử Git rõ ràng, dễ theo dõi và dễ khôi phục từng thay đổi nhỏ dù một prompt có nhiều đầu việc.

## Luật bắt buộc: Xong từng cái một — Push từng cái một
- **Trong prompt nhiều việc / sửa nhiều chỗ:** Chia thành từng hạng mục độc lập. Ngay khi hoàn thành và kiểm chứng xong **hạng mục #1**, lập tức `git add` đúng tệp của hạng mục #1 -> `git commit` -> `git push`, rồi mới chuyển sang làm **hạng mục #2** -> `commit` -> `push`, cứ thế tiếp diễn tới hết.
- **Không dồn cục (No Bundling):** Tuyệt đối không đợi làm xong toàn bộ 3–5 việc rồi mới gom thành 1 commit duy nhất cuối phiên.
- **Kể cả thay đổi nhỏ nhất:** Sửa 1 dòng CSS, đổi 1 nhãn chữ, fix 1 lỗi nhỏ hay cập nhật 1 file cấu hình — hễ xong và xác nhận ổn là commit & push ngay.
- **Ngoại lệ duy nhất:** Người dùng nói rõ *"đừng push / khoan commit"* cho lượt đó.

## Quy trình 4 bước cho MỖI hạng mục hoàn thành

1. **Kiểm tra nhanh phạm vi tệp (`git status -s`):**
   - Đảm bảo đang ở trong kho Git có remote `origin` và chỉ stage đúng các tệp thuộc hạng mục vừa hoàn thành (`git add <files>`).
   - Luôn loại trừ tệp nhạy cảm (`.env`, `*.key`, `kaggle.json`) và tệp nặng/rác (`*.pt`, `node_modules/`, `venv/`, `~$*.docx`).
2. **Kiểm chứng gọn trước khi đẩy:**
   - Với code (Python / JS / TS / CSS): chạy kiểm tra cú pháp hoặc bài test liên quan để chắc chắn không đẩy code lỗi lên nhánh chính.
3. **Commit & Push ngay:**
   - Tiêu đề commit tiếng Việt ngắn gọn, ghi đúng 1 việc vừa làm (ví dụ: `Sửa căn lề nút đăng nhập mobile`, `Bỏ truy vấn SQL lặp khi chấm ZIP`).
   - Thực thi `git commit -m "..." ; git push`.
   - Nếu gặp `non-fast-forward`, chạy `git pull --rebase` (khi không có xung đột) rồi `git push`; nếu có xung đột hoặc lỗi xác thực thì dừng lại báo rõ cho người dùng.
4. **Ghi nhận mã commit:**
   - Trong câu trả lời cho người dùng, liệt kê ngắn gọn danh sách từng mã commit (`<sha> — <tiêu đề>`) tương ứng với từng hạng mục đã push.
