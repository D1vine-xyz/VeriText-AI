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

### Mốc 1A — Pha 1 Baseline v3 trên 100% Tập Test Gốc + Full Hold-Out Qwen2.5 (`Qwen/Qwen2.5-1.5B-Instruct`)
- Nguồn số liệu trực tiếp: `backend/output/v3_baseline_full_qwen25_gate.json` & `backend/output/v3_baseline_full_qwen25_errors.csv` (`7.152` văn bản độc nhất chấm trong `184,6s` trên RTX 3050 FP16; bộ Hold-Out `Qwen2.5` sinh trên Kaggle T4 đạt `3.447/3.450 = 99,91%` thành công).
- Kết quả Cổng Thăng Hạng cho bản **v3 hiện hành**:
  | Kịch bản kiểm định (100% tập Test) | Kết quả thực tế v3 | Trạng thái cổng |
  | --- | --- | --- |
  | EN Full Test gốc (`1.200` mẫu) | Acc `95.00%`, **FPR `6.33%`**, AUC `98.60%` | **FAIL** (`FPR > 5.00%`) |
  | VI Full Test gốc (`2.250` mẫu) | Acc `98.31%`, FPR `2.58%`, AUC `99.87%` | PASS |
  | TOEFL Zero-Shot (`252` mẫu) | Acc **`83.33%`**, Rec `100.00%`, AUC `96.81%` | **FAIL** (`Acc < 84.00%`) |
  | EN `Qwen2.5` S1 Paraphrase (`600` AI) | Recall `99.50%`, Bal Acc `96.58%`, AUC `99.65%` | PASS |
  | EN `Qwen2.5` S2 Rewrite (`600` Human) | Recall `84.17%`, Bal Acc `88.92%`, AUC `94.88%` | PASS (mép dưới; `OpenQA 31.4%`, `Medicine 60.0%`, `WikiCSAI 66.7%`, `ELI5 68.0%`, `Finance 72.0%`) |
  | VI `Qwen2.5` S1 Paraphrase (`1.124` AI) | Recall `98.31%`, Bal Acc `97.87%`, AUC `99.38%` | PASS |
  | VI `Qwen2.5` S2 Rewrite (`1.126` Human) | **Recall `46.63%`**, **Bal Acc `72.02%`**, AUC `81.46%` | **FAIL NẶNG** (`601/1.126` bài bị sót!) |
- Chẩn đoán nguyên nhân gốc VI S2 (`6` thể loại chiếm `496/601 = 82.5%` tổng lỗi FN): `Sach_TriThuc` (`4.44%`), `PhapLuat_ChinhThong` (`16.00%`), `HocThuat_BachKhoa` (`16.67%`), `GiaoDuc_HocThuat` (`42.22%`), `CongNghe_KhoaHoc` (`43.93%`), `BaoChi_TruyenThong` (`51.33%`). Đã nâng hạn mức sinh đối chứng `gen_aug_vi_v4` lên `4.200` cặp Paired Human->AI Rewrite phủ trọng tâm 6 thể loại này.

*(Mốc 1B cho Phi-3.5 và các vòng lặp v4.0, v4.1... sẽ được cập nhật trực tiếp ngay khi hoàn tất.)*
