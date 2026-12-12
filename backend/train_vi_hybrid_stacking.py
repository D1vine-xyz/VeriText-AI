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
4. StratifiedGroupKFold trên Validation, giữ bản gốc và mọi bản viết lại trong cùng fold:
   - So sánh `LogisticRegression` (nhiều mức C / balanced) vs `Calibrated MLP` vs `Calibrated HGB`.
   - Tối ưu Recall Counterfactual dưới ràng buộc cứng `FPR <= 4.0%` trên Human gốc Val.
5. Xuất artifacts chuẩn hóa vào `--output_dir` (mặc định `output/v4_candidate`):
   - `vi_hybrid_stacking_v4.joblib`
   - `vi_ensemble_weights.json`
   - `vi_hybrid_stacking_report.json`
"""

import os
import gc
import hashlib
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
from sklearn.ensemble import (
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
    VotingClassifier,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from transformers import AutoTokenizer

from hybrid_meta import (
    CleanDualBranchHybridClassifier,
    DualBranchUnionClassifier,
    TriBranchSpecialistClassifier,
    group_calibration_folds,
    remap_prob_to_half,
)
from models import build_model
from evaluate_full_unseen_gate import _split_into_sliding_chunks, build_hybrid_feature_matrix
from train_vi_features import ChunkLogits, feature_manifest, load_features, save_features, validate_features
from train_vi_safety import assert_split_isolation, get_counterfactual_mask, source_groups
from zero_shot_features import (
    CROSS_LM_ALL_FEATURE_NAMES,
    HUMAN_NORM_FEATURE_NAMES,
    compute_human_normality_features,
    fit_human_normality_stats,
)


VI_BUNDLE_VERSION = "v4_3_vi_hybrid"

PLM_FEATURE_NAMES: List[str] = [
    "p_phobert",
    "p_xlmr",
    "logit_phobert",
    "logit_xlmr",
    "mean_p",
    "max_p",
    "abs_diff",
]

PLM_V3_ANCHOR_EXTRA_NAMES: List[str] = [
    "p_phobert_v3",
    "logit_phobert_v3",
    "min_p",
    "diff_v4_v3",
]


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


def extract_family_tags(df: pd.DataFrame, y_true: np.ndarray, cf_mask: np.ndarray) -> np.ndarray:
    """Phân nhóm họ nguồn thuần từ metadata tập Val Ext (KHÔNG có Qwen/Phi): seen_human, seen_ai, gemma2, llama32, falcon3, granite31, smollm2, yi15."""
    sources = df["source"].fillna("").astype(str).str.lower().tolist() if "source" in df.columns else [""] * len(df)
    tags: List[str] = []
    for y_i, is_cf, src in zip(y_true, cf_mask, sources):
        src = src.partition("|")[0]
        if not is_cf:
            tags.append("seen_human" if int(y_i) == 0 else "seen_ai")
        elif "gemma3_4b" in src or "gemma3" in src:
            tags.append("gemma3_4b")
        elif "gemma2_9b" in src or "gemma9b" in src:
            tags.append("gemma2_9b")
        elif "llama31_8b" in src or "llama8b" in src:
            tags.append("llama31_8b")
        elif "gemma" in src:
            tags.append("gemma2")
        elif "llama1b" in src:
            tags.append("llama1b")
        elif "llama" in src:
            tags.append("llama32")
        elif "falcon1b" in src:
            tags.append("falcon1b")
        elif "falcon" in src:
            tags.append("falcon3")
        elif "granite" in src:
            tags.append("granite31")
        elif "smollm" in src:
            tags.append("smollm2")
        elif "yi15" in src or "yi_" in src or "cf_yi" in src:
            tags.append("yi15")
        else:
            tags.append("cf_other")
    return np.array(tags, dtype=object)


def compute_family_balanced_weights(
    y_true: np.ndarray,
    family_tags: np.ndarray,
    human_weight_multiplier: float = 1.15,
) -> np.ndarray:
    """
    Cân bằng trọng số mẫu theo họ AI trong Val Ext:
    - Nhóm Human giữ tổng trọng số `human_weight_multiplier * N_human` để bảo vệ chặt `FPR <= 4%`.
    - Các họ AI (seen_ai, gemma2, llama32, falcon3, ...) chia đều tổng trọng số `N_human` để họ thiểu số
      (ví dụ falcon3 = 141 mẫu) có tiếng nói ngang bằng với gemma2 và seen_ai.
    """
    y_int = np.asarray(y_true, dtype=np.int64)
    w = np.ones(len(y_int), dtype=np.float64)
    human_mask = y_int == 0
    n_human = int(np.sum(human_mask))
    if n_human == 0:
        return w

    w[human_mask] = float(human_weight_multiplier)
    ai_families = sorted(set(str(t) for t in family_tags[y_int == 1]))
    if not ai_families:
        return w

    target_per_family = float(n_human) / float(len(ai_families))
    for fam in ai_families:
        m = (y_int == 1) & (family_tags == fam)
        cnt = int(np.sum(m))
        if cnt > 0:
            w[m] = target_per_family / float(cnt)
    return w


def build_vi_hybrid_features(plm, zs, temperatures, feature_names, zs_names, human_norm_stats=None):
    """Dùng cùng thứ tự và cùng phép ghép đặc trưng với trình kiểm định."""
    outputs = {model: chunks.predictions(temperatures[model]) for model, chunks in plm.items()}
    matrix, status = build_hybrid_feature_matrix(
        lang="vi",
        plm_outputs=outputs,
        zs_matrix=zs["vi"],
        zs_names=zs_names,
        bundle_feature_names=feature_names,
        human_norm_stats=human_norm_stats,
        en_zs_matrix=zs.get("en"),
        en_zs_names=zs_names if "en" in zs else None,
    )
    if matrix is None:
        raise ValueError(f"Không ghép được đặc trưng stacking VI: {status}")
    return matrix, outputs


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


def fit_temperature_from_logits(chunks: ChunkLogits, labels: np.ndarray, indices: np.ndarray) -> Dict[str, float]:
    labels_arr = np.asarray(labels, dtype=np.float64)[indices]

    def probabilities(temp):
        return chunks.predictions(temp)[0][indices]

    def _nll(temp: float) -> float:
        p = np.clip(probabilities(temp), 1e-7, 1.0 - 1e-7)
        return float(-np.mean(labels_arr * np.log(p) + (1.0 - labels_arr) * np.log(1.0 - p)))

    nll_before = _nll(1.0)
    ece_before = compute_ece(probabilities(1.0), labels_arr)
    opt = minimize_scalar(_nll, bounds=(0.5, 5.0), method="bounded")
    best_t = min((1.0, round(float(opt.x), 4)), key=_nll)
    nll_after = _nll(best_t)
    ece_after = compute_ece(probabilities(best_t), labels_arr)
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
    chunk_words: int = 0,
    overlap_words: int = 30,
    max_chunks: int = 24,
) -> Dict[str, ChunkLogits]:
    """
    Nạp ĐÚNG 1 mô hình PLM lên GPU, trích xuất logits cho toàn bộ các split
    (hỗ trợ sliding-window chunking khớp 100% với `evaluate_full_unseen_gate.py` & `inference.py`),
    sau đó giải phóng sạch VRAM trước khi nạp mô hình tiếp theo (an toàn cho RTX 3050 4GB).
    """
    if not os.path.exists(ckpt_path):
        raise FileNotFoundError(f"Không tìm thấy checkpoint {model_type}: {ckpt_path}")

    print(f"\n[*] Đang nạp {model_type} từ: {ckpt_path} (chunk_words={chunk_words})")
    t0 = time.time()
    tokenizer = None
    model = None

    try:
        tokenizer = _load_tokenizer_safe(local_tokenizer_dir, hf_name)
        model = build_model(model_type, pretrained_name=hf_name, init_pretrained=False)
        ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=True)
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

        outputs: Dict[str, ChunkLogits] = {}
        autocast_ctx = (lambda: torch.amp.autocast("cuda", enabled=True)) if (use_fp16 and device.type == "cuda") else nullcontext

        for split_name, raw_texts in text_splits.items():
            if not raw_texts:
                raise ValueError(f"Tập {split_name} không có văn bản.")

            flat_chunks: List[str] = []
            doc_slices: List[Tuple[int, int, List[int]]] = []

            for raw_t in raw_texts:
                clean_t = str(raw_t or "").strip()
                words_len = len(clean_t.split())
                need_chunk = False
                seg_single: Optional[str] = None
                if chunk_words > 0 and words_len > int(chunk_words * 0.90):
                    check_str = clean_t
                    if use_pyvi and vi_tokenizer is not None and words_len <= chunk_words + 60:
                        seg_single = vi_tokenizer.tokenize(clean_t) if clean_t else ""
                        check_str = seg_single
                    tok_len = len(tokenizer.encode(check_str, add_special_tokens=False, truncation=False))
                    if tok_len > max_length - 6:
                        need_chunk = True

                start_idx = len(flat_chunks)
                if need_chunk:
                    c_list, c_weights = _split_into_sliding_chunks(
                        clean_t,
                        chunk_words=chunk_words,
                        overlap_words=overlap_words,
                        max_chunks=max_chunks,
                    )
                    for c in c_list:
                        if use_pyvi and vi_tokenizer is not None and c:
                            flat_chunks.append(vi_tokenizer.tokenize(c))
                        else:
                            flat_chunks.append(c)
                else:
                    c_weights = [max(1, words_len)]
                    if seg_single is not None:
                        flat_chunks.append(seg_single)
                    elif use_pyvi and vi_tokenizer is not None and clean_t:
                        flat_chunks.append(vi_tokenizer.tokenize(clean_t))
                    else:
                        flat_chunks.append(clean_t)
                doc_slices.append((start_idx, len(flat_chunks), c_weights))

            n_chunks = len(flat_chunks)
            order = sorted(range(n_chunks), key=lambda i: len(flat_chunks[i]))
            ordered = [flat_chunks[i] for i in order]

            chunks_logits: List[np.ndarray] = []
            with torch.inference_mode():
                for start in range(0, n_chunks, batch_size):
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

            chunk_raw_logits = np.empty(n_chunks, dtype=np.float32)
            chunk_raw_logits[order] = np.concatenate(chunks_logits).reshape(-1)
            outputs[split_name] = ChunkLogits(
                chunk_raw_logits,
                np.asarray([0] + [end for _, end, _ in doc_slices]),
                np.asarray([w for _, _, weights in doc_slices for w in weights]),
            )
            print(f"    -> [{split_name}] Trích xuất {len(raw_texts):,} docs / {n_chunks:,} chunks ({model_type}) xong.")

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
    lang: str = "vi",
) -> Tuple[Dict[str, np.ndarray], List[str]]:
    """
    Nạp tuần tự ZeroShotFeatureExtractor(lang=lang, device=..., use_fp16=True)
    trích xuất ma trận (N, K) rồi unload() giải phóng VRAM.
    """
    from zero_shot_features import ZeroShotFeatureExtractor

    print(f"\n[*] [Sequential GPU] Đang nạp ZeroShotFeatureExtractor(lang='{lang}') ...")
    t0 = time.time()
    extractor = None
    try:
        try:
            extractor = ZeroShotFeatureExtractor(lang=lang, device=device, use_fp16=use_fp16)
        except TypeError:
            extractor = ZeroShotFeatureExtractor(lang=lang, device=str(device), use_fp16=use_fp16)

        raw_names = getattr(extractor, "FEATURE_NAMES", None) or getattr(ZeroShotFeatureExtractor, "FEATURE_NAMES", None)
        expected_dim = len(raw_names) if raw_names else 16
        outputs: Dict[str, np.ndarray] = {}
        n_cols: Optional[int] = None

        for split_name, raw_texts in text_splits.items():
            if not raw_texts:
                outputs[split_name] = np.empty((0, expected_dim), dtype=np.float64)
                continue
            feats = extractor.extract_batch(raw_texts, batch_size=batch_size)
            feats_np = np.asarray(feats, dtype=np.float64)
            if feats_np.shape != (len(raw_texts), expected_dim) or not np.isfinite(feats_np).all():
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


def build_candidate_pipelines(seed: int = 42) -> Dict[str, Tuple[Pipeline, bool]]:
    """
    Danh sách ứng viên Meta-Learner cho Stratified 5-Fold CV.
    Trả về dict `{name: (pipeline, supports_sample_weight)}` để áp dụng Family-Balanced Weighting an toàn.
    """
    hgb_base = HistGradientBoostingClassifier(
        max_iter=200,
        max_depth=4,
        learning_rate=0.04,
        l2_regularization=1.5,
        min_samples_leaf=18,
        random_state=seed,
    )
    et_base = ExtraTreesClassifier(
        n_estimators=300,
        max_depth=14,
        min_samples_leaf=4,
        max_features="sqrt",
        random_state=seed,
        n_jobs=-1,
    )
    rf_base = RandomForestClassifier(
        n_estimators=250,
        max_depth=12,
        min_samples_leaf=4,
        max_features="sqrt",
        random_state=seed,
        n_jobs=-1,
    )
    lr_base = LogisticRegression(C=0.5, max_iter=2000, random_state=seed)

    return {
        "logreg_c05_fb": (
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=0.5, max_iter=2000, random_state=seed)),
            ]),
            True,
        ),
        "calibrated_hgb_fb": (
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("clf", CalibratedClassifierCV(estimator=hgb_base, method="sigmoid", cv=3)),
            ]),
            True,
        ),
        "calibrated_hgb_raw": (
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                (
                    "clf",
                    CalibratedClassifierCV(
                        estimator=HistGradientBoostingClassifier(
                            max_iter=180,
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
            ]),
            False,
        ),
        "calibrated_et_fb": (
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("clf", CalibratedClassifierCV(estimator=et_base, method="sigmoid", cv=3)),
            ]),
            True,
        ),
        "calibrated_rf_fb": (
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("clf", CalibratedClassifierCV(estimator=rf_base, method="sigmoid", cv=3)),
            ]),
            True,
        ),
        "soft_vote_hgb_et_fb": (
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                (
                    "clf",
                    VotingClassifier(
                        estimators=[
                            ("hgb", HistGradientBoostingClassifier(
                                max_iter=200, max_depth=4, learning_rate=0.04,
                                l2_regularization=1.5, min_samples_leaf=18, random_state=seed,
                            )),
                            ("et", ExtraTreesClassifier(
                                n_estimators=300, max_depth=14, min_samples_leaf=4,
                                max_features="sqrt", random_state=seed, n_jobs=-1,
                            )),
                        ],
                        voting="soft",
                        weights=[0.55, 0.45],
                    ),
                ),
            ]),
            True,
        ),
        "soft_vote_hgb_et_lr_fb": (
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                (
                    "clf",
                    VotingClassifier(
                        estimators=[
                            ("hgb", HistGradientBoostingClassifier(
                                max_iter=200, max_depth=4, learning_rate=0.04,
                                l2_regularization=1.5, min_samples_leaf=18, random_state=seed,
                            )),
                            ("et", ExtraTreesClassifier(
                                n_estimators=300, max_depth=14, min_samples_leaf=4,
                                max_features="sqrt", random_state=seed, n_jobs=-1,
                            )),
                            ("lr", lr_base),
                        ],
                        voting="soft",
                        weights=[0.45, 0.35, 0.20],
                    ),
                ),
            ]),
            True,
        ),
        "calibrated_mlp": (
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                (
                    "clf",
                    CalibratedClassifierCV(
                        estimator=MLPClassifier(
                            hidden_layer_sizes=(48, 24),
                            alpha=0.15,
                            learning_rate_init=1e-3,
                            max_iter=400,
                            early_stopping=False,  # Không tạo thêm tập dừng sớm tách ngẫu nhiên theo dòng.
                            n_iter_no_change=15,
                            random_state=seed,
                        ),
                        method="sigmoid",
                        cv=3,
                    ),
                ),
            ]),
            False,
        ),
    }


def optimize_threshold_under_fpr_constraint(
    probs: np.ndarray,
    y_true: np.ndarray,
    cf_mask: np.ndarray,
    family_tags: Optional[np.ndarray] = None,
    max_fpr: float = 0.04,
    min_seen_acc: float = 0.98,
) -> Dict[str, Any]:
    """
    Tìm ngưỡng quyết định `optimal_threshold` trên OOF probabilities sao cho:
      - Ràng buộc cứng: FPR trên Human gốc Val (`seen_human_mask`) <= `max_fpr`
        (ưu tiên thêm thỏa `seen_accuracy >= min_seen_acc` để chống suy giảm VI Base).
      - Mục tiêu tối ưu: Tối đa hóa `min_family_cf_recall` (họ CF yếu nhất như Falcon3 / Llama32)
        kết hợp `mean_family_cf_recall` và `seen_f1` — ép Meta-Learner tổng quát đồng đều mọi họ LLM!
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

    cf_families: List[str] = []
    if family_tags is not None and has_cf_ai:
        cf_families = sorted(set(str(t) for t in family_tags[cf_ai]))

    grid = np.linspace(0.10, 0.90, 801)

    best_strict: Optional[Tuple[Tuple[float, ...], Dict[str, Any]]] = None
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
        fam_recalls: Dict[str, float] = {}
        if cf_families and family_tags is not None:
            for fam in cf_families:
                fm = cf_ai & (family_tags == fam)
                if np.any(fm):
                    fam_recalls[fam] = float(np.mean(preds[fm] == 1))
            min_fam_rec = float(min(fam_recalls.values())) if fam_recalls else cf_recall
            mean_fam_rec = float(np.mean(list(fam_recalls.values()))) if fam_recalls else cf_recall
        else:
            min_fam_rec = cf_recall
            mean_fam_rec = cf_recall

        if np.any(cf):
            _, _, cf_f1, _ = precision_recall_fscore_support(
                y_int[cf], preds[cf], average="binary", zero_division=0
            )
            cf_acc = float(accuracy_score(y_int[cf], preds[cf]))
        else:
            cf_f1 = float(seen_f1)
            cf_acc = seen_acc

        seen_ai_rec = float(np.mean(preds[seen_ai] == 1)) if np.any(seen_ai) else float(seen_rec)
        composite = 0.45 * min_fam_rec + 0.30 * mean_fam_rec + 0.25 * float(seen_f1)

        stats = {
            "threshold": round(float(th), 4),
            "satisfies_fpr": bool(seen_fpr <= max_fpr + 1e-12),
            "satisfies_seen_acc": bool(seen_acc >= min_seen_acc - 1e-12),
            "seen_fpr": round(seen_fpr, 5),
            "seen_accuracy": round(seen_acc, 5),
            "seen_f1": round(float(seen_f1), 5),
            "seen_ai_recall": round(seen_ai_rec, 5),
            "cf_recall": round(cf_recall, 5),
            "min_family_cf_recall": round(min_fam_rec, 5),
            "mean_family_cf_recall": round(mean_fam_rec, 5),
            "per_family_cf_recall": {k: round(v, 5) for k, v in fam_recalls.items()},
            "cf_f1": round(float(cf_f1), 5),
            "cf_accuracy": round(cf_acc, 5),
            "composite_score": round(composite, 5),
        }

        if seen_fpr <= max_fpr + 1e-12:
            key = (
                round(composite, 6),
                round(min_fam_rec, 6),
                round(seen_acc, 6),
                -round(seen_fpr, 6),
                -abs(float(th) - 0.5),
            )
            if best_feasible is None or key > best_feasible[0]:
                best_feasible = (key, stats)
            if seen_acc >= min_seen_acc - 1e-12:
                if best_strict is None or key > best_strict[0]:
                    best_strict = (key, stats)

        fb_key = (-round(seen_fpr, 6), round(composite, 6), round(min_fam_rec, 6))
        if best_fallback is None or fb_key > best_fallback[0]:
            best_fallback = (fb_key, stats)

    if best_strict is not None:
        return best_strict[1]
    if best_feasible is not None:
        return best_feasible[1]
    assert best_fallback is not None
    return best_fallback[1]


def extract_model_importance(pipeline: Any, feature_names: List[str]) -> Dict[str, float]:
    """Trích xuất trọng số/hệ số đặc trưng nếu là LogisticRegression để phục vụ phân tích XAI."""
    if not hasattr(pipeline, "named_steps"):
        return {}
    clf = pipeline.named_steps.get("clf")
    if isinstance(clf, LogisticRegression) and hasattr(clf, "coef_"):
        coefs = clf.coef_[0]
        if len(coefs) == len(feature_names):
            return {name: round(float(val), 5) for name, val in zip(feature_names, coefs)}
    return {}


def grouped_validation_splits(
    y_int: np.ndarray,
    cf_bool: np.ndarray,
    family_tags: np.ndarray,
    groups: np.ndarray,
    n_splits: int,
    seed: int,
) -> Tuple[List[Tuple[np.ndarray, np.ndarray]], Dict[str, Any]]:
    """Chia theo nguồn văn bản gốc, phân tầng theo họ khi đủ nhóm."""
    if len(np.unique(groups)) < n_splits:
        raise ValueError("Không đủ nhóm văn bản gốc để chia fold.")
    for level, strat_key in (
        ("family", family_tags), ("label_and_cf", y_int * 2 + cf_bool.astype(np.int64)), ("label", y_int)
    ):
        if all(len(np.unique(groups[strat_key == k])) >= n_splits for k in np.unique(strat_key)):
            break
    cv = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    splits = list(cv.split(y_int, strat_key, groups))
    audit = {
        "splitter": "StratifiedGroupKFold",
        "internal_calibration": {"splitter": "StratifiedGroupKFold", "n_splits": 3},
        "seed": seed,
        "stratification": level,
        "source_groups": int(len(np.unique(groups))),
        "folds": [],
    }
    for fold, (train, val) in enumerate(splits):
        train_groups, val_groups = set(groups[train]), set(groups[val])
        if train_groups & val_groups:
            raise ValueError(f"Fold {fold} có nguồn văn bản ở cả hai phía.")
        if len(np.unique(y_int[train])) != 2 or len(np.unique(y_int[val])) != 2:
            raise ValueError(f"Fold {fold} thiếu nhãn Human hoặc AI, cần giảm --n_splits.")
        audit["folds"].append({
            "fold": fold,
            "train_rows": len(train),
            "validation_rows": len(val),
            "train_groups": len(train_groups),
            "validation_groups": len(val_groups),
            "group_overlap": len(train_groups & val_groups),
            "validation_groups_sha256": hashlib.sha256("".join(sorted(val_groups)).encode()).hexdigest(),
        })
    return splits, audit


def select_and_train_meta_learner(
    X_base: np.ndarray,
    val_plm: Dict[str, ChunkLogits],
    val_zero_shot: Dict[str, np.ndarray],
    zs_feature_names: List[str],
    y_val: np.ndarray,
    cf_mask: np.ndarray,
    family_tags: np.ndarray,
    base_feature_names: List[str],
    groups: np.ndarray,
    use_human_norm: bool = True,
    max_fpr: float = 0.04,
    min_seen_acc: float = 0.98,
    n_splits: int = 5,
    seed: int = 42,
    force_candidate: Optional[str] = None,
) -> Tuple[str, Pipeline, Dict[str, Any], Dict[str, Any], List[str], Optional[Dict[str, Any]], Dict[str, Any]]:
    """
    Chạy Stratified 5-Fold CV (có fold-safe `fit_human_normality_stats` chỉ fit trên Human `y_tr==0`
    và Family-Balanced Sample Weighting), tối ưu `min_family_cf_recall` dưới ràng buộc
    `seen_fpr <= max_fpr` & `seen_acc >= min_seen_acc`, rồi fit lại trên toàn bộ Val Ext.
    """
    y_int = np.asarray(y_val, dtype=np.int64)
    cf_bool = np.asarray(cf_mask, dtype=bool)
    val_zs = val_zero_shot["vi"]
    full_feature_names = list(base_feature_names) + (list(HUMAN_NORM_FEATURE_NAMES) if use_human_norm else [])

    splits, cv_audit = grouped_validation_splits(y_int, cf_bool, family_tags, groups, n_splits, seed)

    # Nhiệt độ và Human Normality của mỗi fold chỉ được fit từ phần train của chính fold đó.
    fold_matrices: List[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    for fold, (tr_idx, va_idx) in enumerate(splits):
        temps = {}
        for name, chunks in val_plm.items():
            indices = tr_idx[~cf_bool[tr_idx]] if name == "phobert_v3" else tr_idx
            temps[name] = fit_temperature_from_logits(chunks, y_int, indices)["temperature"]
        cv_audit["folds"][fold]["temperatures"] = temps
        X_fold, _ = build_vi_hybrid_features(val_plm, val_zero_shot, temps, base_feature_names, zs_feature_names)
        X_tr, X_va = X_fold[tr_idx], X_fold[va_idx]
        if use_human_norm:
            tr_human_zs = val_zs[tr_idx][y_int[tr_idx] == 0]
            hn_stats = fit_human_normality_stats(tr_human_zs, zs_feature_names)
            X_tr = np.hstack([X_tr, compute_human_normality_features(val_zs[tr_idx], zs_feature_names, hn_stats)])
            X_va = np.hstack([X_va, compute_human_normality_features(val_zs[va_idx], zs_feature_names, hn_stats)])
        sw_tr = compute_family_balanced_weights(y_int[tr_idx], family_tags[tr_idx], human_weight_multiplier=1.15)
        fold_matrices.append((tr_idx, va_idx, X_tr, X_va, sw_tr))

    candidates = build_candidate_pipelines(seed=seed)
    cv_summary: Dict[str, Any] = {}

    best_name: Optional[str] = None
    best_rank_key: Optional[Tuple[Any, ...]] = None
    best_info: Dict[str, Any] = {}

    print("\n" + "=" * 116)
    print(
        f"  STRATIFIED GROUP {n_splits}-FOLD CV SO SÁNH VI HYBRID META-LEARNER {VI_BUNDLE_VERSION} "
        f"(Seen FPR <= {max_fpr*100:.1f}%, Target Seen Acc >= {min_seen_acc*100:.1f}%)"
    )
    print("=" * 116)
    print(
        f"{'ỨNG VIÊN':<24} | {'TH*':<6} | {'S-FPR':<6} | {'S-ACC':<6} | "
        f"{'CF-REC':<6} | {'MIN-FM':<6} | {'FALCON':<6} | {'LLAMA':<6} | {'GEMMA':<6} | {'AUC':<6} | {'OK'}"
    )
    print("-" * 116)

    for name, (_, supports_sw) in candidates.items():
        oof_probs = np.zeros(len(y_int), dtype=np.float64)
        for tr_idx, va_idx, X_tr, X_va, sw_tr in fold_matrices:
            fold_pipe, _ = build_candidate_pipelines(seed=seed)[name]
            group_calibration_folds(fold_pipe, y_int[tr_idx], groups[tr_idx], seed)
            if supports_sw:
                fold_pipe.fit(X_tr, y_int[tr_idx], clf__sample_weight=sw_tr)
            else:
                fold_pipe.fit(X_tr, y_int[tr_idx])
            oof_probs[va_idx] = fold_pipe.predict_proba(X_va)[:, 1]

        th_res = optimize_threshold_under_fpr_constraint(
            oof_probs,
            y_int,
            cf_bool,
            family_tags=family_tags,
            max_fpr=max_fpr,
            min_seen_acc=min_seen_acc,
        )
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
            "satisfies_seen_acc_constraint": th_res["satisfies_seen_acc"],
            "oof_all_auc": round(all_auc, 5),
            "oof_seen_fpr": th_res["seen_fpr"],
            "oof_seen_accuracy": th_res["seen_accuracy"],
            "oof_seen_f1": th_res["seen_f1"],
            "oof_cf_recall": th_res["cf_recall"],
            "oof_min_family_cf_recall": th_res["min_family_cf_recall"],
            "oof_mean_family_cf_recall": th_res["mean_family_cf_recall"],
            "oof_per_family_cf_recall": th_res["per_family_cf_recall"],
            "oof_cf_f1": th_res["cf_f1"],
            "oof_composite_score": th_res["composite_score"],
            "oof_seen_metrics": seen_metrics,
            "oof_cf_metrics": cf_metrics,
        }
        cv_summary[name] = entry

        pf = th_res["per_family_cf_recall"]
        f_rec = pf.get("falcon3", th_res["cf_recall"]) * 100
        l_rec = pf.get("llama32", th_res["cf_recall"]) * 100
        g_rec = pf.get("gemma2", th_res["cf_recall"]) * 100
        ok_s = "PASS*" if (th_res["satisfies_fpr"] and th_res["satisfies_seen_acc"]) else ("PASS" if th_res["satisfies_fpr"] else "FAIL")
        print(
            f"{name:<24} | {th_res['threshold']:<6.3f} | {th_res['seen_fpr']*100:>5.2f}% | "
            f"{th_res['seen_accuracy']*100:>5.2f}% | {th_res['cf_recall']*100:>5.2f}% | "
            f"{th_res['min_family_cf_recall']*100:>5.2f}% | {f_rec:>5.1f}% | {l_rec:>5.1f}% | "
            f"{g_rec:>5.1f}% | {all_auc*100:>5.2f}% | {ok_s}"
        )

        rank_key = (
            1 if th_res["satisfies_fpr"] else 0,
            1 if th_res["satisfies_seen_acc"] else 0,
            round(th_res["composite_score"], 5),
            round(th_res["min_family_cf_recall"], 5),
            round(all_auc, 5),
            -round(th_res["seen_fpr"], 5),
        )
        if best_rank_key is None or rank_key > best_rank_key:
            best_rank_key = rank_key
            best_name = name
            best_info = entry

    # Ứng viên đặc biệt: DualBranchUnionClassifier (Nhánh A Seen Anchor @1% FPR + Nhánh B Unseen CF không chứa phobert_v3)
    branch_b_indices = [i for i, fn in enumerate(full_feature_names) if ("phobert_v3" not in fn and "v4_v3" not in fn)]
    dual_branch_params: Dict[str, float] = {}
    if np.any(cf_bool) and len(branch_b_indices) >= 5:
        oof_a = np.zeros(len(y_int), dtype=np.float64)
        oof_b = np.zeros(len(y_int), dtype=np.float64)
        for tr_idx, va_idx, X_tr, X_va, sw_tr in fold_matrices:
            m_cf_tr = (y_int[tr_idx] == 0) | cf_bool[tr_idx]
            sw_cf_full = np.ones(len(tr_idx), dtype=np.float64)
            sw_cf_full[m_cf_tr] = compute_family_balanced_weights(
                y_int[tr_idx][m_cf_tr], family_tags[tr_idx][m_cf_tr], human_weight_multiplier=1.10
            )
            db_fold = DualBranchUnionClassifier(branch_b_indices=branch_b_indices, seed=seed)
            db_fold.fit_branches(X_tr, y_int[tr_idx], seen_mask=~cf_bool[tr_idx], cf_mask=cf_bool[tr_idx],
                                 cf_sample_weight=sw_cf_full, groups=groups[tr_idx])
            pa, pb = db_fold.predict_branch_probs(X_va)
            oof_a[va_idx] = pa
            oof_b[va_idx] = pb

        hum_seen = (~cf_bool) & (y_int == 0)
        fpr_a_target = min(0.010, max(0.005, max_fpr * 0.25))
        fpr_b_target = max(0.020, max_fpr - fpr_a_target + 0.003)
        th_a = float(np.quantile(oof_a[hum_seen], 1.0 - fpr_a_target))
        th_b = float(np.quantile(oof_b[hum_seen], 1.0 - fpr_b_target))
        dual_branch_params = {"th_a": th_a, "th_b": th_b}
        oof_union = np.maximum(remap_prob_to_half(oof_a, th_a), remap_prob_to_half(oof_b, th_b))

        th_res = optimize_threshold_under_fpr_constraint(
            oof_union, y_int, cf_bool, family_tags=family_tags, max_fpr=max_fpr, min_seen_acc=min_seen_acc
        )
        all_auc = float(roc_auc_score(y_int, oof_union)) if len(np.unique(y_int)) >= 2 else 0.5
        seen_metrics = compute_binary_metrics(y_int[~cf_bool], oof_union[~cf_bool], threshold=th_res["threshold"])
        cf_metrics = compute_binary_metrics(y_int[cf_bool], oof_union[cf_bool], threshold=th_res["threshold"])
        db_name = "dual_branch_union_fb"
        entry = {
            "optimal_threshold": th_res["threshold"],
            "branch_th_a": round(th_a, 5),
            "branch_th_b": round(th_b, 5),
            "satisfies_fpr_constraint": th_res["satisfies_fpr"],
            "satisfies_seen_acc_constraint": th_res["satisfies_seen_acc"],
            "oof_all_auc": round(all_auc, 5),
            "oof_seen_fpr": th_res["seen_fpr"],
            "oof_seen_accuracy": th_res["seen_accuracy"],
            "oof_seen_f1": th_res["seen_f1"],
            "oof_cf_recall": th_res["cf_recall"],
            "oof_min_family_cf_recall": th_res["min_family_cf_recall"],
            "oof_mean_family_cf_recall": th_res["mean_family_cf_recall"],
            "oof_per_family_cf_recall": th_res["per_family_cf_recall"],
            "oof_cf_f1": th_res["cf_f1"],
            "oof_composite_score": th_res["composite_score"],
            "oof_seen_metrics": seen_metrics,
            "oof_cf_metrics": cf_metrics,
        }
        cv_summary[db_name] = entry
        pf = th_res["per_family_cf_recall"]
        f_rec = pf.get("falcon3", th_res["cf_recall"]) * 100
        l_rec = pf.get("llama32", th_res["cf_recall"]) * 100
        g_rec = pf.get("gemma2", th_res["cf_recall"]) * 100
        ok_s = "PASS*" if (th_res["satisfies_fpr"] and th_res["satisfies_seen_acc"]) else ("PASS" if th_res["satisfies_fpr"] else "FAIL")
        print(
            f"{db_name:<24} | {th_res['threshold']:<6.3f} | {th_res['seen_fpr']*100:>5.2f}% | "
            f"{th_res['seen_accuracy']*100:>5.2f}% | {th_res['cf_recall']*100:>5.2f}% | "
            f"{th_res['min_family_cf_recall']*100:>5.2f}% | {f_rec:>5.1f}% | {l_rec:>5.1f}% | "
            f"{g_rec:>5.1f}% | {all_auc*100:>5.2f}% | {ok_s}"
        )
        rank_key = (
            1 if th_res["satisfies_fpr"] else 0,
            1 if th_res["satisfies_seen_acc"] else 0,
            round(th_res["composite_score"], 5),
            round(th_res["min_family_cf_recall"], 5),
            round(all_auc, 5),
            -round(th_res["seen_fpr"], 5),
        )
        if best_rank_key is None or rank_key > best_rank_key:
            best_rank_key = rank_key
            best_name = db_name
            best_info = entry

    # Ứng viên tối giản chống overfitting: CleanDualBranchHybridClassifier (Branch A = PhoBERT v3 Anchor 1D, Branch B = Dual-PLM L2 + tùy chọn Zero-Shot residual nhẹ)
    clean_candidates_params: Dict[str, Dict[str, Any]] = {}
    anchor_idx = full_feature_names.index("p_phobert_v3") if "p_phobert_v3" in full_feature_names else -1
    plm_b_indices = [
        i for i, fn in enumerate(full_feature_names)
        if fn in ("p_phobert", "p_xlmr", "logit_phobert", "logit_xlmr")
    ]
    zs_b_indices = [
        i for i, fn in enumerate(full_feature_names)
        if fn not in PLM_FEATURE_NAMES and fn not in PLM_V3_ANCHOR_EXTRA_NAMES
    ]

    def _compute_fluent_accented_weights(y_sub: np.ndarray, fam_sub: np.ndarray) -> np.ndarray:
        w = np.ones(len(y_sub), dtype=np.float64)
        nh = int(np.sum(y_sub == 0))
        if nh == 0:
            return w
        w[y_sub == 0] = 1.15
        fluent_fams = ["gemma3_4b", "gemma2_9b", "llama31_8b", "gemma2", "llama32"]
        accented_fams = ["falcon3", "granite31", "smollm2", "llama1b", "falcon1b", "yi15", "cf_other"]
        f_present = [f for f in fluent_fams if np.any((y_sub == 1) & (fam_sub == f))]
        a_present = [f for f in accented_fams if np.any((y_sub == 1) & (fam_sub == f))]
        if f_present and a_present:
            for grp, share in [(f_present, 0.55), (a_present, 0.45)]:
                for f in grp:
                    m = (y_sub == 1) & (fam_sub == f)
                    w[m] = (float(nh) * share / float(len(grp))) / float(np.sum(m))
            return w
        return compute_family_balanced_weights(y_sub, fam_sub, human_weight_multiplier=1.15)

    if np.any(cf_bool) and anchor_idx >= 0 and len(plm_b_indices) >= 2:
        hum_seen = (~cf_bool) & (y_int == 0)
        cf_ai_mask = cf_bool & (y_int == 1)
        cf_fams_list = sorted(set(str(t) for t in family_tags[cf_ai_mask]))

        for cname, zs_w in [("clean_dual_branch_plm", 0.0), ("clean_dual_branch_hybrid", 0.08)]:
            oof_a = np.zeros(len(y_int), dtype=np.float64)
            oof_b = np.zeros(len(y_int), dtype=np.float64)
            for tr_idx, va_idx, X_tr, X_va, _ in fold_matrices:
                m_cf_tr = (y_int[tr_idx] == 0) | cf_bool[tr_idx]
                sw_cf_full = np.ones(len(tr_idx), dtype=np.float64)
                sw_cf_full[m_cf_tr] = _compute_fluent_accented_weights(
                    y_int[tr_idx][m_cf_tr], family_tags[tr_idx][m_cf_tr]
                )
                clf_fold = CleanDualBranchHybridClassifier(
                    anchor_index=anchor_idx,
                    branch_b_plm_indices=plm_b_indices,
                    branch_b_zs_indices=zs_b_indices,
                    zs_weight=zs_w,
                    c_plm=0.5,
                    c_zs=0.02,
                    seed=seed,
                )
                clf_fold.fit_branches(X_tr, y_int[tr_idx], cf_mask=cf_bool[tr_idx], cf_sample_weight=sw_cf_full)
                pa, pb = clf_fold.predict_branch_probs(X_va)
                oof_a[va_idx] = pa
                oof_b[va_idx] = pb

            # Tìm cặp (fpr_a, fpr_b) trực tiếp trên OOF Val Ext thỏa seen_fpr <= max_fpr & seen_acc >= min_seen_acc
            best_pair: Optional[Tuple[Tuple[float, ...], float, float, Dict[str, Any]]] = None
            for fa in (0.008, 0.010, 0.012, 0.014, 0.016):
                th_a_c = float(np.quantile(oof_a[hum_seen], 1.0 - fa))
                for fb in (0.018, 0.020, 0.022, 0.024, 0.026, 0.028):
                    th_b_c = float(np.quantile(oof_b[hum_seen], 1.0 - fb))
                    u_probs = np.maximum(remap_prob_to_half(oof_a, th_a_c), remap_prob_to_half(oof_b, th_b_c))
                    preds_c = (u_probs >= 0.5).astype(np.int64)
                    s_fpr = float(np.mean(preds_c[hum_seen] == 1))
                    s_acc = float(accuracy_score(y_int[~cf_bool], preds_c[~cf_bool]))
                    _, _, s_f1, _ = precision_recall_fscore_support(
                        y_int[~cf_bool], preds_c[~cf_bool], average="binary", zero_division=0
                    )
                    cf_rec = float(np.mean(preds_c[cf_ai_mask] == 1))
                    fam_recs = {
                        fam: float(np.mean(preds_c[cf_ai_mask & (family_tags == fam)] == 1))
                        for fam in cf_fams_list
                    }
                    min_fr = float(min(fam_recs.values())) if fam_recs else cf_rec
                    mean_fr = float(np.mean(list(fam_recs.values()))) if fam_recs else cf_rec
                    comp = 0.45 * min_fr + 0.30 * mean_fr + 0.25 * float(s_f1)
                    sat_fpr = bool(s_fpr <= max_fpr + 1e-12)
                    sat_acc = bool(s_acc >= min_seen_acc - 1e-12)
                    key = (
                        1 if sat_fpr else 0,
                        1 if sat_acc else 0,
                        round(comp, 6),
                        round(min_fr, 6),
                        -round(s_fpr, 6),
                    )
                    if best_pair is None or key > best_pair[0]:
                        best_pair = (
                            key,
                            th_a_c,
                            th_b_c,
                            {
                                "threshold": 0.5,
                                "fpr_a_target": fa,
                                "fpr_b_target": fb,
                                "satisfies_fpr": sat_fpr,
                                "satisfies_seen_acc": sat_acc,
                                "seen_fpr": round(s_fpr, 5),
                                "seen_accuracy": round(s_acc, 5),
                                "seen_f1": round(float(s_f1), 5),
                                "cf_recall": round(cf_rec, 5),
                                "min_family_cf_recall": round(min_fr, 5),
                                "mean_family_cf_recall": round(mean_fr, 5),
                                "per_family_cf_recall": {k: round(v, 5) for k, v in fam_recs.items()},
                                "cf_f1": round(float(precision_recall_fscore_support(y_int[cf_bool], preds_c[cf_bool], average="binary", zero_division=0)[2]), 5),
                                "composite_score": round(comp, 5),
                                "oof_union": u_probs,
                            },
                        )

            assert best_pair is not None
            _, th_a_opt, th_b_opt, st_opt = best_pair
            u_best = st_opt.pop("oof_union")
            clean_candidates_params[cname] = {"th_a": th_a_opt, "th_b": th_b_opt, "zs_weight": zs_w}
            all_auc = float(roc_auc_score(y_int, u_best)) if len(np.unique(y_int)) >= 2 else 0.5
            seen_metrics = compute_binary_metrics(y_int[~cf_bool], u_best[~cf_bool], threshold=0.5)
            cf_metrics = compute_binary_metrics(y_int[cf_bool], u_best[cf_bool], threshold=0.5)
            entry = {
                "optimal_threshold": 0.5,
                "branch_th_a": round(th_a_opt, 5),
                "branch_th_b": round(th_b_opt, 5),
                "fpr_a_target": st_opt["fpr_a_target"],
                "fpr_b_target": st_opt["fpr_b_target"],
                "zs_weight": zs_w,
                "satisfies_fpr_constraint": st_opt["satisfies_fpr"],
                "satisfies_seen_acc_constraint": st_opt["satisfies_seen_acc"],
                "oof_all_auc": round(all_auc, 5),
                "oof_seen_fpr": st_opt["seen_fpr"],
                "oof_seen_accuracy": st_opt["seen_accuracy"],
                "oof_seen_f1": st_opt["seen_f1"],
                "oof_cf_recall": st_opt["cf_recall"],
                "oof_min_family_cf_recall": st_opt["min_family_cf_recall"],
                "oof_mean_family_cf_recall": st_opt["mean_family_cf_recall"],
                "oof_per_family_cf_recall": st_opt["per_family_cf_recall"],
                "oof_cf_f1": st_opt["cf_f1"],
                "oof_composite_score": st_opt["composite_score"],
                "oof_seen_metrics": seen_metrics,
                "oof_cf_metrics": cf_metrics,
            }
            cv_summary[cname] = entry
            pf = st_opt["per_family_cf_recall"]
            f_rec = pf.get("falcon3", st_opt["cf_recall"]) * 100
            l_rec = pf.get("llama32", st_opt["cf_recall"]) * 100
            g_rec = pf.get("gemma2", st_opt["cf_recall"]) * 100
            ok_s = "PASS*" if (st_opt["satisfies_fpr"] and st_opt["satisfies_seen_acc"]) else ("PASS" if st_opt["satisfies_fpr"] else "FAIL")
            print(
                f"{cname:<24} | {0.5:<6.3f} | {st_opt['seen_fpr']*100:>5.2f}% | "
                f"{st_opt['seen_accuracy']*100:>5.2f}% | {st_opt['cf_recall']*100:>5.2f}% | "
                f"{st_opt['min_family_cf_recall']*100:>5.2f}% | {f_rec:>5.1f}% | {l_rec:>5.1f}% | "
                f"{g_rec:>5.1f}% | {all_auc*100:>5.2f}% | {ok_s}"
            )
            rank_key = (
                1 if st_opt["satisfies_fpr"] else 0,
                1 if st_opt["satisfies_seen_acc"] else 0,
                round(st_opt["composite_score"], 5),
                round(st_opt["min_family_cf_recall"], 5),
                round(all_auc, 5),
                -round(st_opt["seen_fpr"], 5),
            )
            if best_rank_key is None or rank_key > best_rank_key:
                best_rank_key = rank_key
                best_name = cname
                best_info = entry

    # Ứng viên Tri-Branch Specialist Union: tách riêng Fluent Cross-Arch (PhoBERT+XLM-R) và Zero-Shot+Accented (PhoBERT+ZS+HN, không XLM-R)
    tri_branch_params: Dict[str, Any] = {}
    b2_zs_indices = [
        i for i, fn in enumerate(full_feature_names)
        if fn in ("p_phobert", "logit_phobert") or (fn not in PLM_FEATURE_NAMES and fn not in PLM_V3_ANCHOR_EXTRA_NAMES)
    ]

    def _build_tri_masks_and_weights(y_sub: np.ndarray, fam_sub: np.ndarray, cf_sub: np.ndarray):
        fluent_set = {"gemma3_4b", "gemma2_9b", "llama31_8b", "gemma2", "llama32"}
        accent_set = {"falcon3", "granite31", "smollm2", "llama1b", "falcon1b", "yi15", "cf_other"}
        m_fl = (y_sub == 0) | np.isin(fam_sub, list(fluent_set))
        m_ac = (y_sub == 0) | np.isin(fam_sub, list(accent_set))
        if not np.any(m_fl & (y_sub == 1)):
            m_fl = (y_sub == 0) | cf_sub
        if not np.any(m_ac & (y_sub == 1)):
            m_ac = (y_sub == 0) | cf_sub
        sw_fl = np.ones(len(y_sub), dtype=np.float64)
        sw_fl[m_fl] = compute_family_balanced_weights(y_sub[m_fl], fam_sub[m_fl], human_weight_multiplier=1.15)
        sw_ac = np.ones(len(y_sub), dtype=np.float64)
        sw_ac[m_ac] = compute_family_balanced_weights(y_sub[m_ac], fam_sub[m_ac], human_weight_multiplier=1.15)
        return m_fl, m_ac, sw_fl, sw_ac

    if np.any(cf_bool) and anchor_idx >= 0 and len(plm_b_indices) >= 2 and len(b2_zs_indices) >= 4:
        hum_seen = (~cf_bool) & (y_int == 0)
        cf_ai_mask = cf_bool & (y_int == 1)
        cf_fams_list = sorted(set(str(t) for t in family_tags[cf_ai_mask]))
        oof_ta = np.zeros(len(y_int), dtype=np.float64)
        oof_tb1 = np.zeros(len(y_int), dtype=np.float64)
        oof_tb2 = np.zeros(len(y_int), dtype=np.float64)
        for tr_idx, va_idx, X_tr, X_va, _ in fold_matrices:
            m1_tr, m2_tr, sw1_tr, sw2_tr = _build_tri_masks_and_weights(
                y_int[tr_idx], family_tags[tr_idx], cf_bool[tr_idx]
            )
            tri_fold = TriBranchSpecialistClassifier(
                anchor_index=anchor_idx,
                branch_b1_indices=plm_b_indices,
                branch_b2_indices=b2_zs_indices,
                branch_b1_full_indices=branch_b_indices,
                c_b1=0.5,
                b1_hgb_weight=0.55,
                seed=seed,
            )
            tri_fold.fit_branches(X_tr, y_int[tr_idx], m1_tr, m2_tr, sw1_tr, sw2_tr, groups=groups[tr_idx])
            pa, pb1, pb2 = tri_fold.predict_branch_probs(X_va)
            oof_ta[va_idx] = pa
            oof_tb1[va_idx] = pb1
            oof_tb2[va_idx] = pb2

        best_tri: Optional[Tuple[Tuple[float, ...], float, float, float, Dict[str, Any]]] = None
        for fa in (0.008, 0.010, 0.012):
            th_a_c = float(np.quantile(oof_ta[hum_seen], 1.0 - fa))
            for fb1 in (0.018, 0.020, 0.022, 0.024, 0.026, 0.028):
                th_b1_c = float(np.quantile(oof_tb1[hum_seen], 1.0 - fb1))
                for fb2 in (0.012, 0.014, 0.016, 0.018):
                    th_b2_c = float(np.quantile(oof_tb2[hum_seen], 1.0 - fb2))
                    u_probs = np.maximum(
                        np.maximum(remap_prob_to_half(oof_ta, th_a_c), remap_prob_to_half(oof_tb1, th_b1_c)),
                        remap_prob_to_half(oof_tb2, th_b2_c),
                    )
                    preds_c = (u_probs >= 0.5).astype(np.int64)
                    s_fpr = float(np.mean(preds_c[hum_seen] == 1))
                    s_acc = float(accuracy_score(y_int[~cf_bool], preds_c[~cf_bool]))
                    _, _, s_f1, _ = precision_recall_fscore_support(
                        y_int[~cf_bool], preds_c[~cf_bool], average="binary", zero_division=0
                    )
                    cf_rec = float(np.mean(preds_c[cf_ai_mask] == 1))
                    fam_recs = {
                        fam: float(np.mean(preds_c[cf_ai_mask & (family_tags == fam)] == 1))
                        for fam in cf_fams_list
                    }
                    min_fr = float(min(fam_recs.values())) if fam_recs else cf_rec
                    mean_fr = float(np.mean(list(fam_recs.values()))) if fam_recs else cf_rec
                    comp = 0.45 * min_fr + 0.30 * mean_fr + 0.25 * float(s_f1)
                    sat_fpr = bool(s_fpr <= max_fpr + 1e-12)
                    sat_acc = bool(s_acc >= min_seen_acc - 1e-12)
                    key = (
                        1 if sat_fpr else 0,
                        1 if sat_acc else 0,
                        round(comp, 6),
                        round(min_fr, 6),
                        -round(s_fpr, 6),
                    )
                    if best_tri is None or key > best_tri[0]:
                        best_tri = (
                            key,
                            th_a_c,
                            th_b1_c,
                            th_b2_c,
                            {
                                "threshold": 0.5,
                                "fpr_a_target": fa,
                                "fpr_b1_target": fb1,
                                "fpr_b2_target": fb2,
                                "satisfies_fpr": sat_fpr,
                                "satisfies_seen_acc": sat_acc,
                                "seen_fpr": round(s_fpr, 5),
                                "seen_accuracy": round(s_acc, 5),
                                "seen_f1": round(float(s_f1), 5),
                                "cf_recall": round(cf_rec, 5),
                                "min_family_cf_recall": round(min_fr, 5),
                                "mean_family_cf_recall": round(mean_fr, 5),
                                "per_family_cf_recall": {k: round(v, 5) for k, v in fam_recs.items()},
                                "cf_f1": round(float(precision_recall_fscore_support(y_int[cf_bool], preds_c[cf_bool], average="binary", zero_division=0)[2]), 5),
                                "composite_score": round(comp, 5),
                                "oof_union": u_probs,
                            },
                        )
        assert best_tri is not None
        _, th_a_t, th_b1_t, th_b2_t, st_t = best_tri
        u_t = st_t.pop("oof_union")
        tri_branch_params = {"th_a": th_a_t, "th_b1": th_b1_t, "th_b2": th_b2_t}
        all_auc_t = float(roc_auc_score(y_int, u_t)) if len(np.unique(y_int)) >= 2 else 0.5
        tname = "tri_branch_specialist"
        entry_t = {
            "optimal_threshold": 0.5,
            "branch_th_a": round(th_a_t, 5),
            "branch_th_b1": round(th_b1_t, 5),
            "branch_th_b2": round(th_b2_t, 5),
            "fpr_a_target": st_t["fpr_a_target"],
            "fpr_b1_target": st_t["fpr_b1_target"],
            "fpr_b2_target": st_t["fpr_b2_target"],
            "satisfies_fpr_constraint": st_t["satisfies_fpr"],
            "satisfies_seen_acc_constraint": st_t["satisfies_seen_acc"],
            "oof_all_auc": round(all_auc_t, 5),
            "oof_seen_fpr": st_t["seen_fpr"],
            "oof_seen_accuracy": st_t["seen_accuracy"],
            "oof_seen_f1": st_t["seen_f1"],
            "oof_cf_recall": st_t["cf_recall"],
            "oof_min_family_cf_recall": st_t["min_family_cf_recall"],
            "oof_mean_family_cf_recall": st_t["mean_family_cf_recall"],
            "oof_per_family_cf_recall": st_t["per_family_cf_recall"],
            "oof_cf_f1": st_t["cf_f1"],
            "oof_composite_score": st_t["composite_score"],
            "oof_seen_metrics": compute_binary_metrics(y_int[~cf_bool], u_t[~cf_bool], threshold=0.5),
            "oof_cf_metrics": compute_binary_metrics(y_int[cf_bool], u_t[cf_bool], threshold=0.5),
        }
        cv_summary[tname] = entry_t
        pf = st_t["per_family_cf_recall"]
        f_rec = pf.get("falcon3", st_t["cf_recall"]) * 100
        l_rec = pf.get("llama32", st_t["cf_recall"]) * 100
        g_rec = pf.get("gemma2", st_t["cf_recall"]) * 100
        ok_s = "PASS*" if (st_t["satisfies_fpr"] and st_t["satisfies_seen_acc"]) else ("PASS" if st_t["satisfies_fpr"] else "FAIL")
        print(
            f"{tname:<24} | {0.5:<6.3f} | {st_t['seen_fpr']*100:>5.2f}% | "
            f"{st_t['seen_accuracy']*100:>5.2f}% | {st_t['cf_recall']*100:>5.2f}% | "
            f"{st_t['min_family_cf_recall']*100:>5.2f}% | {f_rec:>5.1f}% | {l_rec:>5.1f}% | "
            f"{g_rec:>5.1f}% | {all_auc_t*100:>5.2f}% | {ok_s}"
        )
        rank_key_t = (
            1 if st_t["satisfies_fpr"] else 0,
            1 if st_t["satisfies_seen_acc"] else 0,
            round(st_t["composite_score"], 5),
            round(st_t["min_family_cf_recall"], 5),
            round(all_auc_t, 5),
            -round(st_t["seen_fpr"], 5),
        )
        if best_rank_key is None or rank_key_t > best_rank_key:
            best_rank_key = rank_key_t
            best_name = tname
            best_info = entry_t

    print("=" * 116)
    if force_candidate:
        if force_candidate not in cv_summary:
            raise ValueError(f"--force_candidate không có trong kết quả CV: {force_candidate}")
        best_name = force_candidate
        best_info = cv_summary[force_candidate]
        print(f"[*] Chọn ứng viên theo --force_candidate: {best_name}")
    assert best_name is not None
    print(
        f"[v] Ứng viên Meta-Learner chiến thắng: {best_name} | "
        f"Optimal Threshold={best_info['optimal_threshold']:.4f} | "
        f"OOF Seen FPR={best_info['oof_seen_fpr']*100:.2f}% | "
        f"OOF Seen Acc={best_info['oof_seen_accuracy']*100:.2f}% | "
        f"OOF Min-Family CF Recall={best_info['oof_min_family_cf_recall']*100:.2f}% "
        f"({best_info['oof_per_family_cf_recall']})"
    )

    # Fit Human Normality Stats cuối cùng chỉ trên Human Val (y_val == 0) và fit Meta-Learner trên toàn bộ Val Ext
    final_human_norm_stats: Optional[Dict[str, Any]] = None
    if use_human_norm:
        final_human_norm_stats = fit_human_normality_stats(val_zs[y_int == 0], zs_feature_names)
        X_full = np.hstack([X_base, compute_human_normality_features(val_zs, zs_feature_names, final_human_norm_stats)])
    else:
        X_full = X_base

    if best_name == "tri_branch_specialist" and tri_branch_params:
        m1_all, m2_all, sw1_all, sw2_all = _build_tri_masks_and_weights(y_int, family_tags, cf_bool)
        final_pipeline = TriBranchSpecialistClassifier(
            anchor_index=anchor_idx,
            branch_b1_indices=plm_b_indices,
            branch_b2_indices=b2_zs_indices,
            branch_b1_full_indices=branch_b_indices,
            th_a=tri_branch_params["th_a"],
            th_b1=tri_branch_params["th_b1"],
            th_b2=tri_branch_params["th_b2"],
            c_b1=0.5,
            b1_hgb_weight=0.55,
            seed=seed,
        )
        final_pipeline.fit_branches(X_full, y_int, m1_all, m2_all, sw1_all, sw2_all, groups=groups)
    elif best_name in clean_candidates_params:
        cp = clean_candidates_params[best_name]
        m_cf_all = (y_int == 0) | cf_bool
        sw_cf_all = np.ones(len(y_int), dtype=np.float64)
        sw_cf_all[m_cf_all] = _compute_fluent_accented_weights(y_int[m_cf_all], family_tags[m_cf_all])
        final_pipeline = CleanDualBranchHybridClassifier(
            anchor_index=anchor_idx,
            branch_b_plm_indices=plm_b_indices,
            branch_b_zs_indices=zs_b_indices,
            th_a=cp["th_a"],
            th_b=cp["th_b"],
            zs_weight=cp["zs_weight"],
            c_plm=0.5,
            c_zs=0.02,
            seed=seed,
        )
        final_pipeline.fit_branches(X_full, y_int, cf_mask=cf_bool, cf_sample_weight=sw_cf_all)
    elif best_name == "dual_branch_union_fb":
        m_cf_all = (y_int == 0) | cf_bool
        sw_cf_all = np.ones(len(y_int), dtype=np.float64)
        sw_cf_all[m_cf_all] = compute_family_balanced_weights(
            y_int[m_cf_all], family_tags[m_cf_all], human_weight_multiplier=1.10
        )
        final_pipeline: Any = DualBranchUnionClassifier(
            branch_b_indices=branch_b_indices,
            th_a=dual_branch_params["th_a"],
            th_b=dual_branch_params["th_b"],
            seed=seed,
        )
        final_pipeline.fit_branches(X_full, y_int, seen_mask=~cf_bool, cf_mask=cf_bool,
                                    cf_sample_weight=sw_cf_all, groups=groups)
    else:
        final_sw = compute_family_balanced_weights(y_int, family_tags, human_weight_multiplier=1.15)
        final_pipeline, supports_sw = build_candidate_pipelines(seed=seed)[best_name]
        group_calibration_folds(final_pipeline, y_int, groups, seed)
        if supports_sw:
            final_pipeline.fit(X_full, y_int, clf__sample_weight=final_sw)
        else:
            final_pipeline.fit(X_full, y_int)

    best_info["feature_importance"] = extract_model_importance(final_pipeline, full_feature_names)
    return best_name, final_pipeline, best_info, cv_summary, full_feature_names, final_human_norm_stats, cv_audit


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
    parser.add_argument("--phobert_v3_ckpt", type=str, default=None, help="Tùy chọn PhoBERT v3 anchor (mặc định tự tìm phobert_v3_anchor.pt trong models_dir)")
    parser.add_argument("--xlmr_ckpt", type=str, default=None, help="Override đường dẫn xlmr_vi_best.pt")
    parser.add_argument("--plm_batch_size", type=int, default=16, help="Batch size trích xuất Dual-PLM")
    parser.add_argument("--zs_batch_size", type=int, default=8, help="Batch size trích xuất Zero-Shot GPT-2 VI")
    parser.add_argument("--max_fpr", type=float, default=0.038, help="Ràng buộc cứng FPR trên Human gốc Val (mặc định 0.038 = 3.8%%)")
    parser.add_argument("--min_seen_acc", type=float, default=0.980, help="Ngưỡng mục tiêu Accuracy trên Seen Val (mặc định 0.980 = 98.0%%)")
    parser.add_argument("--no_human_norm", action="store_true", help="Tắt 6 đặc trưng Unsupervised Human-Only Normality")
    parser.add_argument("--use_cross_lm", action="store_true", help="Bật 21 đặc trưng đối chiếu đa ngôn ngữ (gpt2 EN vs gpt2-vietnamese — 0 MB extra VRAM)")
    parser.add_argument("--disable_v3_anchor", action="store_true", help="Tắt PhoBERT v3 Anchor ngay cả khi có file phobert_v3_anchor.pt")
    parser.add_argument("--n_splits", type=int, default=5, help="Số fold Stratified CV (mặc định 5)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--refit_temperature", action="store_true", help="Fit lại Temperature Scaling trên val_file thay vì đọc JSON")
    parser.add_argument("--feature_cache", type=str, default=None, help="File .npz cache logits & zero-shot features để tái sử dụng nhanh")
    parser.add_argument("--cache_only", action="store_true", help="Chỉ dùng CPU với cache FP16 hợp lệ (thêm --no_fp16 nếu cache FP32)")
    parser.add_argument("--no_fp16", action="store_true", help="Tắt FP16 (mặc định bật FP16 khi có CUDA)")
    parser.add_argument("--skip_test", action="store_true", help="Bỏ qua đánh giá trên test_file")
    parser.add_argument("--force_candidate", type=str, default=None, help="Chỉ định ứng viên cụ thể (ví dụ tri_branch_specialist) sau khi chạy 5-fold CV")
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
    default_v3_anchor = os.path.join(models_dir, "phobert_v3_anchor.pt")
    phobert_v3_ckpt = None if args.disable_v3_anchor else (args.phobert_v3_ckpt or (default_v3_anchor if os.path.exists(default_v3_anchor) else None))
    use_v3_anchor = bool(phobert_v3_ckpt and os.path.exists(phobert_v3_ckpt))
    use_cross_lm = bool(args.use_cross_lm)

    if args.cache_only and not args.feature_cache:
        raise ValueError("--cache_only yêu cầu --feature_cache.")
    device = torch.device("cuda" if not args.cache_only and torch.cuda.is_available() else "cpu")
    use_fp16 = (not args.no_fp16) and (device.type == "cuda" or args.cache_only)

    print("=" * 85)
    print(f"  HUẤN LUYỆN VI HYBRID STACKING META-LEARNER {VI_BUNDLE_VERSION} (PLM ENSEMBLE + ZERO-SHOT + HUMAN NORM)")
    print("=" * 85)
    print(f"[*] Thiết bị thực thi : {device} (FP16={use_fp16})")
    if device.type == "cuda":
        print(f"[*] GPU               : {torch.cuda.get_device_name(0)}")
    print(f"[*] Models Dir        : {models_dir}")
    print(f"[*] Output Dir        : {output_dir}")
    print(f"[*] Val Ext CSV       : {val_file}")
    print(f"[*] PhoBERT v3 Anchor : {phobert_v3_ckpt if use_v3_anchor else 'None (disabled)'}")

    # 1. Nạp dữ liệu Validation mở rộng & kiểm tra chống Data Leakage
    df_val = pd.read_csv(val_file)
    assert_split_isolation(df_val, test_file)
    val_groups = source_groups(df_val)

    val_texts = df_val["text"].fillna("").astype(str).tolist()
    y_val = pd.to_numeric(df_val["label"], errors="raise").astype(np.int64).to_numpy()
    val_cf_mask = get_counterfactual_mask(df_val)
    val_family_tags = extract_family_tags(df_val, y_val, val_cf_mask)
    fam_dist = {str(k): int(v) for k, v in zip(*np.unique(val_family_tags, return_counts=True))}
    print(
        f"  [v] Val Ext: {len(df_val):,} mẫu | Seen={(~val_cf_mask).sum():,} "
        f"(Human={((~val_cf_mask) & (y_val == 0)).sum():,}, AI={((~val_cf_mask) & (y_val == 1)).sum():,}) | "
        f"Counterfactual={val_cf_mask.sum():,} | Families={fam_dist}"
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

    # 2. Ràng buộc cache với dữ liệu, trọng số và mã trích xuất.
    from zero_shot_features import ZeroShotFeatureExtractor
    zs_feature_names = list(ZeroShotFeatureExtractor.FEATURE_NAMES)
    cache_path = resolve_path(args.feature_cache, base_dir) if args.feature_cache else None
    checkpoints = {"phobert": phobert_ckpt, "xlmr": xlmr_ckpt}
    if use_v3_anchor:
        checkpoints["phobert_v3"] = phobert_v3_ckpt
    tokenizer_dirs = {
        "phobert": os.path.join(models_dir, "tokenizer_phobert"),
        "xlmr": os.path.join(models_dir, "tokenizer_xlmr_vi"),
    }
    files = {**checkpoints, "val_csv": val_file}
    if test_texts:
        files["test_csv"] = test_file
    for name in ("zero_shot_features.py", "text_forensics.py", "models.py", "evaluate_full_unseen_gate.py"):
        files[name] = os.path.join(base_dir, name)
    xlmr_hf_name = "xlm-roberta-base"
    for report_name in ("xlmr_vi_v4_val_results.json", "xlmr_vi_v4_test_results.json"):
        meta = os.path.join(models_dir, report_name)
        if os.path.isfile(meta):
            with open(meta, encoding="utf-8") as stream:
                xlmr_hf_name = json.load(stream).get("pretrained_name") or xlmr_hf_name
            break
    manifest = feature_manifest(
        files, tokenizer_dirs, {s: len(t) for s, t in text_splits.items()}, checkpoints,
        zs_feature_names, use_cross_lm, use_fp16,
    )
    manifest["xlmr_backbone"] = xlmr_hf_name
    cached = load_features(cache_path, manifest) if cache_path else None
    if cached is not None:
        plm, zero_shot = cached
        print(f"  [v] Cache khớp SHA-256 và schema: {cache_path}")
    else:
        if args.cache_only:
            raise ValueError("Cache không có, hỏng hoặc không khớp dữ liệu, mô hình hay schema.")
        plm = {s: {} for s in text_splits}
        zero_shot = {s: {} for s in text_splits}
        for name, checkpoint in checkpoints.items():
            is_pho = name.startswith("phobert")
            model_type = "phobert" if is_pho else "xlmr"
            logits = extract_plm_logits_sequential(
                model_type=model_type,
                ckpt_path=checkpoint,
                hf_name="vinai/phobert-base-v2" if is_pho else xlmr_hf_name,
                local_tokenizer_dir=tokenizer_dirs[model_type],
                text_splits=text_splits,
                max_length=256 if is_pho else 512,
                use_pyvi=is_pho,
                batch_size=args.plm_batch_size if is_pho else max(1, args.plm_batch_size // 2),
                device=device,
                use_fp16=use_fp16,
                chunk_words=175 if is_pho else 320,
                overlap_words=30 if is_pho else 45,
                max_chunks=24 if is_pho else 16,
            )
            for split in text_splits:
                plm[split][name] = logits[split]
        for lang in (("vi", "en") if use_cross_lm else ("vi",)):
            values, names = extract_zero_shot_sequential(
                text_splits=text_splits, batch_size=min(args.zs_batch_size, 8),
                device=device, use_fp16=use_fp16, lang=lang,
            )
            if names != zs_feature_names:
                raise ValueError(f"Schema Zero-Shot {lang} không khớp.")
            for split in text_splits:
                zero_shot[split][lang] = values[split]
        validate_features(manifest, plm, zero_shot)
        if cache_path:
            save_features(cache_path, manifest, plm, zero_shot)
            print(f"[v] Đã lưu cache logits từng đoạn tại: {cache_path}")

    # 3. Nhiệt độ và trọng số cuối cùng chỉ dùng khi fit lại trên toàn bộ Validation.
    temp_files = {
        "phobert": "phobert_temperature.json",
        "xlmr": "xlmr_vi_temperature.json",
        "phobert_v3": "phobert_v3_anchor_temperature.json",
    }
    temp_details = {}
    for name, chunks in plm["val"].items():
        path = os.path.join(models_dir, temp_files[name])
        temp = None if args.refit_temperature else load_temperature_from_json(path)
        if temp is None:
            indices = np.flatnonzero(~val_cf_mask) if name == "phobert_v3" else np.arange(len(y_val))
            temp_details[name] = fit_temperature_from_logits(chunks, y_val, indices)
        else:
            temp_details[name] = {"temperature": temp, "source": temp_files[name]}
    vi_temperatures = {k: round(v["temperature"], 4) for k, v in temp_details.items()}
    print(f"\n[*] VI Temperatures: {vi_temperatures}")

    # 4. Dùng chung hàm ghép đặc trưng với bộ kiểm định.
    plm_names_used = list(PLM_FEATURE_NAMES) + (list(PLM_V3_ANCHOR_EXTRA_NAMES) if use_v3_anchor else [])
    base_feature_names = plm_names_used + zs_feature_names + (list(CROSS_LM_ALL_FEATURE_NAMES) if use_cross_lm else [])
    X_val_base, val_outputs = build_vi_hybrid_features(
        plm["val"], zero_shot["val"], vi_temperatures, base_feature_names, zs_feature_names,
    )
    plm_weights = fit_dual_plm_weights(val_outputs["phobert"][0], val_outputs["xlmr"][0], y_val)
    print(f"[*] Ma trận đặc trưng lõi VI Val: shape={X_val_base.shape}")

    # 5. Stratified 5-Fold CV chọn Meta-Learner & Optimal Threshold (tối ưu Min-Family CF Recall)
    use_human_norm = not args.no_human_norm
    (
        best_name,
        final_pipeline,
        best_info,
        cv_summary,
        feature_names,
        human_norm_stats,
        cv_audit,
    ) = select_and_train_meta_learner(
        X_base=X_val_base,
        val_plm=plm["val"],
        val_zero_shot=zero_shot["val"],
        zs_feature_names=zs_feature_names,
        y_val=y_val,
        cf_mask=val_cf_mask,
        family_tags=val_family_tags,
        base_feature_names=base_feature_names,
        groups=val_groups,
        use_human_norm=use_human_norm,
        max_fpr=args.max_fpr,
        min_seen_acc=args.min_seen_acc,
        n_splits=args.n_splits,
        seed=args.seed,
        force_candidate=args.force_candidate,
    )
    optimal_threshold = float(best_info["optimal_threshold"])

    # 6. Đánh giá kiểm chứng trên tập Test độc lập (vietnamese_v3_test.csv — 2.250 mẫu)
    test_comparison: Optional[Dict[str, Any]] = None
    if y_test is not None:
        print("\n" + "=" * 95)
        print(f"  ĐÁNH GIÁ ĐỐI CHIẾU TRÊN TẬP TEST ĐỘC LẬP ({os.path.basename(test_file)} — n={len(y_test):,})")
        print("=" * 95)
        X_test, test_outputs = build_vi_hybrid_features(
            plm["test"], zero_shot["test"], vi_temperatures, feature_names,
            zs_feature_names, human_norm_stats=human_norm_stats,
        )
        test_p_pho = test_outputs["phobert"][0]
        test_p_xlmr = test_outputs["xlmr"][0]
        test_p_weighted = plm_weights["phobert"] * test_p_pho + plm_weights["xlmr"] * test_p_xlmr
        test_p_hybrid = final_pipeline.predict_proba(X_test)[:, 1]

        eval_rows = [
            ("PhoBERT v4 (Single)", test_p_pho, 0.5),
            ("XLM-RoBERTa v4 (Single)", test_p_xlmr, 0.5),
            ("VI Dual-PLM Weighted Voting", test_p_weighted, 0.5),
            (f"VI Hybrid Stacking ({best_name})", test_p_hybrid, optimal_threshold),
        ]
        if use_v3_anchor:
            test_p_pho_v3 = test_outputs["phobert_v3"][0]
            eval_rows.insert(0, ("PhoBERT v3 Anchor (Single)", test_p_pho_v3, 0.5))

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
        "plm_feature_names": plm_names_used,
        "zero_shot_feature_names": list(zs_feature_names),
        "human_norm_feature_names": list(HUMAN_NORM_FEATURE_NAMES) if human_norm_stats is not None else [],
        "human_norm_stats": human_norm_stats,
        "has_phobert_v3_anchor": use_v3_anchor,
        "use_cross_lm": use_cross_lm,
        "vi_temperatures": vi_temperatures,
        "temperatures": vi_temperatures,
        "optimal_threshold": optimal_threshold,
        "plm_weights": plm_weights,
        "max_fpr_constraint": float(args.max_fpr),
        "version": VI_BUNDLE_VERSION,
    }
    bundle_path = os.path.join(output_dir, "vi_hybrid_stacking_v4.joblib")
    joblib.dump(bundle, bundle_path)
    print(f"\n[v] Đã lưu VI Hybrid Stacking Bundle : {bundle_path}")

    # Khi hiệu chuẩn lại sau bước chia đoạn, xuất đúng nhiệt độ mà bundle sẽ sử dụng.
    if args.refit_temperature:
        for name, details in temp_details.items():
            with open(os.path.join(output_dir, temp_files[name]), "w", encoding="utf-8") as stream:
                json.dump({"model_type": name, "version": VI_BUNDLE_VERSION, **details},
                          stream, ensure_ascii=False, indent=2, allow_nan=False)

    weights_payload = {
        "version": VI_BUNDLE_VERSION,
        "plm_weights": plm_weights,
        "vi_temperatures": vi_temperatures,
        "optimal_threshold": optimal_threshold,
        "selected_meta_learner": best_name,
        "has_phobert_v3_anchor": use_v3_anchor,
        "has_human_norm": human_norm_stats is not None,
        "num_features": len(feature_names),
    }
    weights_path = os.path.join(output_dir, "vi_ensemble_weights.json")
    with open(weights_path, "w", encoding="utf-8") as f:
        json.dump(weights_payload, f, indent=2, ensure_ascii=False)
    print(f"[v] Đã lưu VI Ensemble Weights JSON  : {weights_path}")

    report_payload = {
        "version": VI_BUNDLE_VERSION,
        "val_file": val_file,
        "test_file": test_file if test_comparison is not None else None,
        "val_samples": int(len(y_val)),
        "val_seen_samples": int((~val_cf_mask).sum()),
        "val_cf_samples": int(val_cf_mask.sum()),
        "val_family_counts": fam_dist,
        "max_fpr_constraint": float(args.max_fpr),
        "min_seen_acc_target": float(args.min_seen_acc),
        "has_phobert_v3_anchor": use_v3_anchor,
        "has_human_norm": human_norm_stats is not None,
        "n_splits": int(args.n_splits),
        "grouped_cv": cv_audit,
        "feature_manifest": manifest,
        "forced_candidate": args.force_candidate,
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
