# Hồ Sơ Lưu Trữ Thông Số VeriText AI v4 & Nhật Ký Công Việc Codex

> Tài liệu đóng băng toàn bộ thông số vận hành, kết quả kiểm định chính thức, mã băm SHA-256 và toàn bộ các hạng mục kỹ thuật do Codex thực hiện (từ v4.3 đến Pha 6, chốt tại commit `a988cb9` ngày `13/12/2026`). Mọi con số được trích xuất trực tiếp từ các tệp JSON/joblib trên đĩa trong `backend/output/`.

---

## 1. Kiến trúc & Thông số Kỹ thuật Bộ Sản Xuất v4 (`backend/output/`)

Hệ thống nạp **8 mô hình** (`6` PLM + `2` Causal LM trích xuất đặc trưng thống kê Zero-Shot) thông qua `HybridRuntime` (`backend/hybrid_runtime.py`) được gọi tự động từ `AITextDetector` (`backend/inference.py`). Các mô hình được giữ trên RAM CPU và nạp tuần tự từng mô hình lên GPU dưới khóa `_DEVICE_LOCK` (`_resident`), đảm bảo không tràn VRAM trên `NVIDIA GeForce RTX 3050 Laptop GPU (4 GB)`.

### 1.1. Quy cách 6 backbone PLM & Sliding-Window (`_SPECS` trong `backend/hybrid_runtime.py`)
| Khóa mô hình | Kiến trúc gốc | Tệp trọng số (`backend/output/`) | Tokenizer | Max Tokens | Chunk (từ) | Overlap (từ) | Max Chunks | PyVi | Nhiệt độ `T` |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | :---: | ---: |
| `bert` | `bert-base-uncased` | `bert_best.pt` (417,72 MB) | `tokenizer_bert/` | 512 | 680 | 80 | 12 | Không | `0.9866` |
| `roberta` | `roberta-base` | `roberta_best.pt` (475,57 MB) | `tokenizer_roberta/` | 512 | 680 | 80 | 12 | Không | `1.1619` |
| `longformer` | `allenai/longformer-base-4096` | `longformer_best.pt` (567,20 MB) | `tokenizer_longformer/` | 1024 | 680 | 80 | 12 | Không | `1.1750` |
| `phobert` | `vinai/phobert-base-v2` (v4.4) | `phobert_best.pt` (515,06 MB) | `tokenizer_phobert/` | 256 | 175 | 30 | 24 | Có | `1.1382` |
| `phobert_v3` | `vinai/phobert-base-v2` (Anchor v4.3) | `phobert_v3_anchor.pt` (515,06 MB) | `tokenizer_phobert/` | 256 | 175 | 30 | 24 | Có | `1.2869` |
| `xlmr` | `xlm-roberta-base` (v4.3) | `xlmr_vi_best.pt` (1.060,74 MB) | `tokenizer_xlmr_vi/` | 512 | 320 | 45 | 16 | Không | `0.9687` |

### 1.2. Hai Causal LM trích xuất đặc trưng thống kê Zero-Shot (`backend/zero_shot_features.py`)
- **Tiếng Anh:** `gpt2` (`21` đặc trưng Zero-Shot + XAI: `curvature`, `token_z_mean`, `ll_mean`, `ll_std`, `ll_q10`, `ll_q05`, `ll_tail_gap`, `surprisal_spike_ratio`, `rank_mean`, `log_rank_mean`, `log_rank_q90`, `entropy_mean`, `entropy_std`, `top10_ratio`, `top100_ratio`, `tokens_per_word`, `burstiness_score`, `mattr_score`, `avg_sentence_len`, `punct_density`, `word_len_std`).
- **Tiếng Việt:** `NlpHUST/gpt2-vietnamese` (`21` đặc trưng Zero-Shot + XAI cùng schema).

### 1.3. Bộ phân loại Xếp chồng Lai (Hybrid Stacking Meta-Learners)
1. **Tuyến Tiếng Anh (`en_hybrid_stacking_v4.joblib` — 0,66 MB):**
   - Phiên bản: `v4_hybrid`, ứng viên chọn: `hgb_calibrated_d4` (`StandardScaler` + `CalibratedClassifierCV`).
   - Đầu vào: `31` đặc trưng (`10` PLM + `21` Zero-Shot/XAI).
   - Trọng số PLM phụ (`ensemble_weights.json`): `bert = 0.536633`, `roberta = 0.100000`, `longformer = 0.363367`.
   - Ngưỡng gốc tối ưu: `0.66` (ràng buộc `max_fpr_constraint = 0.035`), được ánh xạ đơn điệu bằng `remap_prob_to_half` về ngưỡng mặc định `0.50` của API.
   - OOF Validation: `overall_accuracy = 97.00%`, `overall_auc = 99.21%`, `seen_human_fpr = 1.33%`, `cf_recall = 98.83%`.

2. **Tuyến Tiếng Việt (`vi_hybrid_stacking_v4.joblib` — 57,57 MB):**
   - Phiên bản: `v4_vi_blend`, tên gói: `specialists_v46`, lớp chính: `vi_blend.VietnameseBlend` (tổng `114` đặc trưng ghép từ `v4.6` và `specialists`).
   - Trọng số hiển thị PLM (`vi_ensemble_weights.json`): `phobert = 0.855`, `xlmr = 0.145`, `has_phobert_v3_anchor = true`, ngưỡng API trực tiếp `0.50`.
   - Các lớp Python bắt buộc để giải nén `joblib` khi chạy production:
     - `vi_blend.VietnameseBlend`
     - `hybrid_meta.DualBranchUnionClassifier`
     - `vi_distribution.DistributionBranch`, `vi_distribution.DistributionUnion`
     - `vi_lexical.VietnameseLexicalFeatures`
     - `vi_lexical_meta.LexicalUnion`
   - Tham số trộn đã chọn trên validation OOF 3 hạt giống chia nhóm theo văn bản nguồn (`validation_sha256 = 6cfc10b1b85a15ea783e2bc8de4631aea4bd6ceaf2676ee80517053a11e771f2`):
     - `seen_weight = 0.25` (25% `specialists` + 75% `v4.6` cho nhánh văn bản gốc)
     - `median_neg_ll = 2.785200834274292`
     - `upper_neg_ll = 3.5024256706237793` (`upper_quantile = 0.80`)
     - `anomaly_threshold = 0.47` (chỉ áp dụng cho nhánh bất thường ở vùng độ bất ngờ cao)
     - `decision_threshold = 0.50`
     - Hai gói nguồn (`source_sha256`):
       - `specialists`: `8bb7a0d9fc254a92d8136770abca9fb4ee141594a5c0c69287940c304709824c`
       - `v4.6`: `ee9c744d4c799108da324cbd4a4d498de3cd9b9872a8d0902e03d2eafcf73810`

---

## 2. Kết Quả Kiểm Định Chính Thức 11/11 Cổng (CUDA FP16 — 13/12/2026)

Nguồn dữ liệu: `backend/output/v3_baseline_full_dual_unseen_gate.json` vs `backend/output/v4_final_full_dual_unseen_gate.json` (`10.602` đầu vào độc nhất, thời gian đánh giá FP16: `907,13s` / `15 phút 07 giây`, `all_gates_passed = true`).

| # | Cổng kiểm định (100% tập Test) | Mẫu | v3 Baseline | **v4 FP16 Chính thức** | AUC v4 | F1 v4 | Yêu cầu | Kết quả |
|---:|---|---:|---:|---:|---:|---:|---:|:---:|
| 1 | EN gốc (`english_v2_test.csv`) | 1.200 | Acc 95,00% / FPR 6,33% | **Acc 95,67% / FPR 1,67%** | 98,74% | 95,55% | Acc ≥ 95%, FPR ≤ 5% | **PASS** |
| 2 | VI gốc (`vietnamese_v3_test.csv`) | 2.250 | Acc 98,31% / FPR 2,58% | **Acc 98,04% / FPR 3,02%** | 99,83% | 98,06% | Acc ≥ 98%, FPR ≤ 5% | **PASS** |
| 3 | TOEFL Zero-Shot (`toefl_dataset.csv`) | 252 | Acc 83,33% | **Acc 96,83%** (Rec 100,00%) | 99,76% | 96,92% | Acc ≥ 84% | **PASS** |
| 4 | EN `Qwen2.5` S1 (AI → Paraphrase) | 600 | Rec 99,50% | **Rec 99,83%** (BA 99,08%) | 99,83% | 99,09% | Rec ≥ 84% | **PASS** |
| 5 | EN `Qwen2.5` S2 (Human → Rewrite) | 600 | Rec 84,17% / BA 88,92% | **Rec 93,00% / BA 95,67%** | 99,07% | 95,55% | Rec ≥ 84%, BA ≥ 84% | **PASS** |
| 6 | EN `Phi-3.5` S1 (AI → Paraphrase) | 600 | Rec 97,50% | **Rec 99,83%** (BA 99,08%) | 99,82% | 99,09% | Rec ≥ 84% | **PASS** |
| 7 | EN `Phi-3.5` S2 (Human → Rewrite) | 600 | Rec 83,67% / BA 88,67% | **Rec 98,67% / BA 98,50%** | 99,75% | 98,50% | Rec ≥ 84%, BA ≥ 84% | **PASS** |
| 8 | VI `Qwen2.5` S1 (AI → Paraphrase) | 1.124 | Rec 98,31% | **Rec 99,29%** (BA 98,13%) | 99,90% | 98,15% | Rec ≥ 84% | **PASS** |
| 9 | VI `Qwen2.5` S2 (Human → Rewrite) | 1.126 | Rec 46,63% / BA 72,02% | **Rec 84,90% / BA 90,94%** | 97,30% | 90,36% | Rec ≥ 84%, BA ≥ 84% | **PASS** |
| 10 | VI `Phi-3.5` S1 (AI → Paraphrase) | 1.124 | Rec 62,19% | **Rec 91,81%** (BA 94,40%) | 99,11% | 94,25% | Rec ≥ 84% | **PASS** |
| 11 | VI `Phi-3.5` S2 (Human → Rewrite) | 1.126 | Rec 24,42% / BA 60,92% | **Rec 84,64% / BA 90,81%** | 98,17% | 90,20% | Rec ≥ 84%, BA ≥ 84% | **PASS** |

*Ghi chú đối chiếu CPU cuối (`specialists_v46_last_cpu.json`):* VI Qwen2.5 S2 đạt `84,99%` (BA `90,99%`), VI Phi-3.5 S2 đạt `84,64%` (BA `90,81%`), kiểm khớp `6.750/6.750` điểm với `max_abs_diff = 0.0`.

### 2.1. Hiệu năng Runtime & Bộ Kiểm Thử (`v4_runtime_fp16.json`, `v4_phase6_qa.json`)
- **GPU:** `NVIDIA GeForce RTX 3050 Laptop GPU` (FP16), nạp `8` mô hình trong **`24,96s`**.
- **VRAM đỉnh:** PyTorch allocated `0,96 GB` (`959.188.992 B`), PyTorch reserved `1,25 GB` (`1.249.902.592 B`), `nvidia-smi` toàn GPU nền `443 MiB` → đỉnh **`1.721 MiB` (`1,80 GB` hệ thập phân, tăng `+1.278 MiB` / `+1,34 GB`)**, dưới giới hạn `2,50 GB`.
- **Độ trễ suy luận 6 văn bản mẫu (gồm bài dài 896 từ EN & 1.288 từ VI + chấm từng câu `sentence_checks = true`):**
  - EN ngắn (16 từ, ấm máy): `1.795 ms` → lượt sau `504 ms`; EN dài (896 từ): `1.297 ms`.
  - VI ngắn (23 từ): `1.495 ms` → lượt sau `1.209 ms`; VI dài (1.288 từ): `1.844 ms`.
- **Kiểm thử tự động:**
  - `68/68` bài kiểm thử mô hình trên CPU PASS (`6,28s`).
  - `38/38` bài kiểm thử hệ thống trên CPU PASS (`237,10s`) và trên bộ v4 Production PASS (`122,27s`).
- **Giới hạn phương pháp luận cần ghi nhớ khi bảo vệ:** Các văn bản `Qwen2.5` và `Phi-3.5` luôn bị tách hoàn toàn khỏi tập huấn luyện và hiệu chuẩn; tuy nhiên nhóm đã quan sát kết quả trên bộ kiểm định này qua nhiều vòng phát triển, nên khuyến nghị bổ sung một tập Unseen độc lập hoàn toàn mới nếu đánh giá mở rộng.

---

## 3. Toàn Bộ Các Hạng Mục Codex Đã Thực Hiện (39 Commit — Ngày 13/12/2026)

Từ mốc `96a65f1` đến `a988cb9` (39 commit liên tiếp), Codex đã tiếp quản và hoàn thiện toàn bộ tuyến Tiếng Việt v4.3 → v4.6 → pha triển khai Production:

1. **Chống rò rỉ dữ liệu tuyệt đối & khóa toàn vẹn Hold-Out (`96a65f1` → `e4e7d7a`):**
   - Khôi phục an toàn checkpoint sinh dữ liệu Gemma-3-4B (`1.400` mẫu có truy xuất nguồn gốc, lọc lời dẫn biên tập).
   - Khóa SHA-256 toàn bộ 7 tệp tập kiểm định độc lập (`benchmark_sha256`).
   - Phát hiện và **chặn hoàn toàn nguồn Sailor2** khỏi dữ liệu huấn luyện/hiệu chuẩn VI vì Sailor2 phát triển trên nền Qwen (`test_train_vi_safety.py`, `test_merge_vi_v43_dataset.py`).
   - Ngăn nghiệm thu v4 khi thiếu mô hình hoặc rơi vào chế độ fallback; thêm đối chiếu SHA-256 của 27 tệp mô hình/tokenizer trước và sau kiểm định.
   - Đổi toàn bộ cơ chế chia fold OOF và hiệu chuẩn nội bộ trong stacking sang **gom nhóm theo văn bản gốc** (`GroupKFold` theo nguồn văn bản) để triệt tiêu rò rỉ giữa bản gốc và bản viết lại.

2. **Huấn luyện lại 3 backbone Tiếng Việt trên tập đã cách ly (`1975cbb` → `f8f0086`):**
   - `PhoBERT v4.3` & `PhoBERT v4.4` (bổ sung dữ liệu đối chứng Llama-3.1-8B + Gemma-3-4B).
   - `PhoBERT v3 Anchor` huấn luyện lại trên tập gốc đã lọc (`anchor_v43`).
   - `XLM-RoBERTa-base` (`xlmr_v43`, 512 tokens) hiệu chuẩn nhiệt độ chuẩn xác trên tập validation.

3. **Kiến trúc đa nhánh chuyên biệt & Bộ trộn Tiếng Việt `specialists + v4.6` (`677f743` → `e2480a0`):**
   - `train_vi_thresholds.py` + `hybrid_meta.py`: Chọn ngưỡng tối ưu trên 3 seed chia nhóm nguồn theo đồng thời Accuracy gốc (`≥ 98%`), FPR (`≤ 5%`) và Recall từng họ LLM.
   - `vi_lexical.py` + `vi_lexical_meta.py` (v4.5): Bổ sung đặc trưng cụm từ, dấu hiệu biên tập và nhịp câu tiếng Việt **chỉ học trên tập Train** (tránh rò rỉ Validation/Test).
   - `vi_distribution.py` (v4.6): Bổ sung nhánh thống kê phân phối kết hợp `NlpHUST/gpt2-vietnamese` và `PhoBERT` có kiểm soát mức báo nhầm.
   - `vi_blend.py`: Thiết kế và đóng gói `VietnameseBlend` trộn `25% specialists + 75% v4.6` cho nhánh văn bản gốc, dùng `v4.6` cho nhánh viết lại, và dùng độ bất ngờ GPT-2 (`-ll_mean`) để chọn nhánh bất thường tại ngưỡng nội bộ `0.47` — hiệu chuẩn từng đoạn trước khi gộp văn bản, đưa CPU lượt cuối đạt **11/11 cổng**.

4. **Tích hợp Production `HybridRuntime`, Kiểm định FP16 & Đồng bộ Tài liệu (`23e2bca` → `a988cb9`):**
   - `hybrid_runtime.py` + `inference.py`: Tích hợp trọn vẹn 8 mô hình v4 cho cả chấm văn bản lẫn chấm từng câu với cơ chế nạp tuần tự CPU↔GPU (`_resident` + `_DEVICE_LOCK`), ánh xạ đơn điệu ngưỡng EN `0.66 → 0.50`, khôi phục nhãn `Sliding-Window` cho bài dài.
   - `verify_v4_runtime.py`: Đo đỉnh VRAM FP16 thực tế `1,80 GB` trên RTX 3050 (`v4_runtime_fp16.json`).
   - Chạy kiểm định chính thức CUDA FP16 đạt `11/11` cổng (`v4_final_full_dual_unseen_gate.json`), chạy `68/68` test mô hình + `38/38` test hệ thống (`v4_phase6_qa.json`).
   - Cập nhật `.gitignore`, `docs/EXPERIMENT_LOG.md`, `README.md`, `AGENTS.md`.

### Danh sách đầy đủ 39 commit của Codex (mới nhất → cũ nhất)
```text
a988cb9  Đồng bộ kiến trúc và bảng 11 cổng v4 vào hướng dẫn dự án
6397032  Cập nhật README với kết quả và cách chạy bộ song ngữ v4
7e07625  Ghi đối chiếu v3 và v4 cùng giới hạn của bộ kiểm định Pha 6
c9b4d7f  Đưa cấu hình v4 qua đủ 11 cổng và 38 bài kiểm thử vào vận hành
d217908  Đo đỉnh VRAM khi chấm văn bản và câu với 8 mô hình FP16
fa7eefb  Xác nhận đủ 11 cổng v4 ở mốc 84 phần trăm trên toàn bộ tập kiểm thử
96af491  Khôi phục nhãn Sliding-Window cho bài dài trong API v4
2ad84cd  Loại hai tệp mô hình Hybrid đang chạy khỏi Git
23e2bca  Tích hợp Hybrid v4 cho chấm văn bản và từng câu với nạp tuần tự trên GPU
e2480a0  Đóng gói bộ kết hợp VI và kiểm tra hiệu chuẩn riêng theo từng đoạn
2b929ff  Ghi kết quả CPU đạt đủ 11 cổng ở ngưỡng 84 phần trăm
2fbe15f  Ghi kết quả trộn Specialists và v4.6 bằng CPU trên đủ 11 cổng
0550fbe  Bổ sung nhánh thống kê GPT-2 và PhoBERT có kiểm soát mức báo nhầm
4b0e1c2  Ghép đặc trưng từ vựng đúng schema khi kiểm định ứng viên tiếng Việt
f38f5b5  Huấn luyện hai nhánh tiếng Việt trên ba lần chia validation theo nguồn
e26cb0f  Cho phép ưu tiên độ chính xác gốc khi chọn ngưỡng validation tiếng Việt
22803ef  Bổ sung đặc trưng cụm từ và nhịp câu tiếng Việt chỉ học từ tập Train
f8f0086  Ghi kết quả PhoBERT v4.4 bổ sung dữ liệu đối chứng Llama
28e8722  Bổ sung ứng viên TriBranch kết hợp dự đoán toàn cục theo nhóm nguồn
677f743  Chọn ngưỡng tiếng Việt theo cả độ chính xác, báo nhầm và recall từng họ
f268460  Kiểm tra nguồn dữ liệu Llama và Gemma cho vòng tiếng Việt v4.4
177b0d8  Ghi kết quả validation của XLM-R trên dữ liệu tiếng Việt v4.3
92e637b  Đồng bộ phiên bản và nhiệt độ hiệu chuẩn với bộ stacking v4.3
4528cd0  Ghi kết quả PhoBERT tham chiếu huấn luyện lại trên dữ liệu gốc đã lọc
1975cbb  Lưu kết quả validation của PhoBERT v4.3 trên dữ liệu đã cách ly
93d4c46  Ghi kết quả kiểm tra 1.400 mẫu Gemma và bộ dữ liệu tiếng Việt v4.3
3d2aee8  Giữ cùng nhóm nguồn khi hiệu chuẩn nội bộ các nhánh tiếng Việt
dee61db  Đối chiếu SHA-256 mô hình và tokenizer trước và sau kiểm định
0a00fb9  Xác thực cache và hiệu chuẩn theo từng fold stacking tiếng Việt
e4e7d7a  Lọc lời dẫn biên tập sau khi xác minh nguồn VI v4.3
5bcfab4  Chặn nghiệm thu v4 khi thiếu mô hình hoặc dùng cấu hình dự phòng
416ae10  Đối chiếu nguồn và cách ly dữ liệu VI v4.3
f572951  Chia nhóm stacking theo nguồn gốc văn bản tiếng Việt
2ed5bb8  Kiểm thử hạn ngạch, nguồn và khả năng khôi phục checkpoint Gemma
84e248f  Hiệu chuẩn PhoBERT và XLM-R trên tập validation, giảm bộ nhớ huấn luyện
5681379  Loại dữ liệu tạm và tệp mô hình v4 trong thư mục con khỏi Git
e8a8bf7  Chặn nguồn Qwen phái sinh và trùng tập khi huấn luyện tiếng Việt
a03eaca  Khóa và kiểm tra toàn vẹn bộ kiểm định độc lập
96a65f1  Khôi phục an toàn checkpoint Gemma và sinh đủ 1.400 mẫu có nguồn gốc
```

---

## 4. Bảng Mã Băm SHA-256 Toàn Vẹn Triển Khai (27 Artifact + 7 Benchmark)

### 4.1. 27 Tệp Triển Khai trong `backend/output/`
- `bert_best.pt`: `e3e653e5ed1cdc66bf56889ba6e069258782359522ed48197b8e7dcb07c270ae`
- `roberta_best.pt`: `a5b0b5e81b1cc801b2f3ea75d2692c6f93a053d5eaf7f11a930fc334b9e3d315`
- `longformer_best.pt`: `3db93a4cdc218265c3c04bb31e9d7057347be24c9089f45e7be41134fa81bf60`
- `phobert_best.pt`: `a3b0572d8124161b4d69cc440d2650b29c4f7fa8afe37272ca45b0b61e6e1859`
- `phobert_v3_anchor.pt`: `55ba10263887f3d074c5c2e705e26c12a95702d893d128cb992986c562a6f3cc`
- `xlmr_vi_best.pt`: `7614cc8f105d3b6d4679970d9ecc372c892a80f52329ae9caa34d5d9b3814d01`
- `en_hybrid_stacking_v4.joblib`: `5f40cfda0f1306c3c51873d3727151352a2eae1d3897bb049b2daab3feea59e5`
- `vi_hybrid_stacking_v4.joblib`: `a812ae644d0f9dd4bbc7f2d17f45bc39ed5b156663f3c91608735316febfe06b`
- `stacking_meta_learner.joblib`: `35db9b558c3172333464c8f139548d708871e14a45c3e99d673153ef47485d24`
- `ensemble_weights.json`: `8ce7088f3dccd904aed2b29082a9ac91ab163e9acbbfc5a776568ae247eaab5e`
- `vi_ensemble_weights.json`: `bde2a0a7efa3a600bc022aee3f62f2aa34372cd52941741f085335d2e674c251`
- `en_temperature.json`: `9fc3f9230bfc76e8882b48c52dc24f4ad3ec8b33c1aa1c2d6ceb9c6b8da449b8`
- `phobert_temperature.json`: `0c7a06beb804adb4db085339e9153262de3d5f27d30acdf3998128813ac3bc28`
- `phobert_v3_anchor_temperature.json`: `9aa03fbfdf7234a0f32945f083326c39edb0fde1e12aae99fdc371544ccc96d7`
- `xlmr_vi_temperature.json`: `f076906ace8388c1f75c63ce0566ff2f6c697c404e08ce548aae239128c84a2b`
- `tokenizer_bert/` (`tokenizer.json`, `tokenizer_config.json`), `tokenizer_roberta/`, `tokenizer_longformer/`, `tokenizer_phobert/`, `tokenizer_xlmr_vi/`: đối chiếu 12/12 tệp khớp `v4_final_full_dual_unseen_gate.json`.

### 4.2. 7 Tệp Tập Kiểm Định Độc Lập (`backend/data/`)
- `english_v2_test.csv`: `9ac2784cc3ffc457742f422fe75c6f0f2403acdad8fcd22ff465078a2354c939`
- `vietnamese_v3_test.csv`: `73de1b25832e377eb5350f3dea319b3312e4303afaf57303146d6e6e5661ed9d`
- `toefl_dataset.csv`: `d020cb1fea06e4db9aaff142103e2b34411fb35bed7ef2ff1b8876d84b687718`
- `unseen_holdout/en_test_holdout_qwen25.csv`: `dc3639a8c4cf49e0c08a4eb8f2fca43c7488194791c9026a1565b6d7e91072d9`
- `unseen_holdout/vi_test_holdout_qwen25.csv`: `ca282f2a61c3fad6d51cc875ab14c8a7a59778e66ee3f38a9c5121a02057c6a9`
- `unseen_holdout/en_test_holdout_phi35.csv`: `0511418dfbf9e8d454c80b282f87b3dbc638c7f29be37aec31091e9078aaae71`
- `unseen_holdout/vi_test_holdout_phi35.csv`: `11cc9d3c2bfe8ad17ad1bd5377f14c2cc8306755fcee2fbf330ea70267988637`
