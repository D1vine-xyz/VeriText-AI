# Dàn Ý 12 Slide Bảo Vệ & Lời Nói Miệng (45 Giây / Slide) — VeriText AI v4

- **Bản thiết kế trực tuyến trên Canva (chỉnh sửa trực tiếp):** https://www.canva.com/d/ezM99A83z-9YqbI (ID: `DAHd3gSIZ7Q`)
- **Liên kết trình chiếu Canva:** https://www.canva.com/d/534oE8hmsEnUv1r
- **Bản dự phòng ngoại tuyến (PowerPoint):** `docs/Slide_Bao_Ve_VeriText_AI_v4.pptx` (xuất trực tiếp từ Canva sau khi kiểm duyệt đủ 12 slide và nhúng đủ 4 biểu đồ thực nghiệm 300 DPI).
- **Tổng thời lượng trình bày khuyến nghị:** ~`9–10 phút` thuyết trình slide + `5 phút` Demo trực tiếp trên hệ thống thật.

---

## Chi Tiết 12 Slide & 3 Ý Nói Miệng Mỗi Slide

### Slide 01 — Trang Bìa: VeriText AI v4 (30 giây)
- **Nội dung trên slide:** Tên đề tài, lõi AI `8` mô hình (`6` PLM + `2` Causal LM), thông tin sinh viên Phạm Nguyễn Hải Quân (`2380601838` — `23DTHD5` — Nhóm 14).
- **3 ý nói miệng:**
  1. Kính chào Quý Thầy Cô trong Hội đồng, em là Phạm Nguyễn Hải Quân, hôm nay em xin trình bày đồ án **VeriText AI v4**.
  2. Đây là hệ thống phát hiện văn bản do các mô hình ngôn ngữ lớn (LLM) tạo ra song ngữ Anh – Việt, kết hợp học sâu và đặc trưng thống kê để chống suy giảm trước các LLM chưa từng thấy.
  3. Toàn bộ hệ thống được thiết kế để chạy mượt hoàn toàn cục bộ trên laptop GPU phổ thông và đồng bộ trên 4 nền tảng thực tế.

### Slide 02 — Đặt Vấn Đề & 3 Khoảng Trống Nghiên Cứu (45 giây)
- **Điểm nhấn thị giác:** Con số đỏ/xanh nổi bật **`24,42%`** — Recall của bản v3 đơn mô hình trên VI Phi-3.5 S2 so với ngưỡng yêu cầu `≥ 84,00%`.
- **3 ý nói miệng:**
  1. Thực tế hiện nay sinh viên không chỉ chép thẳng ChatGPT mà còn dùng nhiều LLM mới (Qwen, Phi, Gemini...) để viết lại bài người nhằm qua mặt công cụ kiểm tra.
  2. Khi em đo thực tế bản v3 đơn mô hình trên kịch bản AI viết lại bài người tiếng Việt, Recall tụt mạnh xuống còn `24,42%` trên Phi-3.5 và `46,63%` trên Qwen2.5.
  3. Ngoài ra, máy dò thường xuyên báo oan sinh viên viết tiếng Anh không phải bản ngữ (TOEFL) và dễ bị qua mặt bằng ký tự tàng hình Zero-Width hoặc chữ Cyrillic đồng hình.

### Slide 03 — Mục Tiêu & Điểm Khác Biệt Của VeriText AI v4 (45 giây)
- **Điểm nhấn thị giác:** Bảng đối chiếu v3 (`5/11` cổng) vs v4 (`11/11` cổng, Anti-Bypass, XAI, EasyOCR, Classroom Drive hợp nhất `.ZIP`).
- **3 ý nói miệng:**
  1. Mục tiêu của phiên bản v4 là vượt trọn vẹn `11/11` cổng kiểm định trên `10.602` đầu vào thực tế ở cả tiếng Anh và tiếng Việt.
  2. Không dừng lại ở điểm xác suất, em tích hợp trọn bộ pháp y chống lách luật Anti-Bypass, giải thích XAI từng câu và OCR ngoại tuyến.
  3. Về mặt kỹ thuật phần mềm, hệ thống khép kín trọn vòng đời lớp học — từ tạo lớp, sinh viên tự kiểm tra nộp thẳng `v1→v2`, nhập `.ZIP` vào đợt nộp, bắt trùng lặp chéo đến xuất Excel 4 sheet và biên bản PDF QR.

### Slide 04 — Dữ Liệu Huấn Luyện & Luật Chống Rò Rỉ (45 giây)
- **Điểm nhấn thị giác:** 4 KPI (`12.000` EN, `15.000` VI 13 thể loại, `252` TOEFL, `10.602` đầu vào kiểm định) + 2 khối Paired Counterfactual vs Hold-Out.
- **3 ý nói miệng:**
  1. Dữ liệu người thật của em lấy 100% từ các kho báo chí và học thuật công khai trước kỷ nguyên ChatGPT (VietNews, BinhVQ, UIT-ViQuAD, DAIGT, HC3, TOEFL).
  2. Để phá thiên kiến miền, em sinh thêm dữ liệu đối chứng Paired Counterfactual trên tập Train/Val từ các họ LLM hoàn toàn độc lập như Gemma, Llama, Falcon, Granite, SmolLM2 và lọc `0%` trùng lặp SHA-256 sang tập Test.
  3. Hai họ kiểm định Unseen là Qwen2.5 và Phi-3.5 bị cách ly hoàn toàn — thậm chí bộ test an toàn còn chủ động chặn luôn Sailor2 vì Sailor2 dùng nền Qwen.

### Slide 05 — Kiến Trúc Tổng Thể Đa Nền Tảng (45 giây)
- **Điểm nhấn thị giác:** Sơ đồ 3 tầng rõ mạch: 4 giao diện (Showcase, Web Workspace, Chrome Extension v3.2, Mobile App Expo 5 tab) -> FastAPI `56` REST routes (LRU Cache & Selective GZip) -> SQL Server 2022 (`8` bảng · `25` chỉ mục nóng) + Hybrid File Storage.
- **3 ý nói miệng:**
  1. Em thiết kế hệ thống theo mô hình Thin Client: cả 4 nền tảng Showcase, Web Workspace, Chrome Extension và Mobile App Android/iOS đều gọi chung một máy chủ FastAPI.
  2. Mọi xử lý nặng gồm lõi AI v4, EasyOCR CPU, Anti-Bypass, chấm lớp `.ZIP` và xuất PDF đều tập trung ở Backend để không bị lệch logic giữa Web và Mobile.
  3. Dữ liệu lưu tập trung trên Microsoft SQL Server 2022 nên quét trên điện thoại xong mở Web là thấy lịch sử đồng bộ ngay tức thì.

### Slide 06 — Cơ Sở Dữ Liệu & Bảo Mật Phân Quyền RBAC (45 giây)
- **Điểm nhấn thị giác:** 8 bảng SQL Server (`users`, `detection_history`, `classroom_batches`, `password_reset_otps`, `courses`, `course_enrollments`, `assignments`, `assignment_submissions`) và 3 vai trò (`Khách`, `Sinh viên`, `Giảng viên`).
- **3 ý nói miệng:**
  1. CSDL chuẩn hóa thành 8 bảng cốt lõi kết hợp kho lưu tệp gốc `backend/storage/submissions/` có mã băm toàn vẹn SHA-256 và đồng bộ phê duyệt 2 chiều.
  2. Phân quyền chia 3 cấp: Khách quét nhanh; Sinh viên tham gia lớp (`VT-23D5`), tự kiểm tra nộp thẳng `v1→v2` và bị khóa chống xóa bài nộp hay xem lén điểm AI khi GV tắt hiển thị; Giảng viên tạo lớp/đợt nộp, nhập `.ZIP`, chấm duyệt và xuất Excel 4 sheet.
  3. Ở tầng bảo mật, em dùng JWT + Bcrypt + Google OAuth 2.0, khóa cứng chặn tự nâng quyền `403`, băm OTP và ký biên bản PDF bằng HMAC-SHA256.

### Slide 07 — Lõi AI Song Ngữ Hybrid Ensemble v4 (50 giây)
- **Điểm nhấn thị giác:** 2 tuyến song song EN (`BERT + RoBERTa + Longformer-1024 + GPT-2 -> HistGradientBoosting`) và VI (`PhoBERT v4.4 + Anchor + XLM-R 512 + GPT-2 VI -> VietnameseBlend`).
- **3 ý nói miệng:**
  1. Điểm mấu chốt của v4 là kết hợp song song hai nguồn tín hiệu: các PLM tinh chỉnh bắt ngữ nghĩa/phong cách và hai Causal LM gọn nhẹ trích xuất `21` đặc trưng thống kê Zero-Shot bất biến theo họ LLM.
  2. Tuyến tiếng Anh dùng `HistGradientBoosting` hiệu chuẩn `31` đặc trưng với phép ánh xạ đơn điệu ngưỡng `0,66 -> 0,50` giúp đồng nhất giao diện.
  3. Tuyến tiếng Việt dùng `VietnameseBlend` (`114` đặc trưng, trộn `25%` specialists + `75%` v4.6 kèm cổng bất thường theo độ bất ngờ GPT-2) và áp dụng Sliding-Window cho văn bản dài.

### Slide 08 — Kết Quả Thực Nghiệm: Bước Nhảy 5/11 -> 11/11 Cổng PASS (60 giây)
- **Điểm nhấn thị giác:** 2 biểu đồ thực nghiệm 300 DPI thật (`v4_11_gates_comparison.png` & `v4_ablation_and_fpr.png`) + 3 số nổi bật (`96,83%` TOEFL, `99,83%` EN S1, `84,90%` VI Qwen S2).
- **3 ý nói miệng:**
  1. Trên cùng bộ kiểm định `10.602` đầu vào chạy CUDA FP16, v4 vượt trọn vẹn `11/11` cổng so với `5/11` của v3.
  2. Ở tiếng Anh, tỷ lệ báo oan FPR giảm mạnh từ `6,33%` xuống còn `1,67%`, giúp bài luận người học TOEFL nhảy vọt từ `83,33%` lên `96,83%` (`+13,50%`).
  3. Ấn tượng nhất là tuyến tiếng Việt Unseen S2: Qwen2.5 tăng từ `46,63%` lên `84,90%` và Phi-3.5 tăng mạnh hơn `60` điểm phần trăm từ `24,42%` lên `84,64%`, trong khi tập gốc vẫn giữ `98,04%`.

### Slide 09 — Phân Tích Theo Miền & Tối Ưu Tài Nguyên RTX 3050 FP16 (50 giây)
- **Điểm nhấn thị giác:** Heatmap theo 7 miền EN / 13 thể loại VI + biểu đồ VRAM/Độ trễ (`1,80 GB` VRAM, `24,96s` load, `0,50–1,84s` latency).
- **3 ý nói miệng:**
  1. Bản đồ nhiệt cho thấy v4 kéo đều độ nhạy trên đa số thể loại báo chí, pháp luật, sách tri thức; chỉ còn vài miền đặc thù như thơ truyền thống (`65,4%` Phi S2) là thách thức tự nhiên.
  2. Để chạy đủ 8 mô hình trên laptop RTX 3050 chỉ có `4 GB` VRAM, em giữ mô hình trên RAM CPU và nạp tuần tự từng mô hình lên GPU bằng FP16 dưới khóa `_DEVICE_LOCK`, đồng thời ép EasyOCR chạy CPU.
  3. Kết quả đo `nvidia-smi` mỗi `100ms` cho đỉnh toàn GPU chỉ `1,80 GB` (dưới trần `2,50 GB`), thời gian chấm thực tế từ `0,50` đến `1,84` giây kể cả bài dài `1.288` từ.

### Slide 10 — Trình Diễn Thực Tế: Kịch Bản Demo 5 Phút (30 giây — Slide đệm chuyển sang Demo)
- **Điểm nhấn thị giác:** 3 thẻ mốc thời gian `0:40–1:45`, `1:45–2:45`, `2:45–5:00` với đúng các con số mẫu đã kiểm chứng.
- **3 ý nói miệng:**
  1. Sau đây em xin chuyển sang màn hình máy thật để trình diễn trực tiếp 3 luồng nghiệp vụ trong 5 phút.
  2. Đầu tiên là trình diễn **8 thể loại kiểm tra AI** (Nghiên cứu khoa học 30% vs Bài văn/Văn học 65%), quét Unseen LLM và bóc trần bài gài `17` ký tự tàng hình + quét ảnh qua EasyOCR.
  3. Cuối cùng là luồng khép kín Classroom Drive lớp `23DTHD5` (`VT-23D5`): sinh viên nộp thẳng `v1→v2`, giảng viên nhập lô `.ZIP` `7` sinh viên, phát hiện cặp sao chép chéo `86,0%`, phê duyệt đồng bộ 2 chiều, xuất Excel 4 sheet và kiểm chứng biên bản PDF QR HMAC-SHA256.

### Slide 11 — Đánh Giá Khách Quan, Hạn Chế & Hướng Phát Triển (45 giây)
- **Điểm nhấn thị giác:** 3 cột cân đối: *Ưu điểm* / *Hạn chế trung thực* / *Hướng phát triển*.
- **3 ý nói miệng:**
  1. Bên cạnh kết quả `11/11` cổng và tối ưu tài nguyên `1,80 GB` VRAM, em xin nêu thẳng 3 giới hạn trung thực của đề tài.
  2. Dù Qwen2.5 và Phi-3.5 không vào tập huấn luyện hay hiệu chuẩn, nhóm đã quan sát điểm số trên bộ này qua nhiều vòng phát triển `v4.0–v4.6`, ngoài ra văn bản dưới `30` từ và thơ truyền thống vẫn có độ dao động cao hơn.
  3. Hướng phát triển sắp tới là bổ sung tập Unseen hoàn toàn mới từ các LLM thương mại đời mới, mở rộng bài toán văn bản pha trộn Người+AI và đóng gói Docker kết hợp hàng đợi Redis/Celery.

### Slide 12 — Tổng Kết & Cảm Ơn Hội Đồng (25 giây)
- **Điểm nhấn thị giác:** 4 thẻ số ấn tượng (`11/11` cổng Unseen, `98,04%` VI / `95,67%` EN, `1,80 GB` VRAM, `51/51` Backend · `68/68` Model · `16/16` Mobile PASS).
- **3 ý nói miệng:**
  1. Tóm lại, VeriText AI v4 đã giải quyết trọn vẹn bài toán phát hiện văn bản AI song ngữ bền vững với `11/11` cổng đạt chuẩn, `1,80 GB` VRAM và `100%` bài kiểm thử tự động vượt qua.
  2. Em xin chân thành cảm ơn Giảng viên hướng dẫn và Quý Thầy Cô trong Hội đồng đã lắng nghe phần trình bày.
  3. Em rất mong nhận được các câu hỏi phản biện và góp ý từ Quý Thầy Cô ạ!
