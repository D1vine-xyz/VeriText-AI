# Nhật Ký Thực Nghiệm Nâng Cấp Độ Bền Vững Unseen LLM (VeriText AI v4)

Tài liệu này lưu trữ **100% số liệu thực tế đọc trực tiếp từ các tệp JSON/CSV** trong `backend/output/`, phục vụ đối chứng khoa học Trước (`v3`) vs Sau (`v4`) và kiểm duyệt Cổng Thăng Hạng cứng (`ml-unseen-gate.md`).

## 1. Quy ước Chống Data Leakage & Dữ liệu Toàn tập
- **Họ LLM Hold-Out Độc lập (STRICTLY TEST-ONLY — Cấm xuất hiện trong Train/Val/Calibration/Stacking):**
  - Họ #1 (Alibaba): `Qwen/Qwen2.5-1.5B-Instruct` (`arch=qwen2`)
  - Họ #2 (Microsoft): `microsoft/Phi-3.5-mini-instruct` (`arch=phi3`)
- **Họ LLM Tăng cường Đối chứng Paired Counterfactual (TRAIN/VAL ONLY):**
  - Google Gemma-2: `unsloth/gemma-2-2b-it` (`arch=gemma2`)
  - Meta Llama-3.2: `unsloth/Llama-3.2-3B-Instruct` (`arch=llama`)
  - TII Falcon-3: `tiiuae/Falcon3-3B-Instruct` (`arch=llama`)
- **Quy mô tập kiểm định 100% (Full Test Suite):**
  - Tiếng Anh (`english_v2_test.csv`): `1.200` mẫu (`600 Human` + `600 AI`) -> `1.200` biến đổi Unseen / mỗi họ LLM.
  - Tiếng Việt (`vietnamese_v3_test.csv`): `2.250` mẫu (`1.126 Human` + `1.124 AI`) -> `2.250` biến đổi Unseen / mỗi họ LLM.
  - TOEFL Zero-Shot (`toefl_dataset.csv`): `252` mẫu (`126 Human` + `126 AI`).

## 2. Cổng Thăng Hạng Cứng (Hard Promotion Gate)
| Tiêu chí nghiệm thu | Ngưỡng bắt buộc |
| --- | --- |
| EN Full Test gốc (`1.200` mẫu) | Accuracy `>= 95.00%`, FPR `<= 5.00%` |
| VI Full Test gốc (`2.250` mẫu) | Accuracy `>= 98.00%`, FPR `<= 5.00%` |
| TOEFL Zero-Shot (`252` mẫu) | Accuracy `>= 84.00%` |
| EN Unseen S1 (`600` AI -> Paraphrase, Qwen2.5 & Phi-3.5) | Recall / Accuracy `>= 84.00%` |
| EN Unseen S2 (`600` Human -> Rewrite, Qwen2.5 & Phi-3.5) | Recall `>= 84.00%`, Balanced Acc `>= 84.00%` |
| VI Unseen S1 (`1.124` AI -> Paraphrase, Qwen2.5 & Phi-3.5) | Recall / Accuracy `>= 84.00%` |
| VI Unseen S2 (`1.126` Human -> Rewrite, Qwen2.5 & Phi-3.5) | Recall `>= 84.00%`, Balanced Acc `>= 84.00%` |
| Tài nguyên & Hệ thống | Local RTX 3050 VRAM FP16 `<= 2.50 GB`, `38/38` unittest PASS |

## 3. Lịch sử Các Mốc Thực Nghiệm

### Mốc 0 — Sao lưu Trạng thái v3 Hiện hành (`backup_v3_stable`)
- Thời điểm: `2026-12-12`
- Đã sao lưu toàn bộ `15` tệp trọng số/cấu hình v3 (`bert_best.pt`, `roberta_best.pt`, `longformer_best.pt`, `phobert_best.pt`, `stacking_meta_learner.joblib`, `ensemble_weights.json`, `en_temperature.json`, `phobert_temperature.json`, và các tệp `*_results.json`) sang `backend/output/backup_v3_stable/`.
- Baseline v3 công bố trước chiến dịch (mẫu nhỏ `N=50/ngôn ngữ` trên `Qwen2.5-1.5B-Instruct`, nguồn `backend/output/unseen_llm_degradation_results.json`):
  - **EN Ensemble v3:** Full Test gốc Acc `95.08%` (`F1 95.14%`, `AUC 98.60%`); TOEFL Zero-Shot `83.33%`; Qwen2.5 mẫu nhỏ S1 Paraphrase Acc `98.00%` / Recall `100.00%`, **S2 Human->AI Rewrite Acc `82.00%` / Recall `68.00%`** (`-16.00%` Acc).
  - **VI PhoBERT v3:** Full Test gốc Acc `98.58%` (`F1 98.59%`, `AUC 99.89%`); Qwen2.5 mẫu nhỏ S1 Paraphrase Acc `100.00%` / Recall `100.00%`, **S2 Human->AI Rewrite Acc `78.00%` / Recall `56.00%`** (`-22.00%` Acc).

### Mốc 1 — Pha 1 Baseline v3 Hoàn Chỉnh trên 100% Tập Test + Full Hold-Out Cả 2 Họ Unseen (`Qwen2.5` & `Phi-3.5`)
- Nguồn số liệu trực tiếp: `backend/output/v3_baseline_full_dual_unseen_gate.json` & `backend/output/v3_baseline_full_dual_unseen_errors.csv` (`10.602` văn bản độc nhất chấm trong `259,8s` trên RTX 3050 FP16).
  - Bộ Hold-Out #1 (`Qwen/Qwen2.5-1.5B-Instruct`): sinh `3.447/3.450` (`99,91%`) trên Kaggle T4 (`1.200/1.200` EN + `2.247/2.250` VI).
  - Bộ Hold-Out #2 (`microsoft/Phi-3.5-mini-instruct`): sinh `3.380/3.450` (`97,97%`) trên Kaggle T4 (`1.200/1.200` EN + `2.180/2.250` VI).
- Kết quả **11 Cổng Thăng Hạng** cho bản **v3 hiện hành** (chỉ đạt **5/11 PASS**, **6/11 FAIL**):
  | # | Kịch bản kiểm định (100% tập Test) | Kết quả thực tế v3 | Trạng thái cổng |
  | --- | --- | --- | --- |
  | 1 | EN Full Test gốc (`1.200` mẫu) | Acc `95.00%`, **FPR `6.33%`**, AUC `98.60%` | **FAIL** (`FPR > 5.00%`) |
  | 2 | VI Full Test gốc (`2.250` mẫu) | Acc `98.31%`, FPR `2.58%`, AUC `99.87%` | PASS |
  | 3 | TOEFL Zero-Shot (`252` mẫu) | **Acc `83.33%`**, Rec `100.00%`, AUC `96.81%` | **FAIL** (`Acc < 84.00%`) |
  | 4 | EN `Qwen2.5` S1 Paraphrase (`600` AI) | Recall `99.50%`, Bal Acc `96.58%`, AUC `99.65%` | PASS |
  | 5 | EN `Qwen2.5` S2 Rewrite (`600` Human) | Recall `84.17%`, Bal Acc `88.92%`, AUC `94.88%` | PASS (sát mép; `OpenQA 31.4%`, `Medicine 60.0%`) |
  | 6 | VI `Qwen2.5` S1 Paraphrase (`1.124` AI) | Recall `98.31%`, Bal Acc `97.87%`, AUC `99.38%` | PASS |
  | 7 | VI `Qwen2.5` S2 Rewrite (`1.126` Human) | **Recall `46.63%`**, **Bal Acc `72.02%`**, AUC `81.47%` | **FAIL NẶNG** (`601/1.126` bị sót) |
  | 8 | EN `Phi-3.5` S1 Paraphrase (`600` AI) | Recall `97.50%`, Bal Acc `95.58%`, AUC `99.49%` | PASS |
  | 9 | EN `Phi-3.5` S2 Rewrite (`600` Human) | **Recall `83.67%`**, Bal Acc `88.67%`, AUC `93.40%` | **FAIL** (`Rec < 84.00%`) |
  | 10 | VI `Phi-3.5` S1 Paraphrase (`1.124` AI) | **Recall `62.19%`**, **Bal Acc `79.81%`**, AUC `92.93%` | **FAIL** |
  | 11 | VI `Phi-3.5` S2 Rewrite (`1.126` Human) | **Recall `24.42%`**, **Bal Acc `60.92%`**, AUC `62.33%` | **FAIL NẶNG** |
- **Chẩn đoán 2 gốc rễ lớn nhất cho v4:**
  1. **Domain-Shortcut Bias trên Tiếng Việt & Tiếng Anh:** 6 thể loại VI (`Sach_TriThuc 4.44%`, `PhapLuat_ChinhThong 16.00%`, `HocThuat_BachKhoa 16.67%`, `GiaoDuc_HocThuat 42.22%`, `CongNghe_KhoaHoc 43.93%`, `BaoChi_TruyenThong 51.33%`) chiếm `82,5%` lỗi FN trên Qwen2.5 -> đã nâng `gen_aug_vi_v4` lên `4.200` cặp Paired Counterfactual trọng tâm 6 thể loại này.
  2. **Dịch chuyển phân phối từ vựng ở LLM nhỏ đa ngôn ngữ (`Phi-3.5` Tiếng Việt):** Kiểm tra mẫu thực tế cho thấy `Phi-3.5-mini-instruct` viết Tiếng Anh rất mượt nhưng ở Tiếng Việt sinh câu lủng củng / sai ngữ pháp / ngoại lai (perplexity cực cao theo `NlpHUST/gpt2-vietnamese`), khiến đơn mô hình PhoBERT v3 nhầm là "không mượt kiểu ChatGPT -> Human". Việc kết hợp **Dual-PLM (`PhoBERT v2` + `XLM-RoBERTa 512`)** cùng **đặc trưng thống kê Zero-Shot (`NlpHUST/gpt2-vietnamese`: `ll_mean`, `ll_q10`, `curvature`, `entropy`)** trong **Hybrid Stacking phi tuyến** sẽ bắt đồng thời cả AI quá mượt (`Qwen2.5`) lẫn AI dịch chuyển phân phối bất thường (`Phi-3.5`) mà không bao giờ dùng dữ liệu Hold-Out để train!

### Mốc 2 — Pha 2 Hoàn tất Sinh Dữ Liệu Đối Chứng Paired Counterfactual Đa Họ LLM (0% Data Leakage)
- **Tiếng Anh (`english_v3` — nguồn `backend/data/counterfactual_v4/aug_en_v3_summary.json`):**
  - 3 họ LLM hoàn toàn tách biệt với Hold-Out: `unsloth/gemma-2-2b-it` (`1.200/1.200`), `unsloth/Llama-3.2-3B-Instruct` (`1.200/1.200`), `tiiuae/Falcon3-3B-Instruct` (`1.200/1.200`) -> **`3.600/3.600` (`100.00%`)**.
  - Kiểm tra chống rò rỉ SHA-256 sang `english_v2_test.csv`: **`0` trùng lặp** (`train` & `val`).
  - `english_v3_train.csv`: **`12.600` mẫu** (`4.800` Human + `4.800` AI gốc + `2.400` Paired Human->AI Rewrite + `600` AI Paraphrase; tổng `sample_weight` cân bằng tuyệt đối `6.000 : 6.000`).
  - `english_v3_val_ext.csv`: **`1.800` mẫu** (`1.200` Seen Val + `600` Cross-Family Counterfactual Val).
- **Tiếng Việt (`vietnamese_v4` — nguồn `backend/data/counterfactual_v4/aug_vi_v4_summary.json`):**
  - 3 họ LLM tách biệt Hold-Out: `unsloth/gemma-2-2b-it` (`2.774/2.775`), `unsloth/Llama-3.2-3B-Instruct` (`1.942/1.942`), `tiiuae/Falcon3-3B-Instruct` (`822/833`) -> **`5.538/5.550` (`99.78%`)**.
  - Kiểm tra chống rò rỉ SHA-256 sang `vietnamese_v3_test.csv`: **`0` trùng lặp** (`train` & `val`).
  - `vietnamese_v4_train.csv`: **`15.091` mẫu** (`5.250` Human + `5.250` AI gốc + `4.195` Paired Human->AI Rewrite phủ đủ 13 thể loại + `396` AI Paraphrase; tổng `sample_weight` cân bằng tuyệt đối `7.767 : 7.767`).
  - `vietnamese_v4_val_ext.csv`: **`3.197` mẫu** (`2.250` Seen Val + `947` Cross-Family Counterfactual Val).

### Mốc 3 — Pha 3 & 4 Hoàn Tất Toàn Bộ Tuyến Tiếng Anh v4 (6/6 Cổng EN PASS Tuyệt Đối) & Vòng Lặp Tự Chữa Lành VI v4.0 -> v4.1 -> v4.2
- **Nguồn số liệu trực tiếp:** `backend/output/v4_candidate/en_hybrid_stacking_report.json`, `backend/output/v4_candidate/v4_0_vi_preview_gate.json`, `backend/output/v4_candidate/v4_1_en_verified_gate.json`.
- **Tuyến Tiếng Anh v4 (`BERT v4 + RoBERTa v4 + Longformer 1024 v4 + 21 Zero-Shot/XAI -> hgb_calibrated_d4`, `th=0.660`) — ĐẠT 6/6 CỔNG EN:**
  | Cổng EN (100% tập Test) | v3 Baseline | **v4.1 Verified** | Trạng thái |
  | --- | --- | --- | --- |
  | 1. EN Base (`1.200` mẫu) | Acc `95.00%`, FPR `6.33%` (FAIL) | **Acc `95.67%`, FPR `1.67%`, AUC `98.73%`** | **PASS** |
  | 3. TOEFL Zero-Shot (`252` mẫu) | Acc `83.33%`, AUC `96.81%` (FAIL) | **Acc `96.83%`, Rec `100.00%`, AUC `99.77%`** | **PASS (`+13.50%`)** |
  | 4. EN `Qwen2.5` S1 (`600` AI) | Rec `99.50%`, Bal `96.58%` | **Rec `99.83%`, Bal `99.08%`, AUC `99.83%`** | **PASS** |
  | 5. EN `Qwen2.5` S2 (`600` Human) | Rec `84.17%`, Bal `88.92%` | **Rec `92.67%`, Bal `95.50%`, AUC `99.07%`** | **PASS (`+8.50%`)** |
  | 8. EN `Phi-3.5` S1 (`600` AI) | Rec `97.50%`, Bal `95.58%` | **Rec `99.83%`, Bal `99.08%`, AUC `99.82%`** | **PASS** |
  | 9. EN `Phi-3.5` S2 (`600` Human) | Rec `83.67%`, Bal `88.67%` (FAIL) | **Rec `98.67%`, Bal `98.50%`, AUC `99.75%`** | **PASS (`+15.00%`)** |
- **Tuyến Tiếng Việt v4.0 / v4.1 (Vòng lặp Tự Chữa Lành — 8/11 tổng cổng đã PASS, đang nâng cấp lên v4.2):**
  - `v4.0` (`PhoBERT v4 + ViSoBERT v4 + 16 ZS/XAI`): kéo `VI Qwen2.5 S2` từ `46.63% -> 81.88%` (`AUC 96.00%`), `VI Phi-3.5 S1` từ `62.19% -> 83.72%` (`AUC 97.65%`), `VI Phi-3.5 S2` từ `24.42% -> 63.77%` (`AUC 94.79%`).
  - `v4.1c` (`+ PhoBERT v3 Anchor + 21 ZS/XAI + 6 HumanNorm`): đẩy `VI Base` lên **`98.67%`** (`FPR 1.33%`, `AUC 99.83%` — vượt bản v3), nhưng `ViSoBERT` (pretrain mạng xã hội) yếu trên văn ngoại lai (`Phi-3.5 S2 AUC 76.2%`) và dữ liệu huấn luyện v4 mới chỉ có `750` mẫu `Falcon-3` đại diện cho nhóm LLM hướng Anh hóa.
  - **Hành động nâng cấp v4.2 (đang thực thi song song trên Kaggle T4):**
    1. Sinh thêm `4.350` mẫu đối chứng đa họ LLM mới không thuộc Hold-Out (`ibm-granite/granite-3.1-2b-instruct`, `HuggingFaceTB/SmolLM2-1.7B-Instruct` / `01-ai/Yi-1.5-6B-Chat`, `tiiuae/Falcon3-3B-Instruct`) phủ sâu các thể loại khó (`VanTho_TruyenThong`, `HocThuat_BachKhoa`, `VanHoc_KinhDien`, `CongNghe_KhoaHoc`, `Sach_TriThuc`, `AI_VanHoc_Truyen`).
    2. Thay thế `ViSoBERT` bằng **Full Un-frozen `FacebookAI/xlm-roberta-base` (512 tokens)** huấn luyện trên Kaggle T4 16 GB kết hợp tinh chỉnh **`PhoBERT v4.2`** trên RTX 3050 (chọn checkpoint theo `0.4*Seen_AUC + 0.6*CF_vs_Human_AUC`) và đặc trưng **Cross-LM Zero-Shot (`gpt2` EN vs `NlpHUST/gpt2-vietnamese`, `0 MB` VRAM bổ sung)**.

### Mốc 4 — Kết hợp hai bộ phân loại tiếng Việt trên CPU

Ở các vòng sau v4.2, bộ lọc nguồn loại cả Sailor2 khỏi dữ liệu huấn luyện và hiệu chuẩn VI vì [Sailor2 có nền tảng Qwen](https://huggingface.co/sail/Sailor2-8B#model-summary). Xem [kiểm thử bộ lọc dữ liệu](../backend/test_merge_vi_v43_dataset.py) và [kiểm thử trước huấn luyện](../backend/test_train_vi_safety.py).

Lượt cuối dùng lại các điểm đã trích xuất trên CPU. Không huấn luyện thêm. Các tham số được chọn trên tập validation bằng dự đoán ngoài từng phần, chia nhóm theo văn bản nguồn với ba hạt giống ngẫu nhiên. [Hàm kết hợp](../backend/vi_blend.py) trộn điểm phân loại văn bản gốc theo tỷ lệ 25% specialists và 75% v4.6. Nhánh phát hiện viết lại dùng v4.6. Độ bất ngờ của từ theo GPT-2 giúp chọn nhánh phát hiện bất thường. Ngưỡng nội bộ 0,47 chỉ áp dụng cho nhánh này ở nhóm có độ bất ngờ cao.

[Lượt CPU cuối](../backend/output/v4_candidate/specialists_v46_last_cpu.json) đạt Recall VI S2 84,64% với Phi-3.5 và 84,99% với Qwen2.5. Khi nạp lại gói, 6.750 điểm VI trùng khớp hoàn toàn. Sáu cổng EN và TOEFL dùng lại kết quả đã đối chiếu mã băm. Lượt FP16 bên dưới chạy lại cả hai ngôn ngữ từ văn bản đầu vào.

### Mốc 5 — Pha 6 hoàn tất ngày 13/12/2026

**11/11 cổng đạt ở v4** so với **5/11 ở v3** trên cùng bộ kiểm định. Giữ nguyên mốc 84,00% cho S2. Đối chiếu [báo cáo v3](../backend/output/v3_baseline_full_dual_unseen_gate.json) và [báo cáo v4 FP16](../backend/output/v4_final_full_dual_unseen_gate.json).

| Cổng | Chỉ số | v3 | v4 | Yêu cầu |
|---|---|---:|---:|---:|
| EN gốc | Accuracy / FPR | 95,00% / 6,33% | 95,67% / 1,67% | ≥ 95,00% / ≤ 5,00% |
| VI gốc | Accuracy / FPR | 98,31% / 2,58% | 98,04% / 3,02% | ≥ 98,00% / ≤ 5,00% |
| TOEFL | Accuracy | 83,33% | 96,83% | ≥ 84,00% |
| EN Qwen2.5 S1 | Recall | 99,50% | 99,83% | ≥ 84,00% |
| EN Qwen2.5 S2 | Recall / BA | 84,17% / 88,92% | 93,00% / 95,67% | ≥ 84,00% / ≥ 84,00% |
| EN Phi-3.5 S1 | Recall | 97,50% | 99,83% | ≥ 84,00% |
| EN Phi-3.5 S2 | Recall / BA | 83,67% / 88,67% | 98,67% / 98,50% | ≥ 84,00% / ≥ 84,00% |
| VI Qwen2.5 S1 | Recall | 98,31% | 99,29% | ≥ 84,00% |
| VI Qwen2.5 S2 | Recall / BA | 46,63% / 72,02% | 84,90% / 90,94% | ≥ 84,00% / ≥ 84,00% |
| VI Phi-3.5 S1 | Recall | 62,19% | 91,81% | ≥ 84,00% |
| VI Phi-3.5 S2 | Recall / BA | 24,42% / 60,92% | 84,64% / 90,81% | ≥ 84,00% / ≥ 84,00% |

S1 là AI diễn đạt lại văn bản AI. S2 là AI viết lại văn bản người. BA là độ chính xác cân bằng. FPR là tỷ lệ bài của người bị gắn nhãn AI. Accuracy trên tập VI gốc giảm từ 98,31% xuống 98,04%. FPR tăng từ 2,58% lên 3,02%.

Bộ kiểm định gồm 10.602 đầu vào. [Bảng lỗi theo miền](../backend/output/v4_final_full_dual_unseen_errors.csv) giữ cả nhóm có ít mẫu. Trong tập VI, 3 bản Qwen2.5 và 70 bản Phi-3.5 có cờ `gen_ok=False` nhưng vẫn có văn bản. Có 2 bản Qwen2.5 trùng bản gốc sau chuẩn hóa khoảng trắng. Tất cả vẫn được tính để giữ nguyên mẫu số.

**Giới hạn diễn giải.** Các văn bản Qwen2.5 và Phi-3.5 được tách khỏi dữ liệu huấn luyện và hiệu chuẩn. Nhóm đã xem kết quả trên bộ này qua nhiều vòng phát triển nên cần một tập mới để đánh giá độc lập. Kết quả trong bảng đo bộ phân loại qua `evaluate_full_unseen_gate.py` với `--mode v4_candidate`, `--batch_size 2` và `--longformer_batch_size 2`. Kiểm thử API bên dưới đánh giá hoạt động của hệ thống riêng.

#### Đưa vào sử dụng

- **Tiếng Anh** dùng BERT, RoBERTa và Longformer kết hợp đặc trưng GPT-2 qua bộ phân loại xếp chồng.
- **Tiếng Việt** dùng PhoBERT, PhoBERT đối chiếu, XLM-R và GPT-2 tiếng Việt. Bộ kết hợp `specialists` và `v4.6` chấm cả văn bản lẫn từng câu.

API giữ ngưỡng mặc định 0,5. Điểm EN được ánh xạ đơn điệu để ngưỡng gốc 0,66 tương ứng với 0,5. VI dùng trực tiếp ngưỡng 0,5. Các mô hình nằm trên RAM và lần lượt chuyển lên GPU khi cần. Trên RTX 3050 Laptop, [phép đo FP16](../backend/output/v4_runtime_fp16.json) ghi nhận đỉnh toàn GPU 1,80 GB, tăng 1,34 GB so với nền. Giới hạn là 2,50 GB. Đã đo 6 lượt chấm văn bản, gồm bài nhiều đoạn, và kiểm tra phân tích từng câu. PyTorch giữ tối đa 1,25 GB. `nvidia-smi` lấy mẫu mỗi 100 ms, từ mức nền 443 MiB đến đỉnh 1721 MiB.

[Kiểm thử](../backend/output/v4_phase6_qa.json) đạt 68/68 bài cho mô hình và 38/38 bài cho hệ thống trên bộ v4 trong `backend/output/`. SHA-256 của 27 tệp triển khai và 15 tệp tham chiếu khớp báo cáo. Cả 15 tệp trong `backup_v3_stable/` vẫn nguyên vẹn. Các tệp và thư mục đang dùng trước khi chuyển bản được giữ riêng trong `backup_before_phase6/`.

Để kiểm tra lại trên máy đã có bộ trọng số, chạy từ thư mục gốc với GPU đang rảnh. Hai lệnh tạo báo cáo riêng và chạy lần lượt.

```powershell
.\venv\Scripts\python.exe backend/evaluate_full_unseen_gate.py --mode v4_candidate --models_dir backend/output --holdout_dir backend/data/unseen_holdout --device cuda --batch_size 2 --longformer_batch_size 2 --output_json backend/output/v4_candidate/recheck.json --error_csv backend/output/v4_candidate/recheck_errors.csv
.\venv\Scripts\python.exe backend/verify_v4_runtime.py --models_dir backend/output --report backend/output/v4_candidate/recheck_vram.json
```
