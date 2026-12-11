---
name: unseen-robustness-pipeline
description: >-
  Quy trình khép kín nâng cấp độ bền vững chống các mô hình LLM bên thứ 3 chưa
  từng thấy (Unseen 3rd-Party LLMs >= 84% Accuracy/Recall) trên toàn bộ 100% dữ
  liệu Tiếng Anh và Tiếng Việt: điều phối đa Subagent, xây dựng Full Hold-Out
  Test Suite (Qwen2.5 & Phi-3.5), sinh dữ liệu đối chứng Paired Counterfactual
  đa họ LLM trên Kaggle GPU T4, huấn luyện EN 3-PLM + VI Dual-PLM Ensemble
  (PhoBERT v2 + XLM-RoBERTa), kết hợp đặc trưng thống kê Zero-Shot vào Hybrid
  Stacking Meta-Learner và tích hợp an toàn vào backend/inference.py. Kích hoạt
  khi nâng cấp chỉ số Unseen LLM hoặc huấn luyện thế hệ mô hình v4.
---

# Quy Trình Nâng Cấp Độ Bền Vững Unseen LLM Toàn Tập Dữ Liệu (`unseen-robustness-pipeline`)

Đọc kỹ và tuân thủ nghiêm ngặt Rule [.agents/rules/ml-unseen-gate.md](../../rules/ml-unseen-gate.md) cùng [kaggle-pipeline](../kaggle-pipeline/SKILL.md) và [auto-git-push](../auto-git-push/SKILL.md) trong suốt quá trình thực thi.

## 1. Kiến trúc Điều phối Đa Subagent (`define_subagent` + `invoke_subagent`)

Agent chính đóng vai **Chief ML Coordinator**, dùng `define_subagent` (cờ `EnableWriteTools: true`, tránh lỗi treo schema `tools:` thủ công) để phân công 4 Subagent chuyên biệt không đụng độ file hay GPU:

1. **`unseen_data_engineer` (`Model: "pro"`):**
   - Sở hữu: scripts sinh dữ liệu & Kaggle kernels tạo benchmark/augmentation (`backend/kaggle_jobs/gen_*`, `backend/build_*_v4.py`).
   - Nhiệm vụ: Tạo bộ **Full-Scale Unseen Hold-Out Benchmark** trên 100% tập Test (`1.200` mẫu `english_v2_test.csv` + `2.250` mẫu `vietnamese_v3_test.csv` + `252` mẫu `toefl_dataset.csv`) bằng 2 họ Unseen LLM độc lập hoàn toàn ungated (`Qwen/Qwen2.5-1.5B-Instruct` / `3B-Instruct` và `microsoft/Phi-3.5-mini-instruct`). Sinh dữ liệu huấn luyện đối chứng Paired Counterfactual cho Train/Val từ các họ tách biệt (`NousResearch/Hermes-3-Llama-3.2-3B`, `teknium/OpenHermes-2.5-Mistral-7B`, `tiiuae/Falcon3-3B-Instruct`).
2. **`en_pipeline_specialist` (`Model: "inherit"` — kế thừa Neon Extra High):**
   - Sở hữu: pipeline huấn luyện & Stacking Tiếng Anh (`backend/kaggle_jobs/train_bert`, `train_roberta`, `train_longformer`, `backend/train_en_hybrid_stacking.py`).
   - Nhiệm vụ: Tinh chỉnh 3 PLM Tiếng Anh trên `english_v3` (Label Smoothing `0.05`, tăng trọng số mẫu đối chứng ở các miền dễ lọt lưới `Academic_WikiCSAI`, `Academic_OpenQA`, `Pro_Medicine`, `Finance`) và huấn luyện **EN Hybrid Stacking Meta-Learner** khắc phục hiện tượng BERT đè trọng số RoBERTa/Longformer.
3. **`vi_pipeline_specialist` (`Model: "inherit"` — kế thừa Neon Extra High):**
   - Sở hữu: pipeline huấn luyện & Stacking Tiếng Việt (`backend/kaggle_jobs/train_phobert`, `backend/kaggle_jobs/train_xlmr_vi`, `backend/train_vi_hybrid_stacking.py`).
   - Nhiệm vụ: Nâng cấp Tiếng Việt từ đơn mô hình lên **Dual-PLM Ensemble (`PhoBERT base v2` 256 tokens + `xlm-roberta-base` 512 tokens) + VI Hybrid Stacking Meta-Learner** trên `vietnamese_v4`, triệt tiêu Domain-Shortcut Bias ở các nhóm `VanTho_TruyenThong`, `TruyenNgan`, `Sach_TriThuc`, `HocThuat_BachKhoa`, `PhapLuat`.
4. **`qa_ops_integrator` (`Model: "flash"`):**
   - Sở hữu: tổng hợp metric JSON/CSV vào `docs/EXPERIMENT_LOG.md`, kiểm thử tích hợp `backend/inference.py`, chạy bộ `38` unittest (`test_forensics.py`, `test_batch.py`, `test_api.py`), đo VRAM FP16 trên RTX 3050 và đồng bộ tài liệu sau khi vượt cổng.

> **Luật chống xung đột tài nguyên:** Coordinator là bên duy nhất quyết định thời điểm bấm chạy CUDA trên máy local (`RTX 3050 4 GB` — tối đa **1 tiến trình GPU local** tại một thời điểm) và đẩy tối đa **2 GPU kernel song song** lên Kaggle Tesla T4, theo dõi bằng công cụ `schedule` (mỗi 8–10 phút, tuyệt đối không dùng `sleep` chặn luồng).

---

## 2. Lộ trình Thực thi 6 Pha & Vòng lặp Tự Chữa Lành

### Pha 0 — Sao lưu An toàn & Kiểm tra Hạ tầng
1. Sao lưu nguyên trạng toàn bộ trọng số hiện tại (`bert_best.pt`, `roberta_best.pt`, `longformer_best.pt`, `phobert_best.pt`, `stacking_meta_learner.joblib`, `ensemble_weights.json`, `*_temperature.json`) sang `backend/output/backup_v3_stable/`.
2. Tạo thư mục ứng viên `backend/output/v4_candidate/` và khởi tạo bảng theo dõi thực nghiệm `docs/EXPERIMENT_LOG.md`.
3. Xác minh kết nối Kaggle CLI (`kaggle kernels list --mine`) và dung lượng ổ đĩa trống trước khi chạy.

### Pha 1 — Đóng băng Bộ Kiểm Định Full-Test Unseen Hold-Out (Zero Leakage)
1. Chạy kernel Kaggle GPU T4 (hoặc chia batch FP16 an toàn) để sinh và lưu cố định (read-only) bộ kiểm định Unseen trên **100% tập Test độc lập**:
   - `english_v2_test.csv` (`1.200` mẫu: `600 AI -> Paraphrase Attack`, `600 Human -> Human-to-AI Rewrite`) qua **Họ Unseen #1 (`Qwen2.5`)** và **Họ Unseen #2 (`Phi-3.5-mini-instruct`)**.
   - `vietnamese_v3_test.csv` (`2.250` mẫu: `1.124 AI -> Paraphrase Attack`, `1.126 Human -> Human-to-AI Rewrite`) qua **Họ Unseen #1 (`Qwen2.5`)** và **Họ Unseen #2 (`Phi-3.5-mini-instruct`)**.
2. Chấm điểm hệ thống v3 hiện tại trên **100% bộ Full-Test Unseen** và ghi bảng Baseline chính xác vào `docs/EXPERIMENT_LOG.md`.

### Pha 2 — Sinh Dữ liệu Đối chứng Paired Counterfactual Đa Họ LLM (`english_v3` & `vietnamese_v4`)
1. Trích các văn bản Human gốc từ tập `english_v2_train.csv` / `val.csv` và `vietnamese_v3_train.csv` / `val.csv` (tuyệt đối không chạm vào `*_test.csv`), ưu tiên tỷ trọng cao cho các miền có thiên kiến nhãn `label=0`.
2. Dùng các mô hình mở ungated khác họ hoàn toàn với tập Hold-Out (`NousResearch/Hermes-3-Llama-3.2-3B`, `teknium/OpenHermes-2.5-Mistral-7B`, `tiiuae/Falcon3-3B-Instruct`) trên Kaggle T4 để sinh cặp đối chứng `(Human gốc = 0, Multi-Prompt LLM Rewrite cùng chủ đề & độ dài tương đương = 1)` với đa dạng kiểu prompt (viết lại học thuật, biên tập tự nhiên, giữ giọng văn người thật, tóm lược mở rộng).
3. Kiểm tra SHA-256 & chồng lấp n-gram để đảm bảo **0% rò rỉ** giữa Train/Val và Test.

### Pha 3 — Tinh chỉnh Song song các Backbone PLM trên Kaggle GPU T4
1. **Nhánh Tiếng Anh (`english_v3`):** Fine-tune `BERT`, `RoBERTa`, `Longformer (1024 tokens)` với Mixed Precision FP16, Label Smoothing `0.05`, Cosine LR Schedule và sample weight cao hơn cho cặp Counterfactual Human->AI.
2. **Nhánh Tiếng Việt (`vietnamese_v4`):** Fine-tune `PhoBERT base v2` (kèm PyVi) VÀ huấn luyện mới `xlm-roberta-base` (`max_len=512`, không phụ thuộc tách từ PyVi, bắt mạnh cấu trúc văn xuôi/học thuật dài).
3. Tải toàn bộ checkpoint mới về `backend/output/v4_candidate/` và thực hiện Temperature Scaling riêng cho từng mô hình trên tập Validation mở rộng.

### Pha 4 — Đặc trưng Thống kê Zero-Shot + Hybrid Stacking Meta-Learner
1. Xây dựng module trích xuất đặc trưng bất biến theo họ LLM (Model-Agnostic Statistical & Forensic Features):
   - Đặc trưng xác suất/độ cong Zero-Shot từ Causal LM tham chiếu gọn nhẹ (Mean Token Log-Likelihood, Mean Log-Rank, Entropy, Fast-DetectGPT Local Probability Curvature) chạy chung FP16 trong ngân sách VRAM.
   - Đặc trưng ngôn ngữ học XAI sẵn có từ `text_forensics.py` (Sentence Burstiness, MATTR Lexical Diversity, Punctuation/Clause Rhythm).
2. Huấn luyện **EN Hybrid Stacking Meta-Learner** và **VI Hybrid Stacking Meta-Learner** trên tập Validation kết hợp (Seen Val + Cross-Family Counterfactual Val — không có `Qwen2.5` hay `Phi-3.5`), tối ưu đồng thời Recall trên Human->AI Rewrite và giữ `FPR <= 5.00%` trên Human gốc.

### Pha 5 — Kiểm toán Cổng Thăng Hạng `>= 84.00%` & Vòng lặp Tự Chữa Lành
1. Đánh giá ứng viên `v4_candidate` trên **toàn bộ 100% tập Test gốc, TOEFL Zero-Shot và 100% Full-Test Unseen (`Qwen2.5` + `Phi-3.5`)** bằng `evaluate_unseen_llm.py` mở rộng.
2. Đối chiếu từng con số với Mục 3 của [.agents/rules/ml-unseen-gate.md](../../rules/ml-unseen-gate.md):
   - Mọi kịch bản Unseen (Scenario 1 Paraphrase, Scenario 2 Human->AI Rewrite, Balanced Unseen Acc) trên cả EN (`1.200` mẫu) & VI (`2.250` mẫu) và trên cả 2 họ Unseen LLM: **`>= 84.00%`**.
   - Tập Test gốc: **EN `>= 95.00%`**, **VI `>= 98.00%`**, **TOEFL `>= 84.00%`**, **FPR `<= 5.00%`**.
3. **Vòng lặp Tự Chữa Lành (nếu bất kỳ chỉ số nào chưa đạt):**
   - Xuất bảng thống kê lỗi theo `domain` / `genre` và phân phối xác suất của từng thành phần trong Stacking.
   - Bổ sung mẫu Counterfactual đúng miền bị hụt, tinh chỉnh đặc trưng Zero-Shot / regularization / ngưỡng hiệu chuẩn của Meta-Learner và huấn luyện vòng kế tiếp (`v4.1`, `v4.2`, ...) cho tới khi **ĐẠT 100% TIÊU CHÍ**.

### Pha 6 — Thăng hạng Production, Kiểm thử 38/38 & Đồng bộ Hệ thống
1. Sao chép trọng số đã vượt cổng vào `backend/output/` và cập nhật `backend/inference.py` sao cho:
   - Tổng VRAM CUDA FP16 khi nạp toàn bộ pipeline trên `RTX 3050 Laptop (4 GB)` đạt **`<= 2.5 GB`**.
   - Giữ tương thích ngược 100% cấu trúc JSON trả về của `/api/v1/analyze` và `/api/v1/analyze-file` cho Web Workspace, Showcase, Chrome Extension `v3.2` và Mobile App.
2. Chạy bộ kiểm thử tự động:
   `c:\DoAn\venv\Scripts\python.exe -m unittest test_forensics.py test_batch.py test_api.py -v` (xác nhận **38/38 PASS**).
3. Cập nhật bảng số liệu thực tế từ JSON/CSV vào `docs/EXPERIMENT_LOG.md`, `AGENTS.md`, `README.md`, và thực hiện atomic commit & push từng hạng mục lên `origin/main`.
