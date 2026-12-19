# Cẩm Nang Demo Trực Tiếp 5 Phút & 15 Câu Hỏi Phản Biện Hội Đồng — VeriText AI v4

> Tài liệu chuẩn hóa theo bộ quy chuẩn `thesis-defense-kit` và `qa-hardening-gate`. Mọi số liệu, tên hàm, đường dẫn tệp và kết quả quét mẫu đều trích xuất trực tiếp từ mã nguồn thực tế, `backend/output/v4_final_full_dual_unseen_gate.json`, `backend/output/v4_runtime_fp16.json`, `backend/output/v4_phase6_qa.json` và `docs/demo_samples/DEMO_RESULTS_V4.json`.

---

## 1. Bộ Dữ Liệu Mẫu Demo Đã Kiểm Chứng Với Engine AI v4 (`docs/demo_samples/`)

Tất cả các tệp mẫu dưới đây đều có nguồn gốc học thuật/báo chí rõ ràng (không dùng văn bản rác), đã chạy kiểm chứng trực tiếp trên bộ trọng số sản xuất **VeriText AI v4** (CUDA FP16, RTX 3050 Laptop):

### 1.1. Danh mục 8 tệp kiểm thử đơn lẻ (`DEMO_RESULTS_V4.json`)

| Tệp mẫu | Mục đích trình diễn | Ngôn ngữ / Nguồn | Độ dài | Kết quả thực đo v4 | Độ trễ |
| --- | --- | --- | ---: | --- | ---: |
| `01_vi_human_thuc_te.txt` | Đối chứng bài **Người thật viết** tiếng Việt | VI — `VietNews (2019)` | 186 từ | **3,01% AI** — `Human-written` (Rất cao) | 3,77s (lượt đầu ấm máy) |
| `02_vi_ai_unseen_qwen25.txt` | Bắt bài **Unseen LLM S2** (Qwen2.5 viết lại bài người) | VI — `Qwen2.5-1.5B` (Hold-Out) | 131 từ | **97,63% AI** — `AI-generated` (Rất cao) | 1,63s |
| `03_en_human_toefl.txt` | Chứng minh **không báo oan sinh viên ESL** | EN — `TOEFL Human` | 187 từ | **1,48% AI** — `Human-written` (Rất cao) | 0,84s |
| `04_en_ai_unseen_phi35.txt` | Bắt bài **Unseen LLM S2** (Phi-3.5 viết lại bài người) | EN — `Phi-3.5-mini` (Hold-Out) | 226 từ | **99,04% AI** — `AI-generated` (Rất cao) | 0,64s |
| `05_vi_anti_bypass_zero_width.txt` | Khoe **Anti-Bypass** bóc trần ký tự tàng hình + Homoglyph | VI — Gài 17 Zero-Width + 11 Cyrillic | 131 từ | **CẢNH BÁO LÁCH LUẬT** -> Khôi phục sạch & chấm **97,63% AI** | 1,56s |
| `06_vi_scan_ocr_demo.png` | Khoe **EasyOCR ngoại tuyến (CPU)** đọc ảnh chụp tài liệu | VI — Ảnh PNG 1280px | 140 từ OCR | Trích xuất sạch -> **89,02% AI** (`AI-generated`) | ~4s (CPU OCR) |
| `07_en_compare_v1_ai_rewrite.txt` vs `08_en_compare_v2_human_orig.txt` | Khoe **So sánh 2 phiên bản** (`/api/v1/compare`) | EN — Bản AI viết lại vs Bản gốc người viết | 226 từ | Bản v1: **99,04% AI** -> Bản v2: **2,45% AI** (giảm **-96,59%**) | ~1,3s |

### 1.2. Gói chấm lớp hàng loạt `Lop_K16_TieuLuan_Demo_v4.zip` (7 sinh viên, đủ 3 mức rủi ro + Anti-Bypass + Trùng lặp chéo)

> Lưu ý: Dùng **`Lop_K16_TieuLuan_Demo_v4.zip`** cho buổi bảo vệ (thay cho bản `Lop_K16_TieuLuan_Demo.zip` cũ từ tháng 11). Tất cả 7 tệp bên trong đều đã qua kiểm định trực tiếp bằng v4:

| STT | Tệp bài nộp trong `.ZIP` | Ngôn ngữ | Điểm AI (v4) | Mức rủi ro | Anti-Bypass | Nhãn kết luận |
| ---: | --- | :---: | ---: | :---: | :---: | --- |
| 1 | `22110001_Nguyen_Van_An_TuViet_VI.docx` | VI | **33,72%** | `safe` | Không | `Human-written` |
| 2 | `22110002_Tran_Thi_Binh_HocThuat_VI.docx` | VI | **46,81%** | `moderate` | Không | `Human-written` (Vùng xem xét) |
| 3 | `22110003_Le_Hoang_Cuong_UnseenQwen_VI.docx` | VI | **96,84%** | `high` | Không | `AI-generated` |
| 4 | `22110004_Pham_Minh_Duc_LachLuat_VI.docx` | VI | **97,12%** | `high` | **Có cảnh báo** | `AI-generated` |
| 5 | `22110005_Vo_Quoc_Huy_TOEFL_Human_EN.pdf` | EN | **2,18%** | `safe` | Không | `Human-written` |
| 6 | `22110006_Dang_Khanh_Linh_UnseenPhi_EN.pdf` | EN | **98,63%** | `high` | Không | `AI-generated` |
| 7 | `22110007_Hoang_Minh_Tam_SaoChep_VI.txt` | VI | **96,86%** | `high` | Không | `AI-generated` |

- **Phát hiện sao chép chéo tự động (`detect_cross_student_similarity`):** Hệ thống tự gắn cờ **1 cặp bài trùng lặp cao (`86,0%` tương đồng, `98` từ khớp chung)** giữa `22110003 Le Hoang Cuong` và `22110007 Hoang Minh Tam`.

---

## 2. Checklist Bọc Thép Trước Giờ G (`qa-hardening-gate`)

Thực hiện đủ 6 bước này **15 phút trước khi bước lên thuyết trình** để triệt tiêu 100% rủi ro treo máy hoặc lỗi mạng phòng bảo vệ:

1. **Khởi động Microsoft SQL Server 2022:** Kiểm tra dịch vụ `MSSQLSERVER` đang ở trạng thái `Running`, chạy nhanh `view_sql.bat` để xác nhận CSDL `VeriTextAI` kết nối ổn định và lịch sử sạch (không còn các bản ghi rác kiểu `test/abc`).
2. **Bật Server & Warm-up 8 mô hình AI trước (bắt buộc):**
   - Nhấp đúp `start_server.bat` (mất khoảng **`25 giây`** để nạp 8 mô hình v4 lên RAM + khởi tạo CUDA FP16).
   - Mở `http://localhost:8000/api/v1/health` xác nhận trả về `"status": "healthy"`, `"engine": "hybrid_v4"`, đủ `8` mô hình v4.
   - Bấm quét nháp 1 câu EN và 1 câu VI trên `/workspace` để CUDA biên dịch kernel trước (lúc demo sẽ phản hồi chỉ còn **`0,5s – 1,8s`**).
3. **Kiểm tra tài khoản demo 1 chạm:**
   - Giảng viên: `giangvien@veritext.ai` / `123456`
   - Sinh viên: `sinhvien@veritext.ai` / `123456`
4. **Chuẩn bị sẵn 3 cửa sổ / tab trước khi cắm máy chiếu:**
   - Tab 1: `http://localhost:8000/` (Showcase Editorial Minimal).
   - Tab 2: `http://localhost:8000/workspace` (Trạm làm việc SPA — đang ở chế độ Khách hoặc sẵn sàng đăng nhập).
   - Tab 3: Một trang báo/Wikipedia bất kỳ để bôi đen text bấm thử **Chrome Extension `v3.2`** (xác nhận đã nạp `frontend/extension/` trong `chrome://extensions`).
   - Thư mục File Explorer mở sẵn `c:\DoAn\docs\demo_samples\`.
5. **Bọc lót tình huống mất Wi-Fi / mạng phòng thi yếu (Offline Fallback):**
   - Toàn bộ 8 mô hình AI v4, EasyOCR CPU, SQL Server 2022, Font chữ và Web Workspace đều **chạy 100% cục bộ (Offline)** — không gọi API OpenAI/Claude ngoài mạng nên rớt Internet vẫn demo Web & Extension mượt mà.
   - Với **Mobile App (Android):** ưu tiên cắm dây USB + chạy `start_mobile.bat` để kích hoạt tự động `adb reverse tcp:8000 tcp:8000` (dùng `http://localhost:8000`, không phụ thuộc Wi-Fi phòng thi).
   - Với tính năng **Quên mật khẩu OTP:** nếu phòng thi chặn cổng SMTP `587`, mã OTP 6 số vẫn tự in ra màn hình console của `start_server.bat` để lấy nhập thử ngay trong 3 giây.
   - **Kế hoạch B tối hậu:** Quay sẵn 1 video màn hình độ phân giải Full HD dài 3 phút chạy trọn vẹn luồng Demo (lưu sẵn trên Desktop) đề phòng laptop gặp sự cố đột xuất.
6. **Bọc lót khi Hội đồng đưa 1 đoạn văn bất ngờ bên ngoài vào thử:**
   - Đảm bảo đoạn văn có tối thiểu `30–50` từ trở lên (giải thích rõ ngay nếu thầy đưa 1–2 câu quá ngắn < 25 từ thì bất kỳ máy dò thống kê nào cũng có biên dao động cao).
   - Bật sẵn tùy chọn **Lọc trích dẫn & Tài liệu tham khảo** khi dán văn bản học thuật dài.

---

## 3. Kịch Bản Demo Trực Tiếp 5 Phút (Không Giây Chết)

| Mốc thời gian | Phân đoạn | Thao tác trực tiếp trên màn hình | Thông điệp nói miệng nhấn mạnh |
| --- | --- | --- | --- |
| **0:00 – 0:45** | **Mở màn & Tổng quan** | Mở `http://localhost:8000/`, cuộn nhanh qua trang Showcase tới khối số liệu v4 -> bấm nút mở **Trạm làm việc `/workspace`**. | *"VeriText AI v4 chạy hoàn toàn cục bộ trên laptop RTX 3050 4 GB với đỉnh VRAM chỉ 1,80 GB, tích hợp 8 mô hình AI song ngữ và đồng bộ 4 nền tảng."* |
| **0:45 – 2:00** | **Quét Song ngữ & Unseen LLM (Chế độ Khách / Sinh viên)** | 1. Dán `01_vi_human_thuc_te.txt` -> bấm Kiểm tra -> ra **3,01% AI (Human)**.<br>2. Dán `02_vi_ai_unseen_qwen25.txt` -> ra **97,63% AI** -> chỉ vào **Highlight XAI từng câu** và bảng phân rã `PhoBERT v4.4 / XLM-R / Anchor`.<br>3. Kéo thả nhanh `03_en_human_toefl.txt` (**1,48% AI**) và `04_en_ai_unseen_phi35.txt` (**99,04% AI**). | *"Hai văn bản Qwen2.5 và Phi-3.5 này hoàn toàn không có trong tập train. Hệ thống vừa bắt chính xác Unseen LLM vừa không báo oan sinh viên thi TOEFL."* |
| **2:00 – 3:15** | **Pháp y Anti-Bypass & EasyOCR Ngoại tuyến** | 1. Tải tệp `05_vi_anti_bypass_zero_width.txt` -> chỉ dải cảnh báo đỏ **Phát hiện 17 ký tự tàng hình + 11 ký tự Cyrillic** và điểm sau khôi phục vẫn là **97,63% AI**.<br>2. Chuyển tải tệp ảnh `06_vi_scan_ocr_demo.png` -> EasyOCR CPU tự trích xuất chữ và chấm **89,02% AI** (không tranh chấp VRAM GPU với lõi AI). | *"Nếu sinh viên cố tình chèn ký tự trắng tàng hình, đổi chữ Cyrillic hay chụp ảnh trang sách để né máy dò, hệ thống vẫn tự làm sạch và nhận diện được."* |
| **3:15 – 4:30** | **Nghiệp vụ Lớp học khép kín (Classroom Drive + Nhập `.ZIP`, Excel 4 sheet & PDF QR)** | 1. Đăng nhập nhanh `giangvien@veritext.ai` / `123456`.<br>2. Vào tab **Lớp Học & Nộp Bài** -> mở lớp mẫu `23DTHD5` (`VT-23D5`) -> mở đợt nộp bài -> bấm **Nhập `.ZIP` vào đợt nộp** với `Lop_K16_TieuLuan_Demo_v4.zip` (7 sinh viên) -> chỉ phân tầng rủi ro, cảnh báo Bypass và **cặp sao chép chéo 86,0%** (bấm **So sánh 2 bài**).<br>3. Bấm **Xuất Excel 4 sheet**, chấm duyệt 1 sinh viên (đồng bộ 2 chiều sang PDF QR), mở **Biên bản PDF** chỉ mã QR HMAC-SHA256 -> kiểm chứng công khai `/api/v1/verify/{audit_code}`. | *"Toàn bộ vòng đời tạo lớp, sinh viên nộp v1→v2, nhập gói .ZIP cũ từ Moodle, bắt trùng lặp chéo, phê duyệt đồng bộ PDF và xuất Excel 4 sheet đều khép kín trên một nền tảng duy nhất."* |
| **4:30 – 5:00** | **Đa nền tảng & Chốt giá trị** | 1. Sang tab báo chí bất kỳ -> bôi đen 1 đoạn văn bấm **Chrome Extension `v3.2`** xem chấm nhanh ngay tại chỗ.<br>2. Mở tab **Thống kê** (hoặc giơ điện thoại mở **Mobile App Expo** đã đồng bộ cùng CSDL SQL Server) cho thấy lịch sử vừa chấm đã đồng bộ tức thì. | *"Toàn bộ Web, Extension và Mobile App dùng chung một lõi FastAPI và SQL Server, sẵn sàng áp dụng thực tế cho công tác bảo vệ liêm chính học thuật."* |

---

## 4. Bộ 15 Câu Hỏi Phản Biện Sát Sườn (Công Thức 3 Bước: *Ngắn — Trúng — Vững*)

### Nhóm 1: Lý Giải Thiết Kế, Dữ Liệu & Mô Hình AI (5 câu)

#### Câu 1: Tại sao em phải dùng tới 8 mô hình thay vì tinh chỉnh 1 mô hình lớn duy nhất?
- **Trả lời thẳng:** Dạ vì một mô hình đơn lẻ rất dễ học vẹt phong cách của tập huấn luyện và sụp đổ khi gặp LLM bên thứ 3 chưa từng thấy (Unseen LLM).
- **Dẫn chứng thực nghiệm:** Ở bản v3 dùng đơn mô hình PhoBERT cho tiếng Việt, dù đạt `98,31%` trên tập gốc nhưng khi gặp bài người được Qwen2.5 hoặc Phi-3.5 viết lại (kịch bản S2), Recall tụt thảm xuống **`46,63%`** và **`24,42%`**. Khi kết hợp đa kiến trúc gồm nhóm PLM ngữ nghĩa (`BERT`, `RoBERTa`, `Longformer-1024` cho EN; `PhoBERT v4.4`, `PhoBERT Anchor`, `XLM-R 512` cho VI) cùng nhóm đặc trưng thống kê bất biến theo họ LLM từ `GPT-2` / `NlpHUST/gpt2-vietnamese` (`Fast-DetectGPT curvature`, `log-likelihood`, `entropy`), hệ thống v4 đã nâng đồng loạt từ **`5/11`** lên **`11/11` cổng đạt chuẩn** (`84,90%` VI Qwen S2 và `84,64%` VI Phi S2) trong khi vẫn chỉ tiêu tốn đỉnh **`1,80 GB` VRAM** nhờ cơ chế nạp tuần tự.
- **Chốt:** Việc tách vai trò giữa mô hình nhận diện ngữ nghĩa và mô hình đo phân phối thống kê cho phép tổng quát hóa tốt hơn nhiều so với tăng kích thước một mô hình duy nhất trên cùng ngân sách phần cứng.

#### Câu 2: Làm sao em chứng minh không bị rò rỉ dữ liệu (Data Leakage) khi đánh giá Qwen2.5 và Phi-3.5?
- **Trả lời thẳng:** Dạ em áp dụng nguyên tắc **Leave-One-LLM-Family-Out** và kiểm tra khóa toàn vẹn mã băm SHA-256 tự động trước mọi lượt huấn luyện.
- **Dẫn chứng từ code:** Toàn bộ dữ liệu tăng cường Paired Counterfactual cho Train/Val chỉ sinh từ các họ LLM hoàn toàn khác (`Gemma-2/3`, `Llama-3.1/3.2`, `Falcon-3`, `Granite-3.1`, `SmolLM2`). Em còn viết bộ test tự động tại `backend/test_train_vi_safety.py` và `backend/test_merge_vi_v43_dataset.py` để **chặn luôn cả Sailor2** (do phát triển trên nền Qwen), đồng thời chia fold Validation gom nhóm theo văn bản gốc (`GroupKFold`) để không bao giờ tách bản gốc và bản viết lại vào 2 phía Train/Val, và đối chiếu `0` trùng lặp SHA-256 sang tập Test (`v4_final_full_dual_unseen_gate.json`).
- **Chốt trung thực:** Em cũng ghi rõ trong mục Giới hạn là tuy Qwen2.5 và Phi-3.5 chưa bao giờ vào tập Train hay hiệu chuẩn, nhóm đã quan sát điểm số trên bộ này qua nhiều vòng phát triển (`v4.0 -> v4.6`), nên bước mở rộng tiếp theo sẽ cần thêm một họ LLM hoàn toàn mới chưa từng quan sát.

#### Câu 3: Tại sao trên tập tiếng Việt gốc, Accuracy v4 giảm nhẹ từ `98,31%` xuống `98,04%` và FPR tăng từ `2,58%` lên `3,02%`?
- **Trả lời thẳng:** Dạ đây là sự đánh đổi có chủ đích và có kiểm soát giữa độ chính xác trên tập đóng (in-domain) và khả năng bắt các mô hình AI ngoài tập huấn luyện (out-of-distribution).
- **Dẫn chứng thực nghiệm:** Ở bản v3, mô hình thiên mạnh về nhãn `Human` ở các thể loại truyền thống như `Sach_TriThuc` hay `HocThuat_BachKhoa` (Domain-Shortcut Bias), nên tập gốc đẹp (`98,31%`) nhưng bỏ sót hơn 53%–75% bài AI viết lại. Ở v4, em đánh đổi chỉ **`0,27%`** Accuracy gốc (vẫn vượt chuẩn `≥ 98,00%`) và giữ FPR ở **`3,02%`** (dưới trần `5,00%`) để đổi lấy mức tăng **`+38,27%`** trên VI Qwen2.5 S2 và **`+60,22%`** trên VI Phi-3.5 S2.
- **Chốt:** Trong ứng dụng kiểm tra liêm chính học thuật, bộ lọc bắt được AI viết lại trong khi giữ báo oan quanh `3%` kèm chế độ gợi ý giảng viên tự thẩm định câu bôi đỏ mang lại giá trị thực tiễn cao hơn hẳn.

#### Câu 4: Nguồn dữ liệu người thật viết trong đồ án có đáng tin cậy không hay do AI tự tạo?
- **Trả lời thẳng:** Dạ toàn bộ dữ liệu nhãn `Human (0)` đều lấy từ các kho học thuật và báo chí công khai uy tín có mốc thời gian rõ ràng, tuyệt đối không phải do sinh viên hay AI tự bịa.
- **Dẫn chứng:** Toàn bộ bảng truy xuất nguồn đã lập hồ sơ tại `docs/Nguon_du_lieu_VeriText_AI_v4.docx`:
  - Tiếng Anh (`6.000` mẫu nền + `126` TOEFL): `GossipCop++`, `LIAR`, bài luận học sinh `DAIGT-PERSUADE`, câu trả lời người thật `HC3` (Wiki/Finance/Medicine/ELI5) và bài luận người thi `TOEFL`.
  - Tiếng Việt (`7.500` mẫu nền, 13 thể loại): báo chí `BinhVQ News` và `VietNews (2019)`, bách khoa `UIT-ViQuAD2.0`, `C4 tiếng Việt` (lọc mốc tiền-2022), `Vietnamese-Books-dedup`, `vietnamese-law-corpus` (đến 2022), văn học `Vũ Trọng Phụng` / truyện ngắn và thơ truyền thống `vietnamese-poetry-corpus`.
- **Chốt:** Nhờ lọc mốc thời gian trước kỷ nguyên ChatGPT (cuối 2022), tập nhãn người thật giữ được độ sạch cao để làm chuẩn đối chiếu.

#### Câu 5: Vì sao em tách ngưỡng Tiếng Anh là `0,66` rồi ánh xạ về `0,50` thay vì dùng thẳng `0,50`?
- **Trả lời thẳng:** Dạ để giữ trải nghiệm người dùng và giao diện API đồng nhất một mốc `0,50` cho cả hai ngôn ngữ, trong khi vẫn giữ được điểm hoạt động tối ưu về mặt thống kê cho tuyến Tiếng Anh.
- **Dẫn chứng từ code:** Trên tập OOF Validation của bộ xếp chồng `HistGradientBoosting` hiệu chuẩn Tiếng Anh (`en_hybrid_stacking_v4.joblib`), điểm cắt tối ưu giúp kéo FPR xuống thấp nhất (`1,67%` trên EN gốc và nâng TOEFL lên `96,83%`) nằm tại `0,66`. Em áp dụng phép ánh xạ đơn điệu từng đoạn `remap_prob_to_half` trong `backend/hybrid_runtime.py` đưa `0,66 -> 0,50`, vừa bảo toàn thứ tự xếp hạng (`AUC` không đổi), vừa giúp các thanh trượt ngưỡng `Nghiêm ngặt 30% / Cân bằng 50% / Dễ tính 70%` trên Web và Mobile hoạt động nhất quán.

---

### Nhóm 2: Độ Sâu Kỹ Thuật, Kiến Trúc & Bảo Mật (5 câu)

#### Câu 6: Laptop RTX 3050 chỉ có 4 GB VRAM, làm sao em nạp và chạy cùng lúc 8 mô hình AI mà không bị tràn bộ nhớ (CUDA OOM)?
- **Trả lời thẳng:** Dạ em không giữ cả 8 mô hình nằm thường trực trên VRAM GPU cùng lúc, mà thiết kế cơ chế **cư trú trên RAM CPU và nạp tuần tự từng mô hình lên GPU bằng FP16**.
- **Dẫn chứng từ code:** Trong lớp `HybridRuntime` (`backend/hybrid_runtime.py`, dòng 29), toàn bộ 6 PLM và 2 Causal LM được nạp sẵn lên RAM CPU lúc khởi động (`24,96s`). Khi có yêu cầu chấm bài, từng mô hình lần lượt được chuyển lên CUDA dưới khóa đồng bộ `_DEVICE_LOCK`, chạy suy luận bằng `torch.amp.autocast('cuda', dtype=torch.float16)`, rồi trả lại CPU và giải phóng cache. Ngoài ra, trong `backend/ocr_engine.py` (`_should_use_gpu`, dòng 36), EasyOCR tự động ép chạy CPU trên GPU `<= 4 GB` để không tranh chấp VRAM.
- **Số liệu thực đo (`v4_runtime_fp16.json`):** `nvidia-smi` đo mỗi `100ms` ghi nhận đỉnh toàn GPU chỉ đạt **`1.721 MiB` (`1,80 GB`)**, tăng `+1,34 GB` so với nền, an toàn dưới giới hạn `2,50 GB`.

#### Câu 7: Nếu văn bản dài hơn giới hạn 256 token của PhoBERT hoặc 512 token của BERT/RoBERTa thì hệ thống xử lý ra sao?
- **Trả lời thẳng:** Dạ hệ thống tự động chuyển sang cơ chế **cửa sổ trượt có gối chồng (Sliding-Window Multi-Chunk Aggregation)** thay vì cắt cụt phần cuối văn bản.
- **Dẫn chứng từ code:** Trong `_SPECS` của `backend/hybrid_runtime.py` và `backend/inference.py`, mỗi backbone có cấu hình cửa sổ riêng: PhoBERT cắt đoạn `175` từ gối chồng `30` từ (tối đa `24` đoạn), XLM-R cắt `320` từ gối chồng `45` từ (`16` đoạn), còn tuyến EN cắt `680` từ gối chồng `80` từ (`12` đoạn) kết hợp `Longformer-1024`. Đặc biệt ở tiếng Việt, `VietnameseBlend` (`backend/vi_blend.py`) hiệu chuẩn xác suất riêng cho từng đoạn trước khi tổng hợp nên bài dài `1.288` từ vẫn chấm trọn vẹn trong `1,84s`.

#### Câu 8: Cơ chế phân quyền (RBAC) và chống giả mạo biên bản PDF QR hoạt động cụ thể ở đâu trong code?
- **Trả lời thẳng:** Dạ phân quyền được khóa cứng ngay ở tầng middleware API (`Depends`) kết hợp kiểm tra quyền sở hữu bản ghi (Anti-IDOR), còn biên bản PDF dùng chữ ký băm mật mã **HMAC-SHA256**.
- **Dẫn chứng từ code:**
  - **RBAC & Anti-IDOR:** Hàm `require_role` trong `backend/auth.py` (dòng 178) khóa chặt mọi endpoint chấm lớp `/api/v1/classroom/*` và nhận xét bài `/api/v1/history/{scan_id}/review` chỉ cho vai trò `teacher`. Ngoài ra, `PUT /api/v1/auth/profile` trong `backend/api.py` khóa cứng trả `403 Forbidden` nếu sinh viên cố sửa payload để tự nâng quyền lên giảng viên, và đã có bài test `test_14` xác nhận.
  - **Chữ ký số PDF QR:** Hàm `compute_audit_code` và `parse_and_verify_audit_code` trong `backend/auth.py` (dòng 195–209) tạo mã `VT-<scan_id>-<HMAC_HEX>` băm từ `(scan_id, ai_probability, word_count)` bằng khóa bí mật `AUDIT_HMAC_SECRET`. Khi quét mã QR trên PDF (`backend/pdf_report.py`, dòng 107), endpoint `GET /api/v1/verify/{audit_code}` đối chiếu trực tiếp chữ ký với bản ghi gốc trong SQL Server — chỉ cần ai đó dùng phần mềm sửa 1 chữ số điểm AI trên PDF là mã xác thực sẽ báo không khớp ngay lập tức.

#### Câu 9: Cơ chế chống lách luật Anti-Bypass và chống lỗi khi upload file `.ZIP` xử lý những kịch bản tấn công nào?
- **Trả lời thẳng:** Dạ hệ thống chặn cả hai lớp tấn công: tấn công thao túng văn bản đầu vào (Adversarial Obfuscation) và tấn công bảo mật tệp tải lên (Zip Slip, CSV Formula Injection).
- **Dẫn chứng từ code:**
  - **Anti-Bypass (`backend/text_forensics.py`, hàm `detect_bypass_attempts`, dòng 201):** Quét và đếm chính xác ký tự tàng hình Zero-Width (`U+200B..U+200D`, `FEFF` không nằm ở đầu file, `Soft Hyphen`, `Bidi`), ký tự đồng hình Cyrillic/Hy Lạp giả Latin (`а`, `е`, `о`, `р`, `с`...) và khoảng trắng Unicode lạ; tự động khôi phục về `sanitized_text` sạch trước khi đưa vào lõi AI.
  - **An toàn tệp `.ZIP` & Excel (`backend/batch_processor.py`):** Hàm `_is_safe_zip_member` (dòng 108) chặn tấn công duyệt đường dẫn `Zip Slip` (`../`), giới hạn dung lượng tệp đơn `15 MB` / tổng giải nén `100 MB` / tối đa `100` tệp chống Zip Bomb, và hàm `_escape_spreadsheet_cell` (dòng 38) vô hiệu hóa công thức độc hại (`=`, `+`, `-`, `@`) khi xuất Excel/CSV. Toàn bộ được xác nhận qua `43/43` Backend system unittest (`test_classroom_drive.py`, `test_forensics.py`, `test_batch.py`, `test_api.py`), `68/68` model tests và `13/13` Mobile tests.

#### Câu 10: Web, Chrome Extension và Mobile App làm sao đồng bộ dữ liệu theo thời gian thực mà không bị lệch logic?
- **Trả lời thẳng:** Dạ cả 4 giao diện đều là khách hàng mỏng (thin client) gọi chung một máy chủ **FastAPI REST API** và dùng chung một CSDL **Microsoft SQL Server 2022 (`VeriTextAI`)**.
- **Dẫn chứng từ code:** Mọi tính toán AI, chuẩn hóa ngưỡng, phân quyền JWT, lưu lịch sử và kho nộp bài Lớp học đều tập trung 100% ở `backend/api.py` (53 REST routes) và SQL Server 2022 (`8` bảng). Khi sinh viên nộp bài hay tự kiểm tra trên Mobile App (`frontend/mobile/`, React Native + Expo SDK 58, 5 tab có Tab `Lớp học` & Badge thông báo), bản ghi lưu thẳng vào `assignment_submissions` và `detection_history` nên mở Web `/workspace` lập tức thấy đồng bộ 100%. Riêng Chrome Extension `v3.2` (`frontend/extension/background.js`) đi qua Service Worker relay để tránh bị chính sách Private Network Access của trình duyệt chặn khi gọi từ trang HTTPS về `localhost:8000`.

---

### Nhóm 3: Giới Hạn Thực Tế, Các Tình Huống Khó & Hướng Phát Triển (5 câu)

#### Câu 11: Nếu sinh viên tự viết 70% bài rồi chỉ nhờ ChatGPT sửa ngữ pháp 30% (bài pha trộn Người + AI) thì hệ thống phản ứng thế nào?
- **Trả lời thẳng:** Dạ bài pha trộn nhẹ (light editing) là điểm khó chung của toàn ngành phát hiện văn bản AI hiện nay, và trong tình huống đó điểm tổng thể toàn bài có thể nằm ở vùng trung tính (`35% – 65%`).
- **Dẫn chứng giải pháp trong hệ thống:** Thay vì chỉ đưa ra một nhãn nhị phân cứng nhắc "Đậu/Rớt", em đã thiết kế hai lớp hỗ trợ quyết định cho giảng viên trong `backend/text_forensics.py`:
  1. **Phân tích cấp độ từng câu (Sentence-level XAI):** Chấm riêng xác suất cho từng câu để tô màu đúng những đoạn bị AI can thiệp, tách biệt với các đoạn sinh viên tự viết.
  2. **Phân tầng quyền tác giả (`classify_authorship_tier`, dòng 730) & Phê duyệt của giảng viên (`PATCH /api/v1/history/{scan_id}/review`):** Phân vùng *Người viết / Có thể AI biên tập / Nguy cơ cao* kèm trạng thái *"Mời trao đổi giải trình"*, đặt con người ở vị trí ra quyết định cuối cùng.

#### Câu 12: Với văn bản rất ngắn (chỉ 1–2 câu dưới 30 từ) hoặc các thể loại đặc thù như thơ lục bát, luật, bách khoa thì sao?
- **Trả lời thẳng:** Dạ em ghi nhận trung thực đây là giới hạn kỹ thuật của mô hình hiện tại.
- **Dẫn chứng số liệu thực đo (`v4_final_full_dual_unseen_errors.csv`):** Văn bản dưới `30` từ không đủ độ dài để các đặc trưng thống kê như `Burstiness`, `MATTR` hay độ cong xác suất `GPT-2` hội tụ ổn định. Về thể loại tiếng Việt, trên kịch bản khó nhất là AI viết lại bài người (S2), **Thơ truyền thống** (`VanTho_TruyenThong`, `65,38%` ở Phi-3.5 S2) và **Học thuật bách khoa / Sách tri thức** (`77,78% – 78,67%` ở Qwen2.5 S2) vẫn là nhóm khó nhất do câu chữ cô đọng, cấu trúc chuẩn mực gần với văn phong AI.
- **Chốt hướng xử lý:** Trên giao diện em đã bổ sung chức năng **Từ điển thuật ngữ miễn trừ (`domain_whitelist`)** và **Lọc trích dẫn/Tài liệu tham khảo (`apply_academic_filters`)** để giảm báo nhầm trên văn bản chuyên ngành, đồng thời khuyến nghị áp dụng chính cho bài luận từ `100` từ trở lên.

#### Câu 13: Khi gặp các mô hình thương mại đời mới hơn như GPT-5, Claude mới hoặc DeepSeek thì bộ v4 hiện tại có chắc giữ được trên 84% không?
- **Trả lời thẳng:** Dạ em không khẳng định con số cố định nếu chưa có số đo thực nghiệm trực tiếp trên các mô hình đó.
- **Dẫn chứng cơ sở khoa học:** Do kiến trúc v4 đã kết hợp đặc trưng **Zero-Shot bất biến theo họ mô hình** (`GPT-2` log-likelihood, entropy, Fast-DetectGPT curvature) cùng đào tạo tăng cường đa họ LLM (`Gemma`, `Llama`, `Falcon`, `Granite`, `SmolLM2`), hệ thống có nền tảng chống suy giảm tốt hơn nhiều so với mô hình đơn lẻ (đã chứng minh trên 2 họ chưa thấy Qwen2.5 và Phi-3.5). Tuy nhiên, với các mô hình thương mại cỡ lớn có prompt hóa giống người tự nhiên cao, Recall có thể giảm xuống so với mốc `84%–98%` hiện đo.
- **Chốt hướng phát triển:** Ở giai đoạn tiếp theo, em sẽ bổ sung một tập benchmark Hold-Out hoàn toàn mới thu thập từ các LLM thương mại đời mới (chỉ chấm duy nhất 1 lần cuối cùng) để đánh giá độ tổng quát hóa hoàn toàn khách quan.

#### Câu 14: Vì sao em lại làm thêm chế độ Khách không cần đăng nhập giống Chrome Extension thay vì bắt 100% người dùng đăng nhập?
- **Trả lời thẳng:** Dạ để cân bằng giữa **độ ma sát trải nghiệm (UX)** cho người dùng mới và **quản trị dữ liệu học thuật** cho nhà trường.
- **Dẫn chứng thiết kế:** Nếu bắt đăng ký tài khoản ngay lần đầu mới được quét thử 1 đoạn văn, người dùng phổ thông hoặc giảng viên muốn thử nhanh sẽ bỏ đi. Với phương án phân tầng 3 vai trò: **Khách** dùng được lõi kiểm tra nhanh (như Extension) nhưng không lưu lịch sử và bị khóa mọi nghiệp vụ nâng cao; **Sinh viên** đăng nhập để tham gia lớp (`VT-23D5`), tự kiểm tra rồi nộp thẳng vào đợt bài tập (`v1 → v2`), so sánh phiên bản và xem lời phê; **Giảng viên** có thêm quyền tạo lớp/đợt nộp, nhập lô `.ZIP` vào đợt nộp, xem ma trận sao chép chéo ≥ 75%, phê duyệt đồng bộ 2 chiều và xuất bảng điểm Excel 4 sheet.

#### Câu 15: Nếu trường đại học triển khai thật cho 500 giảng viên cùng bấm chấm bài lớp `.ZIP` một lúc thì kiến trúc hiện tại chịu tải được không?
- **Trả lời thẳng:** Dạ kiến trúc hiện tại được tối ưu cho máy đơn (single-node) chạy 1 GPU RTX 3050 với khóa tuần tự `_DEVICE_LOCK`, nên phù hợp mức phòng thí nghiệm / nhóm giảng viên nhỏ (`1–5` yêu cầu đồng thời), chưa chịu được 500 lượt chấm `.ZIP` song song cùng giây.
- **Dẫn chứng kiến trúc hiện tại:** Mọi yêu cầu inference đang đi đồng bộ qua FastAPI và xếp hàng qua `_DEVICE_LOCK` (`backend/hybrid_runtime.py`) để bảo vệ 4 GB VRAM không bị tràn.
- **Chốt giải pháp Production mở rộng:** Khi triển khai thực tế quy mô toàn trường, chỉ cần giữ nguyên lõi AI v4 và nâng cấp 3 thành phần hạ tầng: (1) Đưa các tác vụ chấm lớp `.ZIP` và OCR sang **hàng đợi bất đồng bộ (Redis + Celery / RabbitMQ)** trả tiến độ qua WebSocket; (2) Đóng gói **Docker + ONNX Runtime / TensorRT** chạy trên cụm server GPU `16–24 GB VRAM` (giữ nóng cả 8 mô hình trên VRAM bỏ bước swap CPU↔GPU); (3) Tách lớp lưu trữ tệp PDF/ZIP sang **Object Storage (S3/MinIO)** thay vì xử lý trực tiếp trên máy chủ API.
