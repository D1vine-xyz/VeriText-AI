---
trigger: always_on
description: "Luật thép chống Data Leakage, bảo vệ Checkpoint gốc, giới hạn VRAM RTX 3050 4GB và Cổng thăng hạng Unseen LLM >= 84% trên toàn bộ tập Test EN & VI."
---

# Quy Tắc Thép Huấn Luyện & Kiểm Định Unseen LLM (`ml-unseen-gate`)

Mọi Agent chính và Subagent khi huấn luyện, tinh chỉnh trọng số, sinh dữ liệu hoặc đánh giá mô hình phát hiện văn bản AI trong `c:\DoAn` BẮT BUỘC tuân thủ tuyệt đối 5 nguyên tắc bất biến sau:

## 1. Cấm tuyệt đối Data Leakage (Leave-One-LLM-Family-Out)
- **Các họ LLM Hold-Out chỉ dùng để Kiểm Định Độc Lập (STRICTLY TEST-ONLY):**
  - Họ Alibaba `Qwen` (`Qwen/Qwen2.5-1.5B-Instruct`, `Qwen/Qwen2.5-3B-Instruct`, `Qwen/*`).
  - Họ Microsoft `Phi` (`microsoft/Phi-3.5-mini-instruct`, `microsoft/Phi-*`).
- **NGHIÊM CẤM** đưa bất kỳ văn bản nào sinh bởi `Qwen/*` hoặc `Phi-*` vào tập Train, Validation, Temperature Scaling hoặc huấn luyện Stacking Meta-Learner.
- Dữ liệu tăng cường đối chứng (Paired Counterfactual Rewrites cho Train/Val) chỉ được phép sinh từ các họ mô hình hoàn toàn khác biệt như Meta Llama (`NousResearch/Hermes-3-Llama-3.2-3B`), Mistral (`teknium/OpenHermes-2.5-Mistral-7B`), Falcon (`tiiuae/Falcon3-3B-Instruct`), Yi hoặc Gemma/GPT.

## 2. Kiểm định trên TOÀN BỘ 100% tập Test độc lập (Cấm báo cáo mẫu nhỏ)
- Mọi kết quả nghiệm thu cuối cùng BẮT BUỘC đo trên **100% số dòng của tập Test độc lập** (không dùng mẫu rút gọn 50 câu để chốt hoàn thành):
  - **Tiếng Anh (`backend/data/english_v2_test.csv`):** Đủ `1.200` mẫu gốc (`600 Human + 600 AI`) và `1.200` mẫu biến đổi qua mỗi họ Unseen LLM (`600 AI -> Unseen Paraphrase` + `600 Human -> Unseen Rewrite`).
  - **Tiếng Việt (`backend/data/vietnamese_v3_test.csv`):** Đủ `2.250` mẫu gốc (`1.126 Human + 1.124 AI`) và `2.250` mẫu biến đổi qua mỗi họ Unseen LLM (`1.124 AI -> Unseen Paraphrase` + `1.126 Human -> Unseen Rewrite`).
  - **TOEFL Zero-Shot (`backend/data/toefl_dataset.csv`):** Đủ `252` mẫu (`126 Human + 126 AI`).

## 3. Cổng thăng hạng cứng (Hard Promotion Gate >= 84.00%)
Chỉ được phép thăng hạng bộ trọng số ứng viên từ `backend/output/v4_candidate/` lên production (`backend/output/`) và kết thúc `/goal` khi **ĐỒNG THỜI** đạt tất cả các ngưỡng sau trên cả 2 họ Unseen LLM (`Qwen2.5` & `Phi-3.5`):
1. **Unseen Scenario 1 (AI -> Unseen Paraphrase Attack, toàn bộ mẫu AI tập Test):**
   - Tiếng Anh (`600` mẫu): **Accuracy / Recall >= 84.00%**
   - Tiếng Việt (`1.124` mẫu): **Accuracy / Recall >= 84.00%**
2. **Unseen Scenario 2 (Human -> Unseen Rewrite, toàn bộ mẫu Human tập Test):**
   - Tiếng Anh (`600` mẫu): **Recall (bắt trúng bài viết lại bởi AI) >= 84.00%** và **Balanced Accuracy (kết hợp `600` Human gốc + `600` Unseen Rewrite) >= 84.00%**
   - Tiếng Việt (`1.126` mẫu): **Recall (bắt trúng bài viết lại bởi AI) >= 84.00%** và **Balanced Accuracy (kết hợp `1.126` Human gốc + `1.126` Unseen Rewrite) >= 84.00%**
3. **Không suy giảm tập chuẩn gốc (Zero Regression):**
   - Full `english_v2_test.csv` (`1.200` mẫu): **Accuracy >= 95.00%**, **FPR <= 5.00%**
   - Full `vietnamese_v3_test.csv` (`2.250` mẫu): **Accuracy >= 98.00%**, **FPR <= 5.00%**
   - Full `toefl_dataset.csv` (`252` mẫu Zero-Shot): **Accuracy >= 84.00%**
4. **Tương thích hệ thống 100%:** Toàn bộ `43/43` bài kiểm thử hệ thống Backend (`test_classroom_drive.py`, `test_forensics.py`, `test_batch.py`, `test_api.py`) đạt **PASS 100%**.

Nếu bất kỳ chỉ số nào chưa đạt ngưỡng trên, Agent **BẮT BUỘC** phân tích bảng lỗi False Negative/False Positive theo từng `domain`/`genre`, bổ sung dữ liệu đối chứng hoặc tinh chỉnh Hybrid Stacking Meta-Learner rồi chạy vòng lặp kế tiếp — tuyệt đối không dừng nửa chừng.

## 4. An toàn Checkpoint & Kỷ luật GPU VRAM (RTX 3050 4 GB)
- Trước khi can thiệp huấn luyện, sao lưu nguyên vẹn toàn bộ checkpoint hiện hành (`*_best.pt`, `stacking_meta_learner.joblib`, `ensemble_weights.json`, `*_temperature.json`) vào `backend/output/backup_v3_stable/`. Mọi mô hình mới phải xuất ra `backend/output/v4_candidate/` cho tới khi vượt qua Mục 3.
- Trên máy local (`RTX 3050 Laptop GPU — 4 GB VRAM`): **TUYỆT ĐỐI KHÔNG** chạy 2 tiến trình CUDA song song. Mọi tác vụ sinh dữ liệu hàng nghìn mẫu hoặc fine-tune PLM nặng phải đẩy lên **Kaggle GPU Tesla T4 (16 GB VRAM)** (tối đa 2 kernel GPU chạy song song). Tổng VRAM suy luận FP16 khi tích hợp vào `backend/inference.py` không được vượt quá `2.5 GB` trên RTX 3050.

## 5. Trung thực số liệu tuyệt đối
- Mọi chỉ số báo cáo và ghi vào `docs/EXPERIMENT_LOG.md` phải đọc trực tiếp từ file JSON/CSV kết quả thực nghiệm trong `backend/output/`, nghiêm cấm ước lượng hoặc ngoại suy từ tập con.
