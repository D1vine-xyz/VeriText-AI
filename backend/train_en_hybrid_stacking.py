"""
Pipeline Huấn Luyện EN Hybrid Stacking Meta-Learner (VeriText AI v4)
Kết hợp 3 Backbone PLM Tiếng Anh (BERT + RoBERTa + Longformer 1024) với 16 Đặc trưng Bất Biến
Theo Họ LLM (Analytical Fast-DetectGPT Zero-Shot Statistics + Linguistic XAI).

Đặc điểm thiết kế an toàn & chống rò rỉ:
1. Tuân thủ tuyệt đối `ml-unseen-gate.md`:
   - Kiểm tra Zero-Leakage trên `val_ext_csv` — chặn đứng nếu có bất kỳ dòng Qwen/* hay Phi-*.
2. Trích xuất tuần tự an toàn cho RTX 3050 4 GB VRAM (và Kaggle Tesla T4):
   - Nạp từng mô hình 1 -> trích xuất xong toàn bộ các split -> giải phóng sạch GPU VRAM (`unload` + `empty_cache`)
     trước khi nạp mô hình tiếp theo:
       BERT -> unload -> RoBERTa -> unload -> Longformer -> unload -> GPT-2 ZeroShotFeatureExtractor -> unload.
   - Đỉnh VRAM < 800 MB mọi thời điểm.
3. Hiệu chuẩn Temperature Scaling (`en_temperature.json`) trên `val_ext`.
4. Vector đặc trưng Hybrid Stacking cố định (`26` chiều = `10 PLM + 16 Zero-Shot/XAI`):
   - `p_bert, p_roberta, p_longformer` (3 xác suất đã hiệu chuẩn Temperature)
   - `z_bert, z_roberta, z_longformer` (3 logit đã chia Temperature, clip `[-13.8, 13.8]`)
   - `mean_p, max_p, min_p, std_p` (4 đặc trưng đồng thuận / bất đồng giữa 3 PLM)
   - 16 đặc trưng từ `ZeroShotFeatureExtractor(lang="en")`
5. Stratified 5-Fold Cross-Validation chọn siêu tham số tối ưu giữa:
   - Regularized `LogisticRegression` (`C in [0.05, 0.1, 0.25, 0.5, 1.0, 2.0]`)
   - Calibrated `HistGradientBoostingClassifier`
   - Calibrated `MLPClassifier`
   với ràng buộc cứng `FPR <= 4.5%` trên tập Human gốc của `val_ext`.
6. Xuất đầy đủ bộ tạo phẩm v4 + tương thích ngược 100% với `backend/inference.py` hiện tại:
   - `en_hybrid_stacking_v4.joblib` (bundle hoàn chỉnh `version="v4_hybrid"`)
   - `stacking_meta_learner.joblib` (3-feature PLM-only LogisticRegression tương thích ngược)
   - `ensemble_weights.json` (SLSQP weights có sàn đa dạng chống 1 PLM đè 2 PLM còn lại)
   - `en_temperature.json` (nhiệt độ hiệu chuẩn cho 3 PLM)
   - `en_hybrid_stacking_report.json` (báo cáo CV + 100% `english_v2_test.csv` + 100% `toefl_dataset.csv`).
"""

import argparse
from contextlib import nullcontext
import gc
import json
import os
import sys
import time
import warnings
from typing import Any, Dict, List, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

_CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if _CURRENT_DIR not in sys.path:
    sys.path.insert(0, _CURRENT_DIR)

import joblib
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
import torch
from transformers import AutoTokenizer

from dataset import MODEL_CONFIGS
from models import build_model
from train_en_v4 import (
    SEEN_AUG_VALUES,
    apply_temperature,
    assert_no_holdout_leakage,
    compute_binary_metrics,
    compute_ece,
    fit_temperature_from_logits,
)
from zero_shot_features import ZeroShotFeatureExtractor


# ==============================================================================
# 1. ĐỊNH NGHĨA VECTOR ĐẶC TRƯNG HYBRID STACKING (DÙNG CHUNG TRAIN & INFERENCE)
# ==============================================================================

PLM_FEATURE_NAMES: List[str] = [
    "p_bert",
    "p_roberta",
    "p_longformer",
    "z_bert",
    "z_roberta",
    "z_longformer",
    "mean_p",
    "max_p",
    "min_p",
    "std_p",
]

HYBRID_FEATURE_NAMES: List[str] = PLM_FEATURE_NAMES + list(ZeroShotFeatureExtractor.FEATURE_NAMES)

_LOGIT_CLIP = 13.8155  # khớp chính xác với logit(1e-6) và logit(1 - 1e-6)


def _safe_logit(probs: np.ndarray) -> np.ndarray:
    p = np.clip(np.asarray(probs, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    return np.clip(np.log(p / (1.0 - p)), -_LOGIT_CLIP, _LOGIT_CLIP)


def build_en_hybrid_features(
    bert_logits: np.ndarray,
    roberta_logits: np.ndarray,
    longformer_logits: np.ndarray,
    en_temperatures: Dict[str, float],
    zero_shot_feats: np.ndarray,
) -> Tuple[np.ndarray, List[str]]:
    """
    Xây dựng ma trận đặc trưng Hybrid Stacking EN từ raw logits của 3 PLM + Temperature + Zero-Shot/XAI.
    Thứ tự cột cố định khớp `HYBRID_FEATURE_NAMES` (10 đặc trưng PLM + 16 đặc trưng Zero-Shot/XAI = 26 chiều).
    """
    t_b = max(float(en_temperatures.get("bert", 1.0)), 0.1)
    t_r = max(float(en_temperatures.get("roberta", 1.0)), 0.1)
    t_l = max(float(en_temperatures.get("longformer", 1.0)), 0.1)

    z_b = np.clip(np.asarray(bert_logits, dtype=np.float64).reshape(-1) / t_b, -_LOGIT_CLIP, _LOGIT_CLIP)
    z_r = np.clip(np.asarray(roberta_logits, dtype=np.float64).reshape(-1) / t_r, -_LOGIT_CLIP, _LOGIT_CLIP)
    z_l = np.clip(np.asarray(longformer_logits, dtype=np.float64).reshape(-1) / t_l, -_LOGIT_CLIP, _LOGIT_CLIP)

    p_b = 1.0 / (1.0 + np.exp(-z_b))
    p_r = 1.0 / (1.0 + np.exp(-z_r))
    p_l = 1.0 / (1.0 + np.exp(-z_l))

    probs_mat = np.column_stack([p_b, p_r, p_l])
    mean_p = probs_mat.mean(axis=1)
    max_p = probs_mat.max(axis=1)
    min_p = probs_mat.min(axis=1)
    std_p = probs_mat.std(axis=1)

    plm_block = np.column_stack([p_b, p_r, p_l, z_b, z_r, z_l, mean_p, max_p, min_p, std_p])
    zs_arr = np.asarray(zero_shot_feats, dtype=np.float64)
    if zs_arr.ndim == 1:
        zs_arr = zs_arr.reshape(1, -1)

    if plm_block.shape[0] != zs_arr.shape[0]:
        raise ValueError(
            f"Số mẫu PLM ({plm_block.shape[0]}) không khớp Zero-Shot ({zs_arr.shape[0]})."
        )

    X = np.hstack([plm_block, zs_arr])
    X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)
    return X, list(HYBRID_FEATURE_NAMES)


def build_en_hybrid_features_from_probs(
    p_bert: np.ndarray,
    p_roberta: np.ndarray,
    p_longformer: np.ndarray,
    zero_shot_feats: np.ndarray,
) -> Tuple[np.ndarray, List[str]]:
    """
    Hàm tiện ích tương đương dành cho `backend/inference.py` khi đã có xác suất đã hiệu chuẩn Temperature:
    vì `logit(sigmoid(raw_logit / T)) == raw_logit / T`, vector đầu ra trùng khớp 100% với lúc huấn luyện.
    """
    pb = np.clip(np.asarray(p_bert, dtype=np.float64).reshape(-1), 1e-6, 1.0 - 1e-6)
    pr = np.clip(np.asarray(p_roberta, dtype=np.float64).reshape(-1), 1e-6, 1.0 - 1e-6)
    pl = np.clip(np.asarray(p_longformer, dtype=np.float64).reshape(-1), 1e-6, 1.0 - 1e-6)

    zb = _safe_logit(pb)
    zr = _safe_logit(pr)
    zl = _safe_logit(pl)

    probs_mat = np.column_stack([pb, pr, pl])
    plm_block = np.column_stack([
        pb, pr, pl, zb, zr, zl,
        probs_mat.mean(axis=1),
        probs_mat.max(axis=1),
        probs_mat.min(axis=1),
        probs_mat.std(axis=1),
    ])
    zs_arr = np.asarray(zero_shot_feats, dtype=np.float64)
    if zs_arr.ndim == 1:
        zs_arr = zs_arr.reshape(1, -1)

    X = np.hstack([plm_block, zs_arr])
    X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32)
    return X, list(HYBRID_FEATURE_NAMES)


# ==============================================================================
# 2. TRÍCH XUẤT TUẦN TỰ AN TOÀN VRAM (RTX 3050 4 GB SAFE)
# ==============================================================================

def _clear_cuda() -> None:
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        try:
            torch.cuda.ipc_collect()
        except Exception:
            pass


def _resolve_existing_path(path_arg: Optional[str], default_rel: str) -> str:
    cand = path_arg or default_rel
    if os.path.isabs(cand) and os.path.exists(cand):
        return cand
    if os.path.exists(cand):
        return os.path.abspath(cand)
    rel_backend = os.path.join(_CURRENT_DIR, cand)
    if os.path.exists(rel_backend):
        return os.path.abspath(rel_backend)
    return os.path.abspath(cand)


def _load_tokenizer_for_plm(models_dir: str, model_type: str):
    local_tok = os.path.join(models_dir, f"tokenizer_{model_type}")
    hf_name = MODEL_CONFIGS[model_type]["pretrained_name"]
    if os.path.isdir(local_tok):
        try:
            return AutoTokenizer.from_pretrained(local_tok, local_files_only=True)
        except Exception:
            pass
    fallback_tok = os.path.join(_CURRENT_DIR, "output", f"tokenizer_{model_type}")
    if os.path.isdir(fallback_tok):
        try:
            return AutoTokenizer.from_pretrained(fallback_tok, local_files_only=True)
        except Exception:
            pass
    try:
        return AutoTokenizer.from_pretrained(hf_name, local_files_only=True)
    except Exception:
        return AutoTokenizer.from_pretrained(hf_name)


def extract_single_plm_logits(
    model_type: str,
    ckpt_path: str,
    models_dir: str,
    splits_texts: Dict[str, List[str]],
    device: torch.device,
    use_fp16: bool = True,
    batch_size: int = 16,
) -> Dict[str, np.ndarray]:
    """
    Nạp DUY NHẤT 1 PLM -> suy luận toàn bộ splits (`val_ext`, `test`, `toefl`) -> giải phóng sạch GPU VRAM.
    """
    if not os.path.exists(ckpt_path):
        raise FileNotFoundError(f"Không tìm thấy checkpoint {model_type}: {ckpt_path}")

    cfg = MODEL_CONFIGS[model_type]
    max_length = int(cfg["default_max_length"])
    eff_bs = min(batch_size, 4) if (model_type == "longformer" and device.type == "cuda") else batch_size

    print(f"\n[*] Đang nạp {model_type.upper()} từ {ckpt_path} (max_len={max_length}, bs={eff_bs}, fp16={use_fp16})...")
    tokenizer = _load_tokenizer_for_plm(models_dir, model_type)
    model = build_model(model_type, init_pretrained=False)

    try:
        ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=True)
    except Exception:
        ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    state_dict = ckpt["model_state_dict"] if (isinstance(ckpt, dict) and "model_state_dict" in ckpt) else ckpt
    model.load_state_dict(state_dict)
    del ckpt, state_dict

    model.eval()
    if use_fp16 and device.type == "cuda":
        model = model.half()
    model = model.to(device)

    autocast_ctx = (lambda: torch.amp.autocast("cuda", enabled=True)) if (use_fp16 and device.type == "cuda") else nullcontext
    outputs: Dict[str, np.ndarray] = {}

    try:
        for split_name, texts in splits_texts.items():
            n = len(texts)
            if n == 0:
                outputs[split_name] = np.zeros((0,), dtype=np.float64)
                continue

            t0 = time.time()
            order = sorted(range(n), key=lambda idx: len(texts[idx])) if n > eff_bs else None
            ordered = [texts[idx] for idx in order] if order is not None else texts

            logits_chunks: List[np.ndarray] = []
            with torch.inference_mode():
                for start in range(0, n, eff_bs):
                    chunk = ordered[start:start + eff_bs]
                    encoded = tokenizer(
                        chunk,
                        padding=True,
                        truncation=True,
                        max_length=max_length,
                        return_tensors="pt",
                    ).to(device)

                    kwargs: Dict[str, Any] = {
                        "input_ids": encoded["input_ids"],
                        "attention_mask": encoded["attention_mask"],
                    }
                    if cfg["needs_token_type_ids"] and "token_type_ids" in encoded:
                        kwargs["token_type_ids"] = encoded["token_type_ids"]
                    if cfg["needs_global_attention"]:
                        gmask = torch.zeros_like(encoded["input_ids"])
                        gmask[:, 0] = 1
                        kwargs["global_attention_mask"] = gmask

                    with autocast_ctx():
                        logits = model(**kwargs)
                    logits_chunks.append(logits.float().cpu().numpy().reshape(-1))
                    del encoded, kwargs, logits

            arr = np.concatenate(logits_chunks).astype(np.float64)
            if order is not None:
                restored = np.empty_like(arr)
                for pos, orig_idx in enumerate(order):
                    restored[orig_idx] = arr[pos]
                arr = restored

            outputs[split_name] = arr
            print(f"  [v] {model_type.upper():<10} | {split_name:<12}: {n:,} mẫu trong {time.time() - t0:.1f}s")
    finally:
        try:
            model.to("cpu")
        except Exception:
            pass
        del model, tokenizer
        _clear_cuda()
        print(f"  [v] Đã giải phóng hoàn toàn VRAM của {model_type.upper()}.")

    return outputs


def extract_zero_shot_for_splits(
    splits_texts: Dict[str, List[str]],
    device: torch.device,
    use_fp16: bool = True,
    batch_size: int = 8,
    max_length: int = 512,
) -> Dict[str, np.ndarray]:
    """Trích xuất 16 đặc trưng Zero-Shot + XAI bằng `gpt2` FP16 rồi giải phóng sạch VRAM."""
    print(f"\n[*] Đang nạp ZeroShotFeatureExtractor(lang='en', fp16={use_fp16}, bs={batch_size})...")
    outputs: Dict[str, np.ndarray] = {}
    with ZeroShotFeatureExtractor(lang="en", device=device, use_fp16=use_fp16, max_length=max_length) as extractor:
        for split_name, texts in splits_texts.items():
            t0 = time.time()
            feats = extractor.extract_batch(texts, batch_size=batch_size)
            outputs[split_name] = feats
            print(
                f"  [v] ZERO-SHOT  | {split_name:<12}: shape={tuple(feats.shape)} trong {time.time() - t0:.1f}s"
            )
    _clear_cuda()
    print("  [v] Đã giải phóng hoàn toàn VRAM của ZeroShotFeatureExtractor.")
    return outputs


# ==============================================================================
# 3. TỐI ƯU TRỌNG SỐ PLM-ONLY & CHỌN META-LEARNER HYBRID QUA 5-FOLD CV
# ==============================================================================

def fit_plm_only_weights(probs_matrix: np.ndarray, labels: np.ndarray) -> np.ndarray:
    """
    Tìm trọng số Weighted Soft Voting [w_bert, w_roberta, w_longformer] tối ưu Log-Loss
    có sàn đa dạng [0.10, 0.70] để ngăn 1 PLM triệt tiêu hoàn toàn 2 PLM còn lại.
    """
    y = np.asarray(labels, dtype=np.float64)
    P = np.asarray(probs_matrix, dtype=np.float64)

    def _objective(w: np.ndarray) -> float:
        w_norm = w / max(float(np.sum(w)), 1e-8)
        p_blend = np.clip(np.dot(P, w_norm), 1e-7, 1.0 - 1e-7)
        return float(-np.mean(y * np.log(p_blend) + (1.0 - y) * np.log(1.0 - p_blend)))

    init_w = np.array([1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0])
    res = minimize(
        _objective,
        init_w,
        bounds=[(0.10, 0.70), (0.10, 0.70), (0.10, 0.70)],
        method="SLSQP",
        constraints={"type": "eq", "fun": lambda w: float(np.sum(w) - 1.0)},
    )
    best_w = np.asarray(res.x, dtype=np.float64)
    best_w = np.clip(best_w, 0.0, 1.0)
    return best_w / max(float(np.sum(best_w)), 1e-8)


def tune_threshold_with_fpr_constraint(
    probs: np.ndarray,
    labels: np.ndarray,
    seen_mask: np.ndarray,
    cf_mask: np.ndarray,
    max_fpr: float = 0.045,
) -> Dict[str, Any]:
    """
    Tìm ngưỡng tối ưu trên OOF probabilities thỏa mãn ràng buộc cứng:
      `FPR <= max_fpr` (mặc định 4.5%) trên các mẫu Human gốc của tập Validation.
    Đồng thời tối đa hóa điểm cân bằng giữa Seen F1 và Counterfactual Balanced Accuracy / Recall.
    """
    y = np.asarray(labels, dtype=int)
    p = np.asarray(probs, dtype=np.float64)

    seen_human_mask = seen_mask & (y == 0)
    if not np.any(seen_human_mask):
        seen_human_mask = y == 0

    has_cf = bool(np.any(cf_mask) and np.any(seen_mask))
    cf_ai_mask = cf_mask & (y == 1)

    best_entry: Optional[Dict[str, Any]] = None
    thresholds = np.linspace(0.15, 0.85, 141)

    for th in thresholds:
        seen_human_fpr = float(np.mean(p[seen_human_mask] >= th)) if np.any(seen_human_mask) else 0.0
        if seen_human_fpr > max_fpr:
            continue

        overall = compute_binary_metrics(y, p, threshold=float(th))
        if has_cf:
            seen_m = compute_binary_metrics(y[seen_mask], p[seen_mask], threshold=float(th))
            cf_m = compute_binary_metrics(y[cf_mask], p[cf_mask], threshold=float(th))
            cf_rec = float(np.mean(p[cf_ai_mask] >= th)) if np.any(cf_ai_mask) else cf_m["recall"]
            cf_bal_acc = 0.5 * (1.0 - seen_human_fpr) + 0.5 * cf_rec
            if np.any(cf_mask & (y == 0)):
                obj = 0.45 * seen_m["f1"] + 0.25 * cf_m["f1"] + 0.30 * cf_bal_acc
            else:
                obj = 0.45 * seen_m["f1"] + 0.55 * cf_bal_acc
        else:
            seen_m = overall
            cf_m = None
            cf_rec = overall["recall"]
            cf_bal_acc = 0.5 * (1.0 - seen_human_fpr) + 0.5 * overall["recall"]
            obj = overall["f1"]

        cand = {
            "threshold": round(float(th), 4),
            "objective": float(obj),
            "seen_human_fpr": float(seen_human_fpr),
            "overall_f1": float(overall["f1"]),
            "overall_accuracy": float(overall["accuracy"]),
            "overall_auc": float(overall["auc"]),
            "seen_f1": float(seen_m["f1"]),
            "seen_accuracy": float(seen_m["accuracy"]),
            "cf_recall": float(cf_rec),
            "cf_balanced_accuracy": float(cf_bal_acc),
            "cf_f1": float(cf_m["f1"]) if cf_m is not None else float(overall["f1"]),
            "constraint_satisfied": True,
        }
        if best_entry is None or (cand["objective"], -abs(cand["threshold"] - 0.5)) > (
            best_entry["objective"],
            -abs(best_entry["threshold"] - 0.5),
        ):
            best_entry = cand

    # Fallback nếu không có ngưỡng nào trong [0.15, 0.85] đạt FPR <= max_fpr
    if best_entry is None:
        if np.any(seen_human_mask):
            q_th = float(np.quantile(p[seen_human_mask], max(0.5, 1.0 - max_fpr))) + 1e-4
        else:
            q_th = 0.5
        q_th = float(np.clip(q_th, 0.05, 0.95))
        overall = compute_binary_metrics(y, p, threshold=q_th)
        seen_human_fpr = float(np.mean(p[seen_human_mask] >= q_th)) if np.any(seen_human_mask) else 0.0
        seen_m = compute_binary_metrics(y[seen_mask], p[seen_mask], threshold=q_th) if has_cf else overall
        cf_m = compute_binary_metrics(y[cf_mask], p[cf_mask], threshold=q_th) if has_cf else overall
        cf_rec = float(np.mean(p[cf_ai_mask] >= q_th)) if np.any(cf_ai_mask) else cf_m["recall"]
        cf_bal_acc = 0.5 * (1.0 - seen_human_fpr) + 0.5 * cf_rec
        obj = (0.45 * seen_m["f1"] + 0.55 * cf_bal_acc) if has_cf else overall["f1"]
        best_entry = {
            "threshold": round(q_th, 4),
            "objective": float(obj),
            "seen_human_fpr": float(seen_human_fpr),
            "overall_f1": float(overall["f1"]),
            "overall_accuracy": float(overall["accuracy"]),
            "overall_auc": float(overall["auc"]),
            "seen_f1": float(seen_m["f1"]),
            "seen_accuracy": float(seen_m["accuracy"]),
            "cf_recall": float(cf_rec),
            "cf_balanced_accuracy": float(cf_bal_acc),
            "cf_f1": float(cf_m["f1"]),
            "constraint_satisfied": bool(seen_human_fpr <= max_fpr),
        }

    return best_entry


def build_candidate_pipelines(seed: int = 42) -> List[Tuple[str, Pipeline]]:
    """Danh sách ứng viên Meta-Learner được chuẩn hóa đặc trưng qua `StandardScaler`."""
    candidates: List[Tuple[str, Pipeline]] = []

    # 1. Logistic Regression với lưới regularization C in [0.05..2.0]
    for c_val in (0.05, 0.1, 0.25, 0.5, 1.0, 2.0):
        candidates.append((
            f"logreg_C{c_val:g}",
            Pipeline([
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=c_val, max_iter=2000, solver="lbfgs", random_state=seed)),
            ]),
        ))

    # 2. Calibrated HistGradientBoosting (học tương tác phi tuyến giữa PLM & Zero-Shot Curvature)
    candidates.append((
        "hgb_calibrated_d3",
        Pipeline([
            ("scaler", StandardScaler()),
            ("clf", CalibratedClassifierCV(
                estimator=HistGradientBoostingClassifier(
                    max_iter=150,
                    max_depth=3,
                    learning_rate=0.05,
                    min_samples_leaf=30,
                    l2_regularization=2.0,
                    random_state=seed,
                ),
                method="sigmoid",
                cv=3,
            )),
        ]),
    ))
    candidates.append((
        "hgb_calibrated_d4",
        Pipeline([
            ("scaler", StandardScaler()),
            ("clf", CalibratedClassifierCV(
                estimator=HistGradientBoostingClassifier(
                    max_iter=180,
                    max_depth=4,
                    learning_rate=0.05,
                    min_samples_leaf=40,
                    l2_regularization=5.0,
                    random_state=seed,
                ),
                method="sigmoid",
                cv=3,
            )),
        ]),
    ))

    # 3. Calibrated MLP (regularization mạnh chống overfit tập Val)
    candidates.append((
        "mlp_calibrated_24",
        Pipeline([
            ("scaler", StandardScaler()),
            ("clf", CalibratedClassifierCV(
                estimator=MLPClassifier(
                    hidden_layer_sizes=(24,),
                    alpha=1.0,
                    max_iter=400,
                    early_stopping=True,
                    random_state=seed,
                ),
                method="sigmoid",
                cv=3,
            )),
        ]),
    ))
    candidates.append((
        "mlp_calibrated_32_16",
        Pipeline([
            ("scaler", StandardScaler()),
            ("clf", CalibratedClassifierCV(
                estimator=MLPClassifier(
                    hidden_layer_sizes=(32, 16),
                    alpha=0.5,
                    max_iter=400,
                    early_stopping=True,
                    random_state=seed,
                ),
                method="sigmoid",
                cv=3,
            )),
        ]),
    ))

    return candidates


def select_best_hybrid_meta_learner(
    X_val: np.ndarray,
    y_val: np.ndarray,
    seen_mask: np.ndarray,
    cf_mask: np.ndarray,
    max_fpr: float = 0.045,
    n_splits: int = 5,
    seed: int = 42,
) -> Tuple[str, Pipeline, Dict[str, Any], List[Dict[str, Any]]]:
    """
    Đánh giá toàn bộ ứng viên bằng Stratified 5-Fold Cross-Validation trên `val_ext`,
    tối ưu ngưỡng theo ràng buộc `FPR <= max_fpr` trên Human gốc và chọn mô hình tốt nhất.
    """
    from sklearn.base import clone

    y_int = np.asarray(y_val, dtype=int)
    # Phân tầng theo tổ hợp (label, is_cf) nếu đủ số mẫu mỗi nhóm >= n_splits
    strat_key = y_int * 2 + cf_mask.astype(int)
    _, counts = np.unique(strat_key, return_counts=True)
    if len(counts) < 2 or int(counts.min()) < n_splits:
        strat_key = y_int
        _, counts_y = np.unique(strat_key, return_counts=True)
        n_splits = max(2, min(n_splits, int(counts_y.min())))

    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    folds = list(skf.split(X_val, strat_key))

    candidates = build_candidate_pipelines(seed=seed)
    cv_summary: List[Dict[str, Any]] = []
    best_name = ""
    best_pipeline_template: Optional[Pipeline] = None
    best_metrics: Optional[Dict[str, Any]] = None

    print(f"\n[*] Chạy Stratified {n_splits}-Fold CV cho {len(candidates)} ứng viên Hybrid Stacking (ràng buộc Human FPR <= {max_fpr*100:.2f}%)...")
    print("=" * 108)
    print(f"{'ỨNG VIÊN':<24} | {'OBJ':>7} | {'SEEN F1':>8} | {'CF REC':>8} | {'CF BAL':>8} | {'HUM FPR':>8} | {'AUC':>7} | {'TH*':>6}")
    print("=" * 108)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for cand_name, pipe_template in candidates:
            oof_probs = np.zeros(len(y_int), dtype=np.float64)
            try:
                for tr_idx, va_idx in folds:
                    fold_model = clone(pipe_template)
                    fold_model.fit(X_val[tr_idx], y_int[tr_idx])
                    oof_probs[va_idx] = fold_model.predict_proba(X_val[va_idx])[:, 1]
            except Exception as exc:
                print(f"  [!] Bỏ qua ứng viên {cand_name} do lỗi CV: {exc}")
                continue

            tuned = tune_threshold_with_fpr_constraint(
                probs=oof_probs,
                labels=y_int,
                seen_mask=seen_mask,
                cf_mask=cf_mask,
                max_fpr=max_fpr,
            )
            tuned["candidate_name"] = cand_name
            tuned["oof_ece"] = compute_ece(oof_probs, y_int.astype(np.float64))
            cv_summary.append(tuned)

            print(
                f"{cand_name:<24} | {tuned['objective']*100:>6.2f}% | {tuned['seen_f1']*100:>7.2f}% | "
                f"{tuned['cf_recall']*100:>7.2f}% | {tuned['cf_balanced_accuracy']*100:>7.2f}% | "
                f"{tuned['seen_human_fpr']*100:>7.2f}% | {tuned['overall_auc']*100:>6.2f}% | {tuned['threshold']:>6.3f}"
            )

            rank_key = (
                1 if tuned["constraint_satisfied"] else 0,
                round(tuned["objective"], 6),
                round(tuned["overall_auc"], 6),
                -round(tuned["seen_human_fpr"], 6),
            )
            if best_metrics is None:
                best_rank = rank_key
                best_name = cand_name
                best_pipeline_template = pipe_template
                best_metrics = tuned
            elif rank_key > best_rank:
                best_rank = rank_key
                best_name = cand_name
                best_pipeline_template = pipe_template
                best_metrics = tuned

    print("=" * 108)
    if best_pipeline_template is None or best_metrics is None:
        raise RuntimeError("Không có ứng viên Hybrid Stacking nào huấn luyện thành công trong CV!")

    print(
        f"[*] Ứng viên chiến thắng: {best_name} | Obj={best_metrics['objective']*100:.2f}% | "
        f"Seen F1={best_metrics['seen_f1']*100:.2f}% | CF Rec={best_metrics['cf_recall']*100:.2f}% | "
        f"Human FPR={best_metrics['seen_human_fpr']*100:.2f}% | Optimal TH*={best_metrics['threshold']:.4f}"
    )

    # Huấn luyện lại ứng viên tốt nhất trên 100% tập val_ext
    final_pipeline = clone(best_pipeline_template)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        final_pipeline.fit(X_val, y_int)

    return best_name, final_pipeline, best_metrics, cv_summary


def evaluate_all_methods_on_split(
    split_title: str,
    y_true: np.ndarray,
    bert_logits: np.ndarray,
    roberta_logits: np.ndarray,
    longformer_logits: np.ndarray,
    temps: Dict[str, float],
    plm_weights: np.ndarray,
    plm_meta_clf: LogisticRegression,
    hybrid_pipeline: Pipeline,
    X_hybrid: np.ndarray,
    optimal_threshold: float,
    domains: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Đánh giá đầy đủ từng PLM, Weighted Voting, 3-PLM Stacking và Hybrid Stacking trên 1 split."""
    pb = apply_temperature(bert_logits, temps["bert"])
    pr = apply_temperature(roberta_logits, temps["roberta"])
    pl = apply_temperature(longformer_logits, temps["longformer"])
    p_mat = np.column_stack([pb, pr, pl])

    p_simple = p_mat.mean(axis=1)
    p_weighted = np.dot(p_mat, plm_weights)
    p_plm_stack = plm_meta_clf.predict_proba(p_mat)[:, 1]
    p_hybrid = hybrid_pipeline.predict_proba(X_hybrid)[:, 1]

    rows = [
        ("BERT (v4 calibrated)", pb, 0.50),
        ("RoBERTa (v4 calibrated)", pr, 0.50),
        ("Longformer (v4 calibrated)", pl, 0.50),
        ("PLM Simple Soft Voting", p_simple, 0.50),
        ("PLM Weighted Soft Voting", p_weighted, 0.50),
        ("PLM-Only 3-Feature Stacking", p_plm_stack, 0.50),
        ("EN Hybrid Stacking v4 (th=0.50)", p_hybrid, 0.50),
        (f"EN Hybrid Stacking v4 (th={optimal_threshold:.3f})", p_hybrid, optimal_threshold),
    ]

    print("\n" + "=" * 102)
    print(f"  ĐÁNH GIÁ TRÊN {split_title} ({len(y_true):,} mẫu)")
    print("=" * 102)
    print(f"{'MÔ HÌNH / PHƯƠNG PHÁP':<40} | {'ACC':>7} | {'PREC':>7} | {'REC':>7} | {'F1':>7} | {'AUC':>7} | {'FPR':>7}")
    print("=" * 102)

    metrics_out: Dict[str, Any] = {}
    for name, probs, th in rows:
        m = compute_binary_metrics(y_true, probs, threshold=th)
        m["ece"] = compute_ece(probs, y_true.astype(np.float64))
        metrics_out[name] = m
        print(
            f"{name:<40} | {m['accuracy']*100:>6.2f}% | {m['precision']*100:>6.2f}% | "
            f"{m['recall']*100:>6.2f}% | {m['f1']*100:>6.2f}% | {m['auc']*100:>6.2f}% | {m['fpr']*100:>6.2f}%"
        )
    print("=" * 102)

    per_domain: Dict[str, Dict[str, float]] = {}
    if domains and len(domains) == len(y_true):
        dom_arr = np.array(domains)
        uniq = sorted(set(domains))
        if len(uniq) > 1 or (len(uniq) == 1 and uniq[0] != "unknown"):
            for d in uniq:
                mask = dom_arr == d
                if np.any(mask):
                    per_domain[d] = compute_binary_metrics(y_true[mask], p_hybrid[mask], threshold=optimal_threshold)

    return {
        "n_samples": int(len(y_true)),
        "methods": metrics_out,
        "hybrid_per_domain_at_opt_th": per_domain,
    }


# ==============================================================================
# 4. QUY TRÌNH CHÍNH
# ==============================================================================

def run_en_hybrid_stacking(args: argparse.Namespace) -> None:
    models_dir = _resolve_existing_path(args.models_dir, "output/v4_candidate")
    output_dir = _resolve_existing_path(args.output_dir, models_dir) if args.output_dir else models_dir
    os.makedirs(output_dir, exist_ok=True)

    val_ext_csv = _resolve_existing_path(args.val_ext_csv, "data/english_v3_val_ext.csv")
    test_csv = _resolve_existing_path(args.test_csv, "data/english_v2_test.csv")
    toefl_csv = _resolve_existing_path(args.toefl_csv, "data/toefl_dataset.csv")

    for p, label in [(val_ext_csv, "Val Ext"), (test_csv, "Test")]:
        if not os.path.exists(p):
            raise FileNotFoundError(f"Không tìm thấy tập {label}: {p}")

    print("=" * 85)
    print("  VERITEXT AI v4 — HUẤN LUYỆN EN HYBRID STACKING META-LEARNER (3-PLM + ZERO-SHOT)")
    print("=" * 85)
    print(f"[*] Models Dir  : {models_dir}")
    print(f"[*] Output Dir  : {output_dir}")
    print(f"[*] Val Ext CSV : {val_ext_csv}")
    print(f"[*] Test CSV    : {test_csv}")
    print(f"[*] TOEFL CSV   : {toefl_csv} ({'sẵn sàng' if os.path.exists(toefl_csv) else 'không tìm thấy'})")

    # 1. Nạp CSV & Kiểm định Zero-Leakage nghiêm ngặt trên Val Ext
    df_val = pd.read_csv(val_ext_csv)
    assert_no_holdout_leakage(df_val, "Val Ext (Hybrid Stacking)")
    print("  [v] Kiểm định Zero-Leakage trên Val Ext: PASS 100% (0 mẫu Qwen/Phi).")

    df_test = pd.read_csv(test_csv)
    has_toefl = os.path.exists(toefl_csv)
    df_toefl = pd.read_csv(toefl_csv) if has_toefl else None

    val_texts = df_val["text"].fillna("").astype(str).tolist()
    val_labels = df_val["label"].to_numpy(dtype=int)
    if "aug_type" in df_val.columns:
        val_augs = [str(a).strip().lower() if pd.notna(a) else "original" for a in df_val["aug_type"].tolist()]
        seen_mask = np.array([a in SEEN_AUG_VALUES for a in val_augs], dtype=bool)
        cf_mask = ~seen_mask
    else:
        seen_mask = np.ones(len(val_labels), dtype=bool)
        cf_mask = np.zeros(len(val_labels), dtype=bool)

    test_texts = df_test["text"].fillna("").astype(str).tolist()
    test_labels = df_test["label"].to_numpy(dtype=int)
    test_domains = (
        [str(d).strip() if pd.notna(d) else "unknown" for d in df_test["domain"].tolist()]
        if "domain" in df_test.columns
        else ["unknown"] * len(test_labels)
    )

    splits_texts: Dict[str, List[str]] = {"val_ext": val_texts, "test": test_texts}
    if has_toefl and df_toefl is not None:
        toefl_texts = df_toefl["text"].fillna("").astype(str).tolist()
        toefl_labels = df_toefl["label"].to_numpy(dtype=int)
        splits_texts["toefl"] = toefl_texts
    else:
        toefl_labels = None

    print(
        f"[*] Kích thước dữ liệu: Val Ext={len(val_labels):,} "
        f"(Seen={int(seen_mask.sum()):,}, Counterfactual={int(cf_mask.sum()):,}) | "
        f"Test={len(test_labels):,}"
        + (f" | TOEFL={len(toefl_labels):,}" if toefl_labels is not None else "")
    )

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_fp16 = bool(args.fp16 and not args.no_fp16 and device.type == "cuda")
    print(f"[*] Thiết bị thực thi: {device} (FP16={use_fp16})")

    # 2. Trích xuất tuần tự (hoặc nạp từ cache nếu --use_cache hợp lệ)
    cache_path = os.path.join(output_dir, "en_hybrid_extracted_cache.npz")
    loaded_from_cache = False
    if args.use_cache and os.path.exists(cache_path):
        try:
            npz = np.load(cache_path)
            if (
                len(npz["val_ext_bert"]) == len(val_labels)
                and len(npz["test_bert"]) == len(test_labels)
                and npz["val_ext_zs"].shape[1] == ZeroShotFeatureExtractor.NUM_FEATURES
            ):
                bert_logits = {"val_ext": npz["val_ext_bert"], "test": npz["test_bert"]}
                roberta_logits = {"val_ext": npz["val_ext_roberta"], "test": npz["test_roberta"]}
                longformer_logits = {"val_ext": npz["val_ext_longformer"], "test": npz["test_longformer"]}
                zs_feats = {"val_ext": npz["val_ext_zs"], "test": npz["test_zs"]}
                if has_toefl and "toefl_bert" in npz and len(npz["toefl_bert"]) == len(toefl_labels):
                    bert_logits["toefl"] = npz["toefl_bert"]
                    roberta_logits["toefl"] = npz["toefl_roberta"]
                    longformer_logits["toefl"] = npz["toefl_longformer"]
                    zs_feats["toefl"] = npz["toefl_zs"]
                    loaded_from_cache = True
                elif not has_toefl:
                    loaded_from_cache = True
            if loaded_from_cache:
                print(f"[*] Đã nạp cache đặc trưng hợp lệ từ {cache_path} (bỏ qua bước chạy GPU).")
        except Exception as exc:
            print(f"[!] Không thể đọc cache {cache_path} ({exc}), tiến hành trích xuất lại...")

    if not loaded_from_cache:
        bert_ckpt = os.path.join(models_dir, "bert_best.pt")
        roberta_ckpt = os.path.join(models_dir, "roberta_best.pt")
        longformer_ckpt = os.path.join(models_dir, "longformer_best.pt")

        bert_logits = extract_single_plm_logits(
            "bert", bert_ckpt, models_dir, splits_texts, device=device, use_fp16=use_fp16, batch_size=args.batch_size
        )
        roberta_logits = extract_single_plm_logits(
            "roberta", roberta_ckpt, models_dir, splits_texts, device=device, use_fp16=use_fp16, batch_size=args.batch_size
        )
        longformer_logits = extract_single_plm_logits(
            "longformer", longformer_ckpt, models_dir, splits_texts, device=device, use_fp16=use_fp16, batch_size=min(args.batch_size, 4)
        )
        zs_feats = extract_zero_shot_for_splits(
            splits_texts, device=device, use_fp16=use_fp16, batch_size=args.zero_shot_batch_size, max_length=512
        )

        if args.save_cache:
            save_dict = {
                "val_ext_bert": bert_logits["val_ext"],
                "val_ext_roberta": roberta_logits["val_ext"],
                "val_ext_longformer": longformer_logits["val_ext"],
                "val_ext_zs": zs_feats["val_ext"],
                "test_bert": bert_logits["test"],
                "test_roberta": roberta_logits["test"],
                "test_longformer": longformer_logits["test"],
                "test_zs": zs_feats["test"],
            }
            if has_toefl:
                save_dict["toefl_bert"] = bert_logits["toefl"]
                save_dict["toefl_roberta"] = roberta_logits["toefl"]
                save_dict["toefl_longformer"] = longformer_logits["toefl"]
                save_dict["toefl_zs"] = zs_feats["toefl"]
            np.savez_compressed(cache_path, **save_dict)
            print(f"[*] Đã lưu cache đặc trưng: {cache_path}")

    # 3. Fit Temperature Scaling chuẩn cho 3 PLM trên val_ext & xuất `en_temperature.json`
    print("\n[*] Đang hiệu chuẩn Temperature Scaling cho 3 PLM trên Val Ext...")
    calib_metrics = {
        "bert": fit_temperature_from_logits(bert_logits["val_ext"], val_labels),
        "roberta": fit_temperature_from_logits(roberta_logits["val_ext"], val_labels),
        "longformer": fit_temperature_from_logits(longformer_logits["val_ext"], val_labels),
    }
    en_temps = {k: float(calib_metrics[k]["temperature"]) for k in ("bert", "roberta", "longformer")}
    for k in ("bert", "roberta", "longformer"):
        c = calib_metrics[k]
        print(
            f"    - {k:<10}: T*={c['temperature']:.4f} | "
            f"NLL {c['val_nll_before']:.4f} -> {c['val_nll_after']:.4f} | "
            f"ECE {c['val_ece_before']:.4f} -> {c['val_ece_after']:.4f}"
        )

    en_temp_path = os.path.join(output_dir, "en_temperature.json")
    with open(en_temp_path, "w", encoding="utf-8") as f:
        json.dump({"temperatures": en_temps, "calibration_metrics": calib_metrics}, f, indent=2, ensure_ascii=False)
    print(f"  [v] Đã lưu: {en_temp_path}")

    # 4. Xây dựng ma trận đặc trưng 26 chiều (10 PLM + 16 Zero-Shot/XAI)
    X_val, feature_names = build_en_hybrid_features(
        bert_logits["val_ext"], roberta_logits["val_ext"], longformer_logits["val_ext"], en_temps, zs_feats["val_ext"]
    )
    X_test, _ = build_en_hybrid_features(
        bert_logits["test"], roberta_logits["test"], longformer_logits["test"], en_temps, zs_feats["test"]
    )
    X_toefl = None
    if has_toefl and toefl_labels is not None:
        X_toefl, _ = build_en_hybrid_features(
            bert_logits["toefl"], roberta_logits["toefl"], longformer_logits["toefl"], en_temps, zs_feats["toefl"]
        )
    print(f"\n[*] Ma trận đặc trưng Hybrid Stacking: X_val={tuple(X_val.shape)}, X_test={tuple(X_test.shape)} ({len(feature_names)} features)")

    # 5. Huấn luyện PLM-only Weighted Voting & 3-Feature Stacking (tương thích ngược inference.py)
    val_plm_probs = np.column_stack([
        apply_temperature(bert_logits["val_ext"], en_temps["bert"]),
        apply_temperature(roberta_logits["val_ext"], en_temps["roberta"]),
        apply_temperature(longformer_logits["val_ext"], en_temps["longformer"]),
    ])
    plm_weights = fit_plm_only_weights(val_plm_probs, val_labels)
    plm_weights_dict = {
        "bert": float(plm_weights[0]),
        "roberta": float(plm_weights[1]),
        "longformer": float(plm_weights[2]),
    }
    print(
        f"[*] Trọng số PLM-Only SLSQP: BERT={plm_weights[0]:.4f}, "
        f"RoBERTa={plm_weights[1]:.4f}, Longformer={plm_weights[2]:.4f}"
    )

    plm_only_stacker = LogisticRegression(C=0.5, max_iter=1000, solver="lbfgs", random_state=args.seed)
    plm_only_stacker.fit(val_plm_probs, val_labels)

    # 6. Stratified 5-Fold CV chọn Hybrid Meta-Learner tối ưu với ràng buộc Human FPR <= max_fpr
    best_name, best_pipeline, best_oof, cv_table = select_best_hybrid_meta_learner(
        X_val=X_val,
        y_val=val_labels,
        seen_mask=seen_mask,
        cf_mask=cf_mask,
        max_fpr=args.max_fpr,
        n_splits=5,
        seed=args.seed,
    )
    optimal_threshold = float(best_oof["threshold"])

    # Trích xuất hệ số đặc trưng nếu mô hình chiến thắng là LogisticRegression
    feature_weights: Optional[Dict[str, float]] = None
    clf_step = best_pipeline.named_steps.get("clf")
    if hasattr(clf_step, "coef_"):
        coefs = np.asarray(clf_step.coef_).reshape(-1)
        if len(coefs) == len(feature_names):
            feature_weights = {
                fn: round(float(val), 6)
                for fn, val in sorted(zip(feature_names, coefs), key=lambda kv: abs(kv[1]), reverse=True)
            }

    # 7. Lưu đầy đủ tạo phẩm v4 + tương thích ngược
    bundle = {
        "version": "v4_hybrid",
        "candidate_name": best_name,
        "pipeline": best_pipeline,
        "scaler": best_pipeline.named_steps["scaler"],
        "meta_clf": best_pipeline.named_steps["clf"],
        "feature_names": feature_names,
        "plm_feature_names": list(PLM_FEATURE_NAMES),
        "zero_shot_feature_names": list(ZeroShotFeatureExtractor.FEATURE_NAMES),
        "en_temperatures": en_temps,
        "optimal_threshold": optimal_threshold,
        "max_fpr_constraint": float(args.max_fpr),
        "plm_only_weights": plm_weights_dict,
        "oof_metrics": best_oof,
    }

    hybrid_bundle_path = os.path.join(output_dir, "en_hybrid_stacking_v4.joblib")
    joblib.dump(bundle, hybrid_bundle_path)
    print(f"\n[*] Đã lưu EN Hybrid Stacking v4 bundle : {hybrid_bundle_path}")

    compat_stack_path = os.path.join(output_dir, "stacking_meta_learner.joblib")
    joblib.dump(plm_only_stacker, compat_stack_path)
    print(f"[*] Đã lưu 3-PLM Stacking tương thích   : {compat_stack_path}")

    weights_json_path = os.path.join(output_dir, "ensemble_weights.json")
    with open(weights_json_path, "w", encoding="utf-8") as f:
        json.dump({"weights": plm_weights_dict}, f, indent=2)
    print(f"[*] Đã lưu Ensemble Weights JSON        : {weights_json_path}")

    # 8. Đánh giá 100% trên english_v2_test.csv (1.200 mẫu) & toefl_dataset.csv (252 mẫu)
    test_eval = evaluate_all_methods_on_split(
        split_title=f"FULL TEST ĐA MIỀN ({os.path.basename(test_csv)})",
        y_true=test_labels,
        bert_logits=bert_logits["test"],
        roberta_logits=roberta_logits["test"],
        longformer_logits=longformer_logits["test"],
        temps=en_temps,
        plm_weights=plm_weights,
        plm_meta_clf=plm_only_stacker,
        hybrid_pipeline=best_pipeline,
        X_hybrid=X_test,
        optimal_threshold=optimal_threshold,
        domains=test_domains,
    )

    toefl_eval = None
    if has_toefl and toefl_labels is not None and X_toefl is not None:
        toefl_eval = evaluate_all_methods_on_split(
            split_title=f"FULL TOEFL ZERO-SHOT ({os.path.basename(toefl_csv)})",
            y_true=toefl_labels,
            bert_logits=bert_logits["toefl"],
            roberta_logits=roberta_logits["toefl"],
            longformer_logits=longformer_logits["toefl"],
            temps=en_temps,
            plm_weights=plm_weights,
            plm_meta_clf=plm_only_stacker,
            hybrid_pipeline=best_pipeline,
            X_hybrid=X_toefl,
            optimal_threshold=optimal_threshold,
            domains=None,
        )

    report = {
        "version": "v4_hybrid",
        "models_dir": models_dir,
        "output_dir": output_dir,
        "val_ext_csv": val_ext_csv,
        "test_csv": test_csv,
        "toefl_csv": toefl_csv if has_toefl else None,
        "zero_leakage_verified": True,
        "n_features": len(feature_names),
        "feature_names": feature_names,
        "en_temperatures": en_temps,
        "temperature_calibration": calib_metrics,
        "plm_only_weights": plm_weights_dict,
        "winning_candidate": best_name,
        "optimal_threshold": optimal_threshold,
        "max_fpr_constraint": float(args.max_fpr),
        "winning_oof_metrics": best_oof,
        "cv_candidates_comparison": cv_table,
        "feature_weights": feature_weights,
        "english_v2_test": test_eval,
        "toefl_test": toefl_eval,
    }
    report_path = os.path.join(output_dir, "en_hybrid_stacking_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"\n[*] Đã lưu báo cáo tổng hợp Hybrid Stacking: {report_path}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Huấn luyện EN Hybrid Stacking Meta-Learner (VeriText AI v4)")
    parser.add_argument("--models_dir", type=str, default="output/v4_candidate", help="Thư mục chứa bert_best.pt, roberta_best.pt, longformer_best.pt")
    parser.add_argument("--output_dir", type=str, default=None, help="Thư mục xuất bundle & báo cáo (mặc định trùng --models_dir)")
    parser.add_argument("--val_ext_csv", type=str, default="data/english_v3_val_ext.csv", help="Tập Val mở rộng (Seen + Counterfactual, cấm Qwen/Phi)")
    parser.add_argument("--test_csv", type=str, default="data/english_v2_test.csv", help="Tập Test EN chuẩn (1.200 mẫu)")
    parser.add_argument("--toefl_csv", type=str, default="data/toefl_dataset.csv", help="Tập TOEFL Zero-Shot (252 mẫu)")
    parser.add_argument("--batch_size", type=int, default=16, help="Batch size cho BERT/RoBERTa (Longformer tự giới hạn <= 4 trên CUDA)")
    parser.add_argument("--zero_shot_batch_size", type=int, default=8, help="Batch size cho ZeroShotFeatureExtractor (gpt2 FP16)")
    parser.add_argument("--max_fpr", type=float, default=0.045, help="Ngưỡng FPR tối đa cho phép trên Human gốc tập Val (mặc định 0.045 = 4.5%)")
    parser.add_argument("--seed", type=int, default=42, help="Seed cố định")
    parser.add_argument("--fp16", action="store_true", default=True, help="Bật FP16 trên CUDA")
    parser.add_argument("--no_fp16", action="store_true", default=False, help="Tắt FP16")
    parser.add_argument("--save_cache", action="store_true", default=False, help="Lưu cache logits & zero-shot features (.npz) để thử nghiệm nhanh")
    parser.add_argument("--use_cache", action="store_true", default=False, help="Tái sử dụng cache (.npz) nếu khớp kích thước tập dữ liệu")
    return parser.parse_args()


if __name__ == "__main__":
    run_en_hybrid_stacking(parse_args())
