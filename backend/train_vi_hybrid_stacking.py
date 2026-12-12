"""
Huấn Luyện VI Hybrid Stacking Meta-Learner Thế Hệ v4 (VeriText AI v4 — Tiếng Việt)
Kết hợp:
  - Dual-PLM Ensemble: PhoBERT base v2 (PyVi, 256 tokens) + XLM-RoBERTa base (SentencePiece, 512 tokens)
  - 15 đặc trưng thống kê Zero-Shot (`NlpHUST/gpt2-vietnamese`) + XAI (`text_forensics.py`)
    từ `zero_shot_features.ZeroShotFeatureExtractor(lang="vi")`.

Đặc điểm kỹ thuật cốt lõi:
1. An toàn VRAM tuyệt đối trên RTX 3050 4GB:
   - Nạp tuần tự từng mô hình (PhoBERT -> unload -> XLM-R -> unload -> ZeroShot GPT-2 VI -> unload),
     luôn giải phóng VRAM bằng `del ...; gc.collect(); torch.cuda.empty_cache()`.
2. Vector đặc trưng 22 chiều:
   - 7 đặc trưng Dual-PLM: `[p_phobert, p_xlmr, logit_phobert, logit_xlmr, mean_p, max_p, abs_diff]`
   - 15 đặc trưng Zero-Shot / XAI từ `ZeroShotFeatureExtractor(lang="vi")`.
3. Chống rò rỉ dữ liệu nghiêm ngặt (ml-unseen-gate.md):
   - Cấm tuyệt đối Qwen/* hoặc Phi-* trong `vietnamese_v4_val_ext.csv`.
4. Stratified 5-Fold Cross-Validation trên `vietnamese_v4_val_ext.csv` (Seen Val + Cross-Family Counterfactual Val):
   - So sánh `LogisticRegression` (nhiều mức C / balanced) vs `Calibrated MLP` vs `Calibrated HGB`.
   - Tối ưu Recall Counterfactual dưới ràng buộc cứng `FPR <= 4.0%` trên Human gốc Val.
5. Xuất artifacts chuẩn hóa vào `--output_dir` (mặc định `output/v4_candidate`):
   - `vi_hybrid_stacking_v4.joblib`
   - `vi_ensemble_weights.json`
   - `vi_hybrid_stacking_report.json`
"""

import os
import re
import gc
import sys
import json
import time
import argparse
from contextlib import nullcontext
from typing import Any, Dict, List, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import joblib
import numpy as np
import pandas as pd
import torch
from scipy.optimize import minimize, minimize_scalar
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from transformers import AutoTokenizer

from models import build_model


PLM_FEATURE_NAMES: List[str] = [
    "p_phobert",
    "p_xlmr",
    "logit_phobert",
    "logit_xlmr",
    "mean_p",
    "max_p",
    "abs_diff",
]

SEEN_AUG_VALUES = {
    "",
    "none",
    "nan",
    "null",
    "original",
    "orig",
    "seen",
    "base",
    "clean",
    "raw",
    "0",
    "false",
}

FORBIDDEN_HOLDOUT_PATTERN = re.compile(
    r"(?:\bqwen\b|qwen2|microsoft/phi|\bphi-?3(?:\.5)?\b|\bphi-?2\b|\bphi-?4\b|\bphi_3\b)",
    re.IGNORECASE,
)


def sigmoid_np(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(np.asarray(x, dtype=np.float64), -30.0, 30.0)))


def release_gpu_memory() -> None:
    """Giải phóng triệt để RAM & VRAM GPU giữa các giai đoạn nạp mô hình."""
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        if hasattr(torch.cuda, "ipc_collect"):
            try:
                torch.cuda.ipc_collect()
            except Exception:
                pass


def assert_no_holdout_leakage(df: pd.DataFrame, split_name: str) -> None:
    """Chặn tuyệt đối mẫu sinh bởi họ Hold-Out (Qwen/* hoặc Phi-*) trong tập Stacking Val."""
    meta_cols = [
        c
        for c in ("source", "aug_model", "generator", "llm_family", "model", "model_name", "aug_type", "genre")
        if c in df.columns
    ]
    for col in meta_cols:
        series = df[col].dropna().astype(str)
        bad_mask = series.str.contains(FORBIDDEN_HOLDOUT_PATTERN, regex=True)
        if bad_mask.any():
            examples = series[bad_mask].unique()[:5].tolist()
            raise ValueError(
                f"[ANTI-LEAKAGE VIOLATION] Phát hiện họ Hold-Out bị cấm (Qwen/Phi) trong "
                f"{split_name} ở cột '{col}': {examples}"
            )


def get_counterfactual_mask(df: pd.DataFrame) -> np.ndarray:
    """Nhận diện mẫu Cross-Family Counterfactual từ cột `aug_type`."""
    if "aug_type" in df.columns:
        vals = df["aug_type"].fillna("").astype(str).str.strip().str.lower()
        return (~vals.isin(SEEN_AUG_VALUES)).to_numpy(dtype=bool)
    if "is_counterfactual" in df.columns:
        vals = df["is_counterfactual"].fillna(0)
        if vals.dtype == bool:
            return vals.to_numpy(dtype=bool)
        return vals.astype(str).str.strip().str.lower().isin({"1", "true", "yes"}).to_numpy(dtype=bool)
    return np.zeros(len(df), dtype=bool)


def build_vi_hybrid_features(
    raw_logit_phobert: np.ndarray,
    raw_logit_xlmr: np.ndarray,
    zs_features: np.ndarray,
    t_phobert: float = 1.0,
    t_xlmr: float = 1.0,
) -> np.ndarray:
    """
    Xây dựng ma trận đặc trưng cho VI Hybrid Stacking Meta-Learner:
      - 7 đặc trưng Dual-PLM:
        [p_phobert, p_xlmr, logit_phobert, logit_xlmr, mean_p, max_p, abs_diff]
      - K đặc trưng thống kê Zero-Shot + XAI từ ZeroShotFeatureExtractor(lang='vi')
        (hỗ trợ động theo len(ZeroShotFeatureExtractor.FEATURE_NAMES), vd 15 hoặc 16 -> tổng 22 hoặc 23 chiều).
    """
    logit_pho = np.clip(
        np.asarray(raw_logit_phobert, dtype=np.float64) / max(float(t_phobert), 0.2),
        -15.0,
        15.0,
    )
    logit_xlmr = np.clip(
        np.asarray(raw_logit_xlmr, dtype=np.float64) / max(float(t_xlmr), 0.2),
        -15.0,
        15.0,
    )
    p_pho = sigmoid_np(logit_pho)
    p_xlmr = sigmoid_np(logit_xlmr)
    mean_p = 0.5 * (p_pho + p_xlmr)
    max_p = np.maximum(p_pho, p_xlmr)
    abs_diff = np.abs(p_pho - p_xlmr)

    zs_arr = np.asarray(zs_features, dtype=np.float64)
    if zs_arr.ndim == 1:
        zs_arr = zs_arr.reshape(1, -1)
    zs_arr = np.nan_to_num(zs_arr, nan=0.0, posinf=0.0, neginf=0.0)

    if len(logit_pho) != zs_arr.shape[0]:
        raise ValueError(
            f"Không khớp số mẫu giữa Dual-PLM ({len(logit_pho)}) và Zero-Shot features ({zs_arr.shape[0]})."
        )

    plm_matrix = np.column_stack([p_pho, p_xlmr, logit_pho, logit_xlmr, mean_p, max_p, abs_diff])
    return np.hstack([plm_matrix, zs_arr])


def compute_ece(probs: np.ndarray, labels: np.ndarray, n_bins: int = 10) -> float:
    probs_arr = np.asarray(probs, dtype=np.float64)
    labels_arr = np.asarray(labels, dtype=np.float64)
    n = len(probs_arr)
    if n == 0:
        return 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (probs_arr >= lo) & (probs_arr <= hi if i == n_bins - 1 else probs_arr < hi)
        if np.any(mask):
            acc_bin = float(np.mean((probs_arr[mask] >= 0.5) == labels_arr[mask]))
            conf_bin = float(np.mean(np.where(probs_arr[mask] >= 0.5, probs_arr[mask], 1.0 - probs_arr[mask])))
            ece += (np.sum(mask) / n) * abs(acc_bin - conf_bin)
    return float(ece)


def fit_temperature_from_logits(logits: np.ndarray, labels: np.ndarray) -> Dict[str, float]:
    logits_arr = np.asarray(logits, dtype=np.float64)
    labels_arr = np.asarray(labels, dtype=np.float64)

    def _nll(temp: float) -> float:
        p = np.clip(sigmoid_np(logits_arr / temp), 1e-7, 1.0 - 1e-7)
        return float(-np.mean(labels_arr * np.log(p) + (1.0 - labels_arr) * np.log(1.0 - p)))

    nll_before = _nll(1.0)
    ece_before = compute_ece(sigmoid_np(logits_arr), labels_arr)
    opt = minimize_scalar(_nll, bounds=(0.5, 5.0), method="bounded")
    best_t = float(opt.x)
    nll_after = _nll(best_t)
    ece_after = compute_ece(sigmoid_np(logits_arr / best_t), labels_arr)
    return {
        "temperature": round(best_t, 4),
        "val_nll_before": round(nll_before, 5),
        "val_nll_after": round(nll_after, 5),
        "val_ece_before": round(ece_before, 5),
        "val_ece_after": round(ece_after, 5),
    }


def fit_dual_plm_weights(p_phobert: np.ndarray, p_xlmr: np.ndarray, labels: np.ndarray) -> Dict[str, float]:
    """Tối ưu trọng số Weighted Soft Voting [w_phobert, w_xlmr] giảm NLL trên Validation mở rộng."""
    y = np.asarray(labels, dtype=np.float64)
    prob_mat = np.column_stack([p_phobert, p_xlmr])

    def _loss(w: np.ndarray) -> float:
        w_norm = w / np.sum(w)
        p_blend = np.clip(prob_mat @ w_norm, 1e-7, 1.0 - 1e-7)
        return float(-np.mean(y * np.log(p_blend) + (1.0 - y) * np.log(1.0 - p_blend)))

    res = minimize(
        _loss,
        x0=np.array([0.5, 0.5]),
        bounds=[(0.1, 0.9), (0.1, 0.9)],
        method="SLSQP",
        constraints={"type": "eq", "fun": lambda w: np.sum(w) - 1.0},
    )
    w_opt = res.x / np.sum(res.x)
    return {"phobert": round(float(w_opt[0]), 4), "xlmr": round(float(w_opt[1]), 4)}


def compute_binary_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float = 0.5,
    genres: Optional[List[str]] = None,
) -> Dict[str, Any]:
    y_int = np.asarray(y_true, dtype=np.int64)
    probs = np.asarray(y_prob, dtype=np.float64)
    n = len(y_int)
    if n == 0:
        return {
            "count": 0,
            "accuracy": 0.0,
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "auc": None,
            "fpr": None,
            "fnr": None,
            "threshold": float(threshold),
        }

    preds = (probs >= threshold).astype(np.int64)
    acc = float(accuracy_score(y_int, preds))
    prec, rec, f1, _ = precision_recall_fscore_support(y_int, preds, average="binary", zero_division=0)

    if len(np.unique(y_int)) >= 2:
        try:
            auc: Optional[float] = float(roc_auc_score(y_int, probs))
        except Exception:
            auc = None
    else:
        auc = None

    human_mask = y_int == 0
    ai_mask = y_int == 1
    fpr = float(np.mean(preds[human_mask] == 1)) if np.any(human_mask) else None
    fnr = float(np.mean(preds[ai_mask] == 0)) if np.any(ai_mask) else None
    tn, fp, fn, tp = confusion_matrix(y_int, preds, labels=[0, 1]).ravel()

    res: Dict[str, Any] = {
        "count": int(n),
        "accuracy": round(acc, 5),
        "precision": round(float(prec), 5),
        "recall": round(float(rec), 5),
        "f1": round(float(f1), 5),
        "auc": round(auc, 5) if auc is not None else None,
        "fpr": round(fpr, 5) if fpr is not None else None,
        "fnr": round(fnr, 5) if fnr is not None else None,
        "threshold": round(float(threshold), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }

    if genres is not None and len(genres) == n:
        per_genre: Dict[str, Any] = {}
        df_eval = pd.DataFrame({"genre": genres, "label": y_int, "pred": preds, "prob": probs})
        for g, grp in df_eval.groupby("genre"):
            g_acc = float((grp["label"] == grp["pred"]).mean())
            g_l = grp["label"].to_numpy()
            g_p = grp["pred"].to_numpy()
            per_genre[str(g)] = {
                "count": int(len(grp)),
                "true_label": int(grp["label"].mode().iloc[0]),
                "accuracy": round(g_acc, 4),
                "mean_ai_prob": round(float(grp["prob"].mean()), 4),
                "fp_count": int(np.sum((g_l == 0) & (g_p == 1))),
                "fn_count": int(np.sum((g_l == 1) & (g_p == 0))),
            }
        res["per_genre_metrics"] = per_genre

    return res


def _load_tokenizer_safe(local_dir: str, hf_name: str):
    if local_dir and os.path.isdir(local_dir):
        try:
            return AutoTokenizer.from_pretrained(local_dir, local_files_only=True)
        except Exception:
            pass
    try:
        return AutoTokenizer.from_pretrained(hf_name, local_files_only=True)
    except Exception:
        return AutoTokenizer.from_pretrained(hf_name)


def extract_plm_logits_sequential(
    model_type: str,
    ckpt_path: str,
    hf_name: str,
    local_tokenizer_dir: str,
    text_splits: Dict[str, List[str]],
    max_length: int,
    use_pyvi: bool,
    batch_size: int,
    device: torch.device,
    use_fp16: bool,
) -> Dict[str, np.ndarray]:
    """
    Nạp ĐÚNG 1 mô hình PLM lên GPU, trích xuất raw logits cho toàn bộ các split,
    sau đó giải phóng sạch VRAM trước khi nạp mô hình tiếp theo (an toàn cho RTX 3050 4GB).
    """
    if not os.path.exists(ckpt_path):
        raise FileNotFoundError(f"Không tìm thấy checkpoint {model_type}: {ckpt_path}")

    print(f"\n[*] [Sequential GPU] Đang nạp {model_type} từ: {ckpt_path}")
    t0 = time.time()
    tokenizer = None
    model = None

    try:
        tokenizer = _load_tokenizer_safe(local_tokenizer_dir, hf_name)
        model = build_model(model_type, pretrained_name=hf_name, init_pretrained=False)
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

        vi_tokenizer = None
        if use_pyvi:
            from pyvi import ViTokenizer as _ViTokenizer
            vi_tokenizer = _ViTokenizer

        outputs: Dict[str, np.ndarray] = {}
        autocast_ctx = (lambda: torch.amp.autocast("cuda", enabled=True)) if (use_fp16 and device.type == "cuda") else nullcontext

        for split_name, raw_texts in text_splits.items():
            if not raw_texts:
                outputs[split_name] = np.array([], dtype=np.float64)
                continue

            if use_pyvi and vi_tokenizer is not None:
                proc_texts = [vi_tokenizer.tokenize(str(t).strip()) if str(t).strip() else "" for t in raw_texts]
            else:
                proc_texts = [str(t).strip() for t in raw_texts]

            n_texts = len(proc_texts)
            order = sorted(range(n_texts), key=lambda i: len(proc_texts[i]))
            ordered = [proc_texts[i] for i in order]

            chunks_logits: List[np.ndarray] = []
            with torch.inference_mode():
                for start in range(0, n_texts, batch_size):
                    batch_texts = ordered[start : start + batch_size]
                    enc = tokenizer(
                        batch_texts,
                        padding=True,
                        truncation=True,
                        max_length=max_length,
                        return_tensors="pt",
                    )
                    input_ids = enc["input_ids"].to(device)
                    attention_mask = enc["attention_mask"].to(device)
                    with autocast_ctx():
                        logits = model(input_ids=input_ids, attention_mask=attention_mask)
                    chunks_logits.append(logits.float().cpu().numpy())

            ordered_logits = np.concatenate(chunks_logits).astype(np.float64)
            restored = np.empty(n_texts, dtype=np.float64)
            for pos, orig_idx in enumerate(order):
                restored[orig_idx] = ordered_logits[pos]
            outputs[split_name] = restored
            print(f"    -> [{split_name}] Trích xuất {n_texts:,} logits ({model_type}) xong.")

        print(f"  [v] Hoàn tất {model_type} trong {time.time() - t0:.1f}s. Đang giải phóng VRAM...")
        return outputs
    finally:
        del model
        del tokenizer
        release_gpu_memory()


def extract_zero_shot_sequential(
    text_splits: Dict[str, List[str]],
    batch_size: int,
    device: torch.device,
    use_fp16: bool,
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """
    Nạp tuần tự ZeroShotFeatureExtractor(lang='vi', device=..., use_fp16=True)
    (NlpHUST/gpt2-vietnamese + text_forensics XAI), trích xuất ma trận (N, 15) rồi unload() giải phóng VRAM.
    """
    from zero_shot_features import ZeroShotFeatureExtractor

    print("\n[*] [Sequential GPU] Đang nạp ZeroShotFeatureExtractor(lang='vi') ...")
    t0 = time.time()
    extractor = None
    try:
        try:
            extractor = ZeroShotFeatureExtractor(lang="vi", device=device, use_fp16=use_fp16)
        except TypeError:
            extractor = ZeroShotFeatureExtractor(lang="vi", device=str(device), use_fp16=use_fp16)

        raw_names = getattr(extractor, "FEATURE_NAMES", None) or getattr(ZeroShotFeatureExtractor, "FEATURE_NAMES", None)
        expected_dim = len(raw_names) if raw_names else 16
        outputs: Dict[str, np.ndarray] = {}
        n_cols: Optional[int] = None

        for split_name, raw_texts in text_splits.items():
            if not raw_texts:
                outputs[split_name] = np.empty((0, expected_dim), dtype=np.float64)
                continue
            feats = extractor.extract_batch(raw_texts, batch_size=batch_size)
            feats_np = np.nan_to_num(np.asarray(feats, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
            if feats_np.ndim != 2 or feats_np.shape[0] != len(raw_texts):
                raise ValueError(
                    f"ZeroShotFeatureExtractor.extract_batch trả về shape không hợp lệ: "
                    f"{feats_np.shape} (kỳ vọng ({len(raw_texts)}, {expected_dim}))."
                )
            n_cols = feats_np.shape[1]
            outputs[split_name] = feats_np
            print(f"    -> [{split_name}] Trích xuất đặc trưng Zero-Shot + XAI: shape={feats_np.shape}")

        if raw_names is not None and (n_cols is None or len(raw_names) == n_cols):
            zs_names = [str(name) for name in raw_names]
        else:
            dim = n_cols if n_cols is not None else 15
            zs_names = [f"zs_xai_feat_{i}" for i in range(dim)]

        print(f"  [v] Hoàn tất Zero-Shot VI trong {time.time() - t0:.1f}s. Đang gọi unload() giải phóng VRAM...")
        return outputs, zs_names
    finally:
        if extractor is not None and hasattr(extractor, "unload"):
            try:
                extractor.unload()
            except Exception as exc:
                print(f"[!] Cảnh báo khi gọi extractor.unload(): {exc}")
        del extractor
        release_gpu_memory()


def build_candidate_pipelines(seed: int = 42) -> Dict[str, Pipeline]:
    """Danh sách các ứng viên Meta-Learner cho Stratified 5-Fold CV."""
    return {
        "logreg_c02": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=0.2, max_iter=2000, random_state=seed)),
            ]
        ),
        "logreg_c05": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=0.5, max_iter=2000, random_state=seed)),
            ]
        ),
        "logreg_c10": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=1.0, max_iter=2000, random_state=seed)),
            ]
        ),
        "logreg_c05_balanced": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=0.5, max_iter=2000, class_weight="balanced", random_state=seed)),
            ]
        ),
        "calibrated_mlp": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                (
                    "clf",
                    CalibratedClassifierCV(
                        estimator=MLPClassifier(
                            hidden_layer_sizes=(32, 16),
                            alpha=0.1,
                            learning_rate_init=1e-3,
                            max_iter=400,
                            early_stopping=True,
                            n_iter_no_change=15,
                            random_state=seed,
                        ),
                        method="sigmoid",
                        cv=3,
                    ),
                ),
            ]
        ),
        "calibrated_hgb": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                (
                    "clf",
                    CalibratedClassifierCV(
                        estimator=HistGradientBoostingClassifier(
                            max_iter=150,
                            max_depth=3,
                            learning_rate=0.05,
                            l2_regularization=1.0,
                            min_samples_leaf=20,
                            random_state=seed,
                        ),
                        method="sigmoid",
                        cv=3,
                    ),
                ),
            ]
        ),
    }


def optimize_threshold_under_fpr_constraint(
    probs: np.ndarray,
    y_true: np.ndarray,
    cf_mask: np.ndarray,
    max_fpr: float = 0.04,
) -> Dict[str, Any]:
    """
    Tìm ngưỡng quyết định `optimal_threshold` trên OOF probabilities sao cho:
      - Ràng buộc cứng: FPR trên Human gốc Val (`seen_human_mask`) <= `max_fpr` (mặc định 4.0%).
      - Mục tiêu tối ưu: Tối đa hóa Recall trên Counterfactual AI (`cf_ai_mask`),
        tie-break bằng `0.5 * seen_f1 + 0.5 * cf_recall`, sau đó `seen_accuracy`, `-seen_fpr`.
    """
    y_int = np.asarray(y_true, dtype=np.int64)
    p_arr = np.asarray(probs, dtype=np.float64)
    cf = np.asarray(cf_mask, dtype=bool)
    seen = ~cf

    seen_human = seen & (y_int == 0)
    if not np.any(seen_human):
        seen_human = y_int == 0

    cf_ai = cf & (y_int == 1)
    has_cf_ai = bool(np.any(cf_ai))
    seen_ai = seen & (y_int == 1)

    grid = np.linspace(0.15, 0.85, 701)

    best_feasible: Optional[Tuple[Tuple[float, ...], Dict[str, Any]]] = None
    best_fallback: Optional[Tuple[Tuple[float, ...], Dict[str, Any]]] = None

    for th in grid:
        preds = (p_arr >= th).astype(np.int64)
        seen_fpr = float(np.mean(preds[seen_human] == 1)) if np.any(seen_human) else 0.0

        seen_y = y_int[seen] if np.any(seen) else y_int
        seen_p = preds[seen] if np.any(seen) else preds
        seen_acc = float(accuracy_score(seen_y, seen_p))
        _, seen_rec, seen_f1, _ = precision_recall_fscore_support(seen_y, seen_p, average="binary", zero_division=0)

        cf_recall = float(np.mean(preds[cf_ai] == 1)) if has_cf_ai else float(seen_rec)
        if np.any(cf):
            _, _, cf_f1, _ = precision_recall_fscore_support(
                y_int[cf], preds[cf], average="binary", zero_division=0
            )
            cf_acc = float(accuracy_score(y_int[cf], preds[cf]))
        else:
            cf_f1 = float(seen_f1)
            cf_acc = seen_acc

        seen_ai_rec = float(np.mean(preds[seen_ai] == 1)) if np.any(seen_ai) else float(seen_rec)
        composite = 0.5 * float(seen_f1) + 0.5 * cf_recall

        stats = {
            "threshold": round(float(th), 4),
            "satisfies_fpr": bool(seen_fpr <= max_fpr + 1e-12),
            "seen_fpr": round(seen_fpr, 5),
            "seen_accuracy": round(seen_acc, 5),
            "seen_f1": round(float(seen_f1), 5),
            "seen_ai_recall": round(seen_ai_rec, 5),
            "cf_recall": round(cf_recall, 5),
            "cf_f1": round(float(cf_f1), 5),
            "cf_accuracy": round(cf_acc, 5),
            "composite_score": round(composite, 5),
        }

        if seen_fpr <= max_fpr + 1e-12:
            # Tối ưu Recall Counterfactual trước, tie-break giữ Seen F1/Acc cao & gần 0.5
            key = (
                round(cf_recall, 6),
                round(composite, 6),
                round(seen_acc, 6),
                -round(seen_fpr, 6),
                -abs(float(th) - 0.5),
            )
            if best_feasible is None or key > best_feasible[0]:
                best_feasible = (key, stats)

        # Fallback: ưu tiên giảm seen_fpr thấp nhất rồi mới tới composite
        fb_key = (-round(seen_fpr, 6), round(composite, 6), round(cf_recall, 6))
        if best_fallback is None or fb_key > best_fallback[0]:
            best_fallback = (fb_key, stats)

    if best_feasible is not None:
        return best_feasible[1]
    assert best_fallback is not None
    return best_fallback[1]


def extract_model_importance(pipeline: Pipeline, feature_names: List[str]) -> Dict[str, float]:
    """Trích xuất trọng số/hệ số đặc trưng nếu là LogisticRegression để phục vụ phân tích XAI."""
    clf = pipeline.named_steps.get("clf")
    if isinstance(clf, LogisticRegression) and hasattr(clf, "coef_"):
        coefs = clf.coef_[0]
        if len(coefs) == len(feature_names):
            return {name: round(float(val), 5) for name, val in zip(feature_names, coefs)}
    return {}


def select_and_train_meta_learner(
    X_val: np.ndarray,
    y_val: np.ndarray,
    cf_mask: np.ndarray,
    feature_names: List[str],
    max_fpr: float = 0.04,
    n_splits: int = 5,
    seed: int = 42,
) -> Tuple[str, Pipeline, Dict[str, Any], Dict[str, Any]]:
    """
    Chạy Stratified 5-Fold CV trên `vietnamese_v4_val_ext.csv`, chọn ứng viên Meta-Learner tốt nhất
    dưới ràng buộc cứng `FPR <= max_fpr` trên Human gốc Val, rồi fit lại trên toàn bộ `X_val, y_val`.
    """
    y_int = np.asarray(y_val, dtype=np.int64)
    cf_bool = np.asarray(cf_mask, dtype=bool)

    # Phân tầng giữ cân bằng đồng thời nhãn (0/1) và loại mẫu (Seen/Counterfactual)
    strat_key = y_int * 2 + cf_bool.astype(np.int64)
    _, counts = np.unique(strat_key, return_counts=True)
    if np.min(counts) < n_splits:
        strat_key = y_int

    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    splits = list(skf.split(X_val, strat_key))

    candidates = build_candidate_pipelines(seed=seed)
    cv_summary: Dict[str, Any] = {}

    best_name: Optional[str] = None
    best_rank_key: Optional[Tuple[Any, ...]] = None
    best_info: Dict[str, Any] = {}

    print("\n" + "=" * 95)
    print(f"  STRATIFIED {n_splits}-FOLD CV SO SÁNH VI HYBRID META-LEARNER (Ràng buộc: Seen Human FPR <= {max_fpr*100:.1f}%)")
    print("=" * 95)
    print(
        f"{'ỨNG VIÊN':<22} | {'TH*':<6} | {'SEEN FPR':<8} | {'SEEN ACC':<8} | "
        f"{'SEEN F1':<8} | {'CF REC':<8} | {'ALL AUC':<8} | {'OK?'}"
    )
    print("-" * 95)

    for name, proto_pipe in candidates.items():
        oof_probs = np.zeros(len(y_int), dtype=np.float64)
        for tr_idx, va_idx in splits:
            fold_pipe = build_candidate_pipelines(seed=seed)[name]
            fold_pipe.fit(X_val[tr_idx], y_int[tr_idx])
            oof_probs[va_idx] = fold_pipe.predict_proba(X_val[va_idx])[:, 1]

        th_res = optimize_threshold_under_fpr_constraint(oof_probs, y_int, cf_bool, max_fpr=max_fpr)
        all_auc = float(roc_auc_score(y_int, oof_probs)) if len(np.unique(y_int)) >= 2 else 0.5
        seen_metrics = compute_binary_metrics(y_int[~cf_bool], oof_probs[~cf_bool], threshold=th_res["threshold"])
        cf_metrics = (
            compute_binary_metrics(y_int[cf_bool], oof_probs[cf_bool], threshold=th_res["threshold"])
            if np.any(cf_bool)
            else None
        )

        entry = {
            "optimal_threshold": th_res["threshold"],
            "satisfies_fpr_constraint": th_res["satisfies_fpr"],
            "oof_all_auc": round(all_auc, 5),
            "oof_seen_fpr": th_res["seen_fpr"],
            "oof_seen_accuracy": th_res["seen_accuracy"],
            "oof_seen_f1": th_res["seen_f1"],
            "oof_cf_recall": th_res["cf_recall"],
            "oof_cf_f1": th_res["cf_f1"],
            "oof_composite_score": th_res["composite_score"],
            "oof_seen_metrics": seen_metrics,
            "oof_cf_metrics": cf_metrics,
        }
        cv_summary[name] = entry

        status_str = "PASS" if th_res["satisfies_fpr"] else "FAIL"
        print(
            f"{name:<22} | {th_res['threshold']:<6.3f} | {th_res['seen_fpr']*100:>7.2f}% | "
            f"{th_res['seen_accuracy']*100:>7.2f}% | {th_res['seen_f1']*100:>7.2f}% | "
            f"{th_res['cf_recall']*100:>7.2f}% | {all_auc*100:>7.2f}% | {status_str}"
        )

        # Xếp hạng: ưu tiên thỏa FPR <= 4.0%, sau đó tối đa hóa CF Recall, tie-break composite & AUC
        rank_key = (
            1 if th_res["satisfies_fpr"] else 0,
            round(th_res["cf_recall"], 5),
            round(th_res["composite_score"], 5),
            round(all_auc, 5),
            -round(th_res["seen_fpr"], 5),
        )
        if best_rank_key is None or rank_key > best_rank_key:
            best_rank_key = rank_key
            best_name = name
            best_info = entry

    print("=" * 95)
    assert best_name is not None
    print(
        f"[v] Ứng viên Meta-Learner chiến thắng: {best_name} | "
        f"Optimal Threshold={best_info['optimal_threshold']:.4f} | "
        f"OOF Seen FPR={best_info['oof_seen_fpr']*100:.2f}% | "
        f"OOF CF Recall={best_info['oof_cf_recall']*100:.2f}% | "
        f"OOF Seen Acc={best_info['oof_seen_accuracy']*100:.2f}%"
    )

    # Fit mô hình chiến thắng trên toàn bộ tập Val Ext
    final_pipeline = build_candidate_pipelines(seed=seed)[best_name]
    final_pipeline.fit(X_val, y_int)

    best_info["feature_importance"] = extract_model_importance(final_pipeline, feature_names)
    return best_name, final_pipeline, best_info, cv_summary


def load_temperature_from_json(path: str) -> Optional[float]:
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return max(0.2, float(data.get("temperature", 1.0)))
    except Exception:
        return None


def resolve_path(path_arg: str, base_dir: str) -> str:
    if os.path.isabs(path_arg) or os.path.exists(path_arg):
        return os.path.abspath(path_arg)
    return os.path.join(base_dir, path_arg)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Huấn luyện VI Hybrid Stacking Meta-Learner v4 (PhoBERT + XLM-R + 15 Zero-Shot/XAI Features)"
    )
    parser.add_argument("--val_file", type=str, default="data/vietnamese_v4_val_ext.csv", help="File CSV Validation mở rộng (Seen + CF)")
    parser.add_argument("--test_file", type=str, default="data/vietnamese_v3_test.csv", help="File CSV Test độc lập (2.250 mẫu) để đối chiếu")
    parser.add_argument("--models_dir", type=str, default="output/v4_candidate", help="Thư mục chứa phobert_best.pt & xlmr_vi_best.pt")
    parser.add_argument("--output_dir", type=str, default="output/v4_candidate", help="Thư mục xuất bundle .joblib và báo cáo")
    parser.add_argument("--phobert_ckpt", type=str, default=None, help="Override đường dẫn phobert_best.pt")
    parser.add_argument("--xlmr_ckpt", type=str, default=None, help="Override đường dẫn xlmr_vi_best.pt")
    parser.add_argument("--plm_batch_size", type=int, default=16, help="Batch size trích xuất Dual-PLM")
    parser.add_argument("--zs_batch_size", type=int, default=8, help="Batch size trích xuất Zero-Shot GPT-2 VI")
    parser.add_argument("--max_fpr", type=float, default=0.04, help="Ràng buộc cứng FPR trên Human gốc Val (mặc định 0.04 = 4.0%%)")
    parser.add_argument("--n_splits", type=int, default=5, help="Số fold Stratified CV (mặc định 5)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--refit_temperature", action="store_true", help="Fit lại Temperature Scaling trên val_file thay vì đọc JSON")
    parser.add_argument("--feature_cache", type=str, default=None, help="File .npz cache logits & zero-shot features để tái sử dụng nhanh")
    parser.add_argument("--no_fp16", action="store_true", help="Tắt FP16 (mặc định bật FP16 khi có CUDA)")
    parser.add_argument("--skip_test", action="store_true", help="Bỏ qua đánh giá trên test_file")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    base_dir = os.path.dirname(os.path.abspath(__file__))

    val_file = resolve_path(args.val_file, base_dir)
    test_file = resolve_path(args.test_file, base_dir) if args.test_file else None
    models_dir = resolve_path(args.models_dir, base_dir)
    output_dir = args.output_dir if os.path.isabs(args.output_dir) else os.path.join(base_dir, args.output_dir)
    os.makedirs(output_dir, exist_ok=True)

    phobert_ckpt = args.phobert_ckpt or os.path.join(models_dir, "phobert_best.pt")
    xlmr_ckpt = args.xlmr_ckpt or os.path.join(models_dir, "xlmr_vi_best.pt")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_fp16 = (not args.no_fp16) and (device.type == "cuda")

    print("=" * 85)
    print("  HUẤN LUYỆN VI HYBRID STACKING META-LEARNER v4 (DUAL-PLM + ZERO-SHOT + XAI)")
    print("=" * 85)
    print(f"[*] Thiết bị thực thi : {device} (FP16={use_fp16})")
    if device.type == "cuda":
        print(f"[*] GPU               : {torch.cuda.get_device_name(0)}")
    print(f"[*] Models Dir        : {models_dir}")
    print(f"[*] Output Dir        : {output_dir}")
    print(f"[*] Val Ext CSV       : {val_file}")

    # 1. Nạp dữ liệu Validation mở rộng & kiểm tra chống Data Leakage
    df_val = pd.read_csv(val_file)
    assert_no_holdout_leakage(df_val, "VI_STACKING_VAL_EXT")

    val_texts = df_val["text"].fillna("").astype(str).tolist()
    y_val = pd.to_numeric(df_val["label"], errors="raise").astype(np.int64).to_numpy()
    val_cf_mask = get_counterfactual_mask(df_val)
    print(
        f"  [v] Val Ext: {len(df_val):,} mẫu | Seen={(~val_cf_mask).sum():,} "
        f"(Human={((~val_cf_mask) & (y_val == 0)).sum():,}, AI={((~val_cf_mask) & (y_val == 1)).sum():,}) | "
        f"Counterfactual={val_cf_mask.sum():,}"
    )

    # Nạp Test độc lập nếu có
    df_test = None
    test_texts: List[str] = []
    y_test: Optional[np.ndarray] = None
    test_genres: Optional[List[str]] = None
    if (not args.skip_test) and test_file and os.path.exists(test_file):
        df_test = pd.read_csv(test_file)
        test_texts = df_test["text"].fillna("").astype(str).tolist()
        y_test = pd.to_numeric(df_test["label"], errors="raise").astype(np.int64).to_numpy()
        test_genres = (
            df_test["genre"].fillna("unknown").astype(str).tolist()
            if "genre" in df_test.columns
            else None
        )
        print(f"  [v] Test v3: {len(df_test):,} mẫu ({test_file})")

    text_splits: Dict[str, List[str]] = {"val": val_texts}
    if test_texts:
        text_splits["test"] = test_texts

    # 2. Trích xuất (hoặc nạp từ cache) Dual-PLM logits + 15 Zero-Shot/XAI features tuần tự theo GPU
    cache_path = resolve_path(args.feature_cache, base_dir) if args.feature_cache else None
    loaded_from_cache = False

    if cache_path and os.path.exists(cache_path):
        print(f"\n[*] Nạp đặc trưng đã cache từ: {cache_path}")
        cached = np.load(cache_path, allow_pickle=True)
        if len(cached["val_logit_phobert"]) == len(val_texts):
            val_logit_pho = cached["val_logit_phobert"]
            val_logit_xlmr = cached["val_logit_xlmr"]
            val_zs = cached["val_zs"]
            zs_feature_names = [str(x) for x in cached["zs_feature_names"].tolist()]
            test_logit_pho = cached["test_logit_phobert"] if "test_logit_phobert" in cached else None
            test_logit_xlmr = cached["test_logit_xlmr"] if "test_logit_xlmr" in cached else None
            test_zs = cached["test_zs"] if "test_zs" in cached else None
            loaded_from_cache = True
            print(f"  [v] Đã nạp cache hợp lệ (Val={len(val_texts):,}, ZS dim={val_zs.shape[1]}).")

    if not loaded_from_cache:
        # Giai đoạn A: PhoBERT base v2 (PyVi, 256 tokens)
        pho_logits_map = extract_plm_logits_sequential(
            model_type="phobert",
            ckpt_path=phobert_ckpt,
            hf_name="vinai/phobert-base-v2",
            local_tokenizer_dir=os.path.join(models_dir, "tokenizer_phobert"),
            text_splits=text_splits,
            max_length=256,
            use_pyvi=True,
            batch_size=args.plm_batch_size,
            device=device,
            use_fp16=use_fp16,
        )
        val_logit_pho = pho_logits_map["val"]
        test_logit_pho = pho_logits_map.get("test")

        # Giai đoạn B: XLM-RoBERTa / ViSoBERT (SentencePiece, 512 tokens, KHÔNG PyVi)
        xlmr_hf_name = "xlm-roberta-base"
        xlmr_meta_json = os.path.join(models_dir, "xlmr_vi_v4_test_results.json")
        if os.path.exists(xlmr_meta_json):
            try:
                with open(xlmr_meta_json, "r", encoding="utf-8") as mf:
                    xlmr_hf_name = str(json.load(mf).get("pretrained_name") or xlmr_hf_name)
            except Exception:
                pass
        xlmr_logits_map = extract_plm_logits_sequential(
            model_type="xlmr",
            ckpt_path=xlmr_ckpt,
            hf_name=xlmr_hf_name,
            local_tokenizer_dir=os.path.join(models_dir, "tokenizer_xlmr_vi"),
            text_splits=text_splits,
            max_length=512,
            use_pyvi=False,
            batch_size=max(4, args.plm_batch_size // 2),
            device=device,
            use_fp16=use_fp16,
        )
        val_logit_xlmr = xlmr_logits_map["val"]
        test_logit_xlmr = xlmr_logits_map.get("test")

        # Giai đoạn C: ZeroShotFeatureExtractor(lang='vi') (15 đặc trưng Zero-Shot GPT-2 VI + XAI)
        zs_map, zs_feature_names = extract_zero_shot_sequential(
            text_splits=text_splits,
            batch_size=args.zs_batch_size,
            device=device,
            use_fp16=use_fp16,
        )
        val_zs = zs_map["val"]
        test_zs = zs_map.get("test")

        if cache_path:
            os.makedirs(os.path.dirname(os.path.abspath(cache_path)), exist_ok=True)
            save_dict: Dict[str, Any] = {
                "val_logit_phobert": val_logit_pho,
                "val_logit_xlmr": val_logit_xlmr,
                "val_zs": val_zs,
                "zs_feature_names": np.array(zs_feature_names, dtype=object),
            }
            if test_logit_pho is not None and test_logit_xlmr is not None and test_zs is not None:
                save_dict["test_logit_phobert"] = test_logit_pho
                save_dict["test_logit_xlmr"] = test_logit_xlmr
                save_dict["test_zs"] = test_zs
            np.savez_compressed(cache_path, **save_dict)
            print(f"[v] Đã lưu feature cache tại: {cache_path}")

    # 3. Temperature Scaling & Dual-PLM Weights
    t_pho = None if args.refit_temperature else load_temperature_from_json(os.path.join(models_dir, "phobert_temperature.json"))
    t_xlmr = None if args.refit_temperature else load_temperature_from_json(os.path.join(models_dir, "xlmr_vi_temperature.json"))

    temp_details: Dict[str, Any] = {}
    if t_pho is None:
        calib_pho = fit_temperature_from_logits(val_logit_pho, y_val)
        t_pho = calib_pho["temperature"]
        temp_details["phobert"] = calib_pho
    else:
        temp_details["phobert"] = {"temperature": t_pho, "source": "phobert_temperature.json"}

    if t_xlmr is None:
        calib_xlmr = fit_temperature_from_logits(val_logit_xlmr, y_val)
        t_xlmr = calib_xlmr["temperature"]
        temp_details["xlmr"] = calib_xlmr
    else:
        temp_details["xlmr"] = {"temperature": t_xlmr, "source": "xlmr_vi_temperature.json"}

    vi_temperatures = {"phobert": round(float(t_pho), 4), "xlmr": round(float(t_xlmr), 4)}
    print(f"\n[*] VI Temperatures: PhoBERT T*={vi_temperatures['phobert']:.4f} | XLM-R T*={vi_temperatures['xlmr']:.4f}")

    val_p_pho = sigmoid_np(val_logit_pho / vi_temperatures["phobert"])
    val_p_xlmr = sigmoid_np(val_logit_xlmr / vi_temperatures["xlmr"])
    plm_weights = fit_dual_plm_weights(val_p_pho, val_p_xlmr, y_val)
    print(f"[*] Dual-PLM Weighted Soft Voting: PhoBERT={plm_weights['phobert']:.4f}, XLM-R={plm_weights['xlmr']:.4f}")

    # 4. Xây dựng ma trận đặc trưng 22 chiều (7 Dual-PLM + 15 Zero-Shot/XAI)
    feature_names = PLM_FEATURE_NAMES + zs_feature_names
    X_val = build_vi_hybrid_features(
        val_logit_pho,
        val_logit_xlmr,
        val_zs,
        t_phobert=vi_temperatures["phobert"],
        t_xlmr=vi_temperatures["xlmr"],
    )
    print(f"[*] Ma trận đặc trưng VI Hybrid Stacking Val: shape={X_val.shape} ({len(feature_names)} chiều)")
    if X_val.shape[1] != len(feature_names):
        raise ValueError(f"Số chiều ma trận ({X_val.shape[1]}) không khớp số tên đặc trưng ({len(feature_names)})!")

    # 5. Stratified 5-Fold CV chọn Meta-Learner & Optimal Threshold (ràng buộc FPR <= 4.0%)
    best_name, final_pipeline, best_info, cv_summary = select_and_train_meta_learner(
        X_val=X_val,
        y_val=y_val,
        cf_mask=val_cf_mask,
        feature_names=feature_names,
        max_fpr=args.max_fpr,
        n_splits=args.n_splits,
        seed=args.seed,
    )
    optimal_threshold = float(best_info["optimal_threshold"])

    # 6. Đánh giá kiểm chứng trên tập Test độc lập (vietnamese_v3_test.csv — 2.250 mẫu)
    test_comparison: Optional[Dict[str, Any]] = None
    if (
        y_test is not None
        and test_logit_pho is not None
        and test_logit_xlmr is not None
        and test_zs is not None
    ):
        print("\n" + "=" * 95)
        print(f"  ĐÁNH GIÁ ĐỐI CHIẾU TRÊN TẬP TEST ĐỘC LẬP ({os.path.basename(test_file)} — n={len(y_test):,})")
        print("=" * 95)
        test_p_pho = sigmoid_np(test_logit_pho / vi_temperatures["phobert"])
        test_p_xlmr = sigmoid_np(test_logit_xlmr / vi_temperatures["xlmr"])
        test_p_weighted = plm_weights["phobert"] * test_p_pho + plm_weights["xlmr"] * test_p_xlmr

        X_test = build_vi_hybrid_features(
            test_logit_pho,
            test_logit_xlmr,
            test_zs,
            t_phobert=vi_temperatures["phobert"],
            t_xlmr=vi_temperatures["xlmr"],
        )
        test_p_hybrid = final_pipeline.predict_proba(X_test)[:, 1]

        eval_rows = [
            ("PhoBERT v4 (Single)", test_p_pho, 0.5),
            ("XLM-RoBERTa v4 (Single)", test_p_xlmr, 0.5),
            ("VI Dual-PLM Weighted Voting", test_p_weighted, 0.5),
            (f"VI Hybrid Stacking ({best_name})", test_p_hybrid, optimal_threshold),
        ]
        test_comparison = {}
        print(f"{'MÔ HÌNH':<36} | {'ACC':<8} | {'PREC':<8} | {'REC':<8} | {'F1':<8} | {'AUC':<8} | {'FPR':<8}")
        print("-" * 95)
        for label_name, probs, th in eval_rows:
            m = compute_binary_metrics(y_test, probs, threshold=th, genres=test_genres)
            test_comparison[label_name] = m
            auc_s = f"{m['auc']*100:>7.2f}%" if m["auc"] is not None else "    N/A "
            fpr_s = f"{m['fpr']*100:>7.2f}%" if m["fpr"] is not None else "    N/A "
            print(
                f"{label_name:<36} | {m['accuracy']*100:>7.2f}% | {m['precision']*100:>7.2f}% | "
                f"{m['recall']*100:>7.2f}% | {m['f1']*100:>7.2f}% | {auc_s} | {fpr_s}"
            )
        print("=" * 95)

    # 7. Lưu Bundle joblib + vi_ensemble_weights.json + vi_hybrid_stacking_report.json
    bundle = {
        "pipeline": final_pipeline,
        "model_name": best_name,
        "feature_names": feature_names,
        "plm_feature_names": list(PLM_FEATURE_NAMES),
        "zero_shot_feature_names": list(zs_feature_names),
        "vi_temperatures": vi_temperatures,
        "optimal_threshold": optimal_threshold,
        "plm_weights": plm_weights,
        "max_fpr_constraint": float(args.max_fpr),
        "version": "v4_vi_hybrid",
    }
    bundle_path = os.path.join(output_dir, "vi_hybrid_stacking_v4.joblib")
    joblib.dump(bundle, bundle_path)
    print(f"\n[v] Đã lưu VI Hybrid Stacking Bundle : {bundle_path}")

    weights_payload = {
        "version": "v4_vi_hybrid",
        "plm_weights": plm_weights,
        "vi_temperatures": vi_temperatures,
        "optimal_threshold": optimal_threshold,
        "selected_meta_learner": best_name,
        "num_features": len(feature_names),
    }
    weights_path = os.path.join(output_dir, "vi_ensemble_weights.json")
    with open(weights_path, "w", encoding="utf-8") as f:
        json.dump(weights_payload, f, indent=2, ensure_ascii=False)
    print(f"[v] Đã lưu VI Ensemble Weights JSON  : {weights_path}")

    report_payload = {
        "version": "v4_vi_hybrid",
        "val_file": val_file,
        "test_file": test_file if test_comparison is not None else None,
        "val_samples": int(len(y_val)),
        "val_seen_samples": int((~val_cf_mask).sum()),
        "val_cf_samples": int(val_cf_mask.sum()),
        "max_fpr_constraint": float(args.max_fpr),
        "n_splits": int(args.n_splits),
        "feature_names": feature_names,
        "num_features": len(feature_names),
        "vi_temperatures": vi_temperatures,
        "temperature_details": temp_details,
        "plm_weights": plm_weights,
        "selected_model": best_name,
        "optimal_threshold": optimal_threshold,
        "selected_model_cv": best_info,
        "all_candidates_cv": cv_summary,
        "test_comparison": test_comparison,
    }
    report_path = os.path.join(output_dir, "vi_hybrid_stacking_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report_payload, f, indent=2, ensure_ascii=False)
    print(f"[v] Đã lưu VI Hybrid Stacking Report : {report_path}")
    print("=" * 85)


if __name__ == "__main__":
    main()
