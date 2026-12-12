"""
Pipeline Huấn Luyện Thống Nhất Tuyến Tiếng Việt Thế Hệ v4 (VeriText AI v4)
Hỗ trợ 2 Backbone bổ trợ trong VI Dual-PLM Ensemble:
  1. --model_type phobert : vinai/phobert-base-v2 (Tách từ PyVi, max_length=256)
  2. --model_type xlmr    : xlm-roberta-base (SentencePiece trực tiếp, KHÔNG PyVi, max_length=512)

Tính năng cốt lõi v4:
- Chống Data Leakage tuyệt đối (chặn Qwen/* và Phi-* ở Train/Val theo ml-unseen-gate.md).
- Weighted BCEWithLogitsLoss từ cột `sample_weight` + Label Smoothing (0.05).
- Mixed Precision FP16 (CUDA AMP), AdamW (no-decay bias/LayerNorm), Cosine LR Warmup,
  Gradient Accumulation & Gradient Clipping (1.0).
- Đánh giá tách bạch `val_seen` (Val gốc) và `val_counterfactual` (Cross-Family Counterfactual Val
  theo cột `aug_type`), chọn checkpoint theo `0.4 * Seen_AUC + 0.6 * CF_vs_Human_AUC`.
  Với anchor chỉ có dữ liệu gốc, chọn theo Seen AUC.
- Hiệu chuẩn xác suất hậu kiểm Post-hoc Temperature Scaling trên Validation.
- Dùng `--skip_test` để chỉ hiệu chuẩn và xuất báo cáo Validation trước khi chạy cổng độc lập.
"""

import os
import sys
import math
import time
import json
import random
import argparse
import hashlib
from typing import Any, Dict, List, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader
from transformers import AutoTokenizer, get_cosine_schedule_with_warmup
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_auc_score,
)
from scipy.optimize import minimize_scalar

from models import build_model
from train_vi_safety import assert_split_isolation, get_counterfactual_mask


MODEL_SPECS: Dict[str, Dict[str, Any]] = {
    "phobert": {
        "canonical_type": "phobert",
        "pretrained_name": "vinai/phobert-base-v2",
        "default_max_length": 256,
        "use_pyvi": True,
        "ckpt_name": "phobert_best.pt",
        "temp_name": "phobert_temperature.json",
        "log_name": "training_log_phobert_v4.csv",
        "test_result_name": "phobert_v4_test_results.json",
        "tokenizer_dir": "tokenizer_phobert",
        "display_name": "PhoBERT base v2 (PyVi + 256 tokens)",
    },
    "xlmr": {
        "canonical_type": "xlmr",
        "pretrained_name": "xlm-roberta-base",
        "default_max_length": 512,
        "use_pyvi": False,
        "ckpt_name": "xlmr_vi_best.pt",
        "temp_name": "xlmr_vi_temperature.json",
        "log_name": "training_log_xlmr_vi_v4.csv",
        "test_result_name": "xlmr_vi_v4_test_results.json",
        "tokenizer_dir": "tokenizer_xlmr_vi",
        "display_name": "XLM-RoBERTa base (SentencePiece + 512 tokens)",
    },
}

def normalize_model_type(model_type: str) -> str:
    m = model_type.lower().strip()
    if m in ("phobert", "phobert-base", "phobert-base-v2"):
        return "phobert"
    if m in ("xlmr", "xlm-roberta", "xlm-roberta-base", "xlmr-vi"):
        return "xlmr"
    raise ValueError(f"Không hỗ trợ --model_type='{model_type}'. Chọn 'phobert' hoặc 'xlmr'.")


def set_seed(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False


def preprocess_vi_text(text: str, use_pyvi: bool, vi_tokenizer=None) -> str:
    clean = "" if text is None else str(text).strip()
    if use_pyvi and vi_tokenizer is not None and clean:
        return vi_tokenizer.tokenize(clean)
    return clean


class VietnameseV4Dataset(Dataset):
    """Dataset Tiếng Việt v4 pre-tokenize vào RAM (PyVi cho PhoBERT, thô SentencePiece cho XLM-R)."""

    def __init__(
        self,
        df: pd.DataFrame,
        tokenizer,
        max_length: int,
        use_pyvi: bool = False,
        use_sample_weights: bool = False,
        split_label: str = "dataset",
    ):
        raw_texts = df["text"].fillna("").astype(str).tolist()
        self.labels = pd.to_numeric(df["label"], errors="raise").astype(float).tolist()
        self.genres = (
            df["genre"].fillna("unknown").astype(str).tolist()
            if "genre" in df.columns
            else ["unknown"] * len(raw_texts)
        )

        if use_sample_weights and "sample_weight" in df.columns:
            raw_w = pd.to_numeric(df["sample_weight"], errors="coerce").fillna(1.0).clip(lower=0.05).to_numpy(dtype=np.float64)
            mean_w = float(np.mean(raw_w)) if len(raw_w) > 0 else 1.0
            norm_w = raw_w / max(mean_w, 1e-8)
            self.weights = norm_w.astype(np.float32).tolist()
            self.weight_stats = {
                "enabled": True,
                "raw_min": round(float(raw_w.min()), 4) if len(raw_w) else 1.0,
                "raw_max": round(float(raw_w.max()), 4) if len(raw_w) else 1.0,
                "raw_mean": round(mean_w, 4),
            }
        else:
            self.weights = [1.0] * len(raw_texts)
            self.weight_stats = {"enabled": False, "raw_min": 1.0, "raw_max": 1.0, "raw_mean": 1.0}

        vi_tokenizer = None
        if use_pyvi:
            try:
                from pyvi import ViTokenizer as _ViTokenizer
                vi_tokenizer = _ViTokenizer
            except ImportError as exc:
                raise ImportError(
                    "PhoBERT yêu cầu thư viện `pyvi`. Cài đặt bằng: pip install pyvi"
                ) from exc

        self.encoded_items: List[Dict[str, Any]] = []
        t0 = time.time()
        for idx, raw_text in enumerate(raw_texts):
            proc_text = preprocess_vi_text(raw_text, use_pyvi=use_pyvi, vi_tokenizer=vi_tokenizer)
            encoding = tokenizer(
                proc_text,
                truncation=True,
                max_length=max_length,
                padding=False,
                return_tensors=None,
            )
            self.encoded_items.append(
                {
                    "input_ids": encoding["input_ids"],
                    "attention_mask": encoding["attention_mask"],
                    "label": self.labels[idx],
                    "sample_weight": self.weights[idx],
                }
            )
        mode_str = "PyVi + PhoBERT" if use_pyvi else "SentencePiece XLM-R"
        print(
            f"    -> [{split_label}] Đã tiền xử lý {mode_str} (max_len={max_length}) cho "
            f"{len(raw_texts):,} mẫu trong {time.time() - t0:.1f}s"
        )

    def __len__(self) -> int:
        return len(self.encoded_items)

    def __getitem__(self, idx: int) -> Dict[str, Any]:
        return self.encoded_items[idx]


def dynamic_collate_fn(batch: List[Dict[str, Any]], pad_token_id: int = 1) -> Dict[str, torch.Tensor]:
    max_len = max(len(item["input_ids"]) for item in batch)
    input_ids, attention_mask, labels, weights = [], [], [], []
    for item in batch:
        pad_len = max_len - len(item["input_ids"])
        input_ids.append(item["input_ids"] + [pad_token_id] * pad_len)
        attention_mask.append(item["attention_mask"] + [0] * pad_len)
        labels.append(item["label"])
        weights.append(item["sample_weight"])

    return {
        "input_ids": torch.tensor(input_ids, dtype=torch.long),
        "attention_mask": torch.tensor(attention_mask, dtype=torch.long),
        "labels": torch.tensor(labels, dtype=torch.float32),
        "sample_weights": torch.tensor(weights, dtype=torch.float32),
    }


def sigmoid_np(logits: np.ndarray) -> np.ndarray:
    clipped = np.clip(np.asarray(logits, dtype=np.float64), -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def compute_ece(probs: np.ndarray, labels: np.ndarray, n_bins: int = 10) -> float:
    """Tính Expected Calibration Error (ECE) đo độ trung thực của xác suất dự đoán."""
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


def compute_nll_from_logits(logits: np.ndarray, labels: np.ndarray, temperature: float = 1.0) -> float:
    safe_t = max(float(temperature), 0.1)
    p = np.clip(sigmoid_np(np.asarray(logits, dtype=np.float64) / safe_t), 1e-7, 1.0 - 1e-7)
    y = np.asarray(labels, dtype=np.float64)
    return float(-np.mean(y * np.log(p) + (1.0 - y) * np.log(1.0 - p)))


def compute_metrics_from_logits(
    logits: np.ndarray,
    labels: np.ndarray,
    temperature: float = 1.0,
    threshold: float = 0.5,
    genres: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Tính toàn bộ chỉ số phân loại nhị phân, FPR/FNR, ECE và per-genre breakdown."""
    logits_arr = np.asarray(logits, dtype=np.float64)
    labels_int = np.asarray(labels, dtype=np.int64)
    n = len(labels_int)
    if n == 0:
        return {
            "count": 0,
            "loss": 0.0,
            "accuracy": 0.0,
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "auc": None,
            "fpr": None,
            "fnr": None,
            "ece": 0.0,
        }

    safe_t = max(float(temperature), 0.1)
    probs = sigmoid_np(logits_arr / safe_t)
    preds = (probs >= threshold).astype(np.int64)

    loss = compute_nll_from_logits(logits_arr, labels_int, temperature=safe_t)
    acc = float(accuracy_score(labels_int, preds))
    prec, rec, f1, _ = precision_recall_fscore_support(labels_int, preds, average="binary", zero_division=0)

    unique_classes = np.unique(labels_int)
    auc: Optional[float]
    if len(unique_classes) >= 2:
        try:
            auc = float(roc_auc_score(labels_int, probs))
        except Exception:
            auc = None
    else:
        auc = None

    human_mask = labels_int == 0
    ai_mask = labels_int == 1
    fpr = float(np.mean(preds[human_mask] == 1)) if np.any(human_mask) else None
    fnr = float(np.mean(preds[ai_mask] == 0)) if np.any(ai_mask) else None
    ece = compute_ece(probs, labels_int)

    tn, fp, fn, tp = confusion_matrix(labels_int, preds, labels=[0, 1]).ravel()

    result: Dict[str, Any] = {
        "count": int(n),
        "loss": float(loss),
        "accuracy": float(acc),
        "precision": float(prec),
        "recall": float(rec),
        "f1": float(f1),
        "auc": auc,
        "fpr": fpr,
        "fnr": fnr,
        "ece": float(ece),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }

    if genres is not None and len(genres) == n:
        per_genre: Dict[str, Any] = {}
        df_eval = pd.DataFrame(
            {
                "genre": genres,
                "label": labels_int,
                "pred": preds,
                "prob": probs,
            }
        )
        for g, grp in df_eval.groupby("genre"):
            g_acc = float((grp["label"] == grp["pred"]).mean())
            g_labels = grp["label"].to_numpy()
            g_preds = grp["pred"].to_numpy()
            lbl_counts = grp["label"].value_counts().to_dict()
            dominant_label = int(grp["label"].mode().iloc[0])
            per_genre[str(g)] = {
                "count": int(len(grp)),
                "true_label": dominant_label,
                "label_distribution": {str(int(k)): int(v) for k, v in lbl_counts.items()},
                "accuracy": round(g_acc, 4),
                "error_rate": round(1.0 - g_acc, 4),
                "mean_ai_prob": round(float(grp["prob"].mean()), 4),
                "fp_count": int(np.sum((g_labels == 0) & (g_preds == 1))),
                "fn_count": int(np.sum((g_labels == 1) & (g_preds == 0))),
            }
        result["per_genre_metrics"] = per_genre

    return result


def collect_logits(
    model: nn.Module,
    dataloader: DataLoader,
    device: torch.device,
    use_fp16: bool = False,
    amp_dtype: torch.dtype = torch.float16,
) -> Tuple[np.ndarray, np.ndarray]:
    """Chạy inference trả về (logits, labels) dạng numpy float64."""
    model.eval()
    all_logits: List[np.ndarray] = []
    all_labels: List[np.ndarray] = []

    with torch.inference_mode():
        for batch in dataloader:
            input_ids = batch["input_ids"].to(device, non_blocking=(device.type == "cuda"))
            attention_mask = batch["attention_mask"].to(device, non_blocking=(device.type == "cuda"))
            with torch.amp.autocast("cuda", enabled=use_fp16, dtype=amp_dtype):
                logits = model(input_ids=input_ids, attention_mask=attention_mask)
            all_logits.append(logits.float().cpu().numpy())
            all_labels.append(batch["labels"].numpy())

    return np.concatenate(all_logits).astype(np.float64), np.concatenate(all_labels).astype(np.float64)


def fit_temperature_scaling_from_logits(
    logits: np.ndarray,
    labels: np.ndarray,
    cf_mask: Optional[np.ndarray] = None,
    model_type: str = "phobert",
) -> Dict[str, Any]:
    """Hiệu chuẩn xác suất hậu kiểm Post-hoc Temperature Scaling tối ưu NLL trên Validation."""
    logits_arr = np.asarray(logits, dtype=np.float64)
    labels_arr = np.asarray(labels, dtype=np.float64)

    def _nll(temp: float) -> float:
        return compute_nll_from_logits(logits_arr, labels_arr, temperature=temp)

    nll_before = _nll(1.0)
    ece_before = compute_ece(sigmoid_np(logits_arr), labels_arr)

    opt = minimize_scalar(_nll, bounds=(0.5, 5.0), method="bounded")
    best_temp = float(opt.x)
    nll_after = _nll(best_temp)
    probs_after = sigmoid_np(logits_arr / best_temp)
    ece_after = compute_ece(probs_after, labels_arr)

    calib: Dict[str, Any] = {
        "model_type": model_type,
        "temperature": round(best_temp, 4),
        "val_nll_before": round(nll_before, 5),
        "val_nll_after": round(nll_after, 5),
        "val_ece_before": round(ece_before, 5),
        "val_ece_after": round(ece_after, 5),
    }

    if cf_mask is not None and len(cf_mask) == len(labels_arr):
        seen_mask = ~cf_mask
        if np.any(seen_mask):
            calib["val_seen_ece_after"] = round(compute_ece(probs_after[seen_mask], labels_arr[seen_mask]), 5)
        if np.any(cf_mask):
            calib["val_cf_ece_after"] = round(compute_ece(probs_after[cf_mask], labels_arr[cf_mask]), 5)

    return calib


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Huấn luyện thống nhất VI Dual-PLM v4 (PhoBERT base v2 / XLM-RoBERTa base)"
    )
    parser.add_argument(
        "--model_type",
        type=str,
        required=True,
        choices=["phobert", "xlmr", "xlm-roberta", "xlm-roberta-base", "phobert-base-v2"],
        help="Chọn backbone Tiếng Việt: 'phobert' (PyVi, 256) hoặc 'xlmr' (SentencePiece, 512)",
    )
    parser.add_argument("--pretrained_name", type=str, default=None, help="Override HuggingFace checkpoint name")
    parser.add_argument("--tokenizer_name", help="Đường dẫn tokenizer riêng nếu snapshot chỉ có trọng số và config")
    parser.add_argument("--train_file", type=str, default="data/vietnamese_v4_train.csv", help="File CSV huấn luyện v4")
    parser.add_argument("--val_file", type=str, default="data/vietnamese_v4_val_ext.csv", help="File CSV Validation mở rộng (Seen + CF)")
    parser.add_argument("--test_file", type=str, default="data/vietnamese_v3_test.csv", help="File CSV Test độc lập (2.250 mẫu)")
    parser.add_argument("--skip_test", action="store_true", help="Chỉ kiểm tra SHA-256 của Test, không chấm Test")
    parser.add_argument("--output_dir", type=str, default="output/v4_candidate", help="Thư mục lưu checkpoint & kết quả v4")
    parser.add_argument("--epochs", type=int, default=4, help="Số epoch huấn luyện")
    parser.add_argument("--batch_size", type=int, default=16, help="Micro batch size")
    parser.add_argument("--eval_batch_size", type=int, default=None, help="Batch size khi đánh giá (mặc định 2 * batch_size)")
    parser.add_argument(
        "--grad_accum",
        "--gradient_accumulation_steps",
        dest="grad_accum",
        type=int,
        default=1,
        help="Số bước tích lũy gradient",
    )
    parser.add_argument("--lr", type=float, default=2e-5, help="Learning rate đỉnh của AdamW")
    parser.add_argument("--weight_decay", type=float, default=0.01, help="Weight decay (no-decay cho bias & LayerNorm)")
    parser.add_argument("--warmup_ratio", type=float, default=0.1, help="Tỷ lệ bước warmup của Cosine LR Schedule")
    parser.add_argument("--max_length", type=int, default=None, help="Độ dài tối đa token (mặc định 256 cho phobert, 512 cho xlmr)")
    parser.add_argument("--dropout", type=float, default=0.3, help="Tỷ lệ dropout trên classification head")
    parser.add_argument("--label_smoothing", type=float, default=0.05, help="Label smoothing (0.0 - 0.15)")
    parser.add_argument("--max_grad_norm", type=float, default=1.0, help="Ngưỡng gradient clipping")
    parser.add_argument("--seed", type=int, default=42, help="Random seed cố định")
    parser.add_argument("--fp16", action="store_true", help="Bật Mixed Precision FP16 khi chạy trên CUDA GPU")
    parser.add_argument("--max_train_samples", type=int, default=None, help="Giới hạn mẫu train (debug/smoke test)")
    parser.add_argument("--max_val_samples", type=int, default=None, help="Giới hạn mẫu val (debug/smoke test)")
    parser.add_argument("--max_test_samples", type=int, default=None, help="Giới hạn mẫu test (debug/smoke test)")
    parser.add_argument("--train_last_layers", type=int, help="Chỉ tinh chỉnh N lớp encoder cuối và đầu phân loại")
    parser.add_argument(
        "--freeze_word_embeddings",
        action="store_true",
        help="Đóng băng bảng word_embeddings (tiết kiệm >2.5 GB VRAM cho XLM-RoBERTa trên GPU 4GB và chống overfitting từ hiếm)",
    )
    parser.add_argument(
        "--gradient_checkpointing",
        action="store_true",
        help="Bật gradient checkpointing trên backbone Transformer để giảm sâu activation VRAM",
    )
    parser.add_argument(
        "--no_init_pretrained",
        action="store_true",
        help="Chỉ khởi tạo kiến trúc từ config (phục vụ kiểm thử CPU nhanh, không dùng để train thật)",
    )
    return parser.parse_args()


def resolve_path(path_arg: str, base_dir: str) -> str:
    if os.path.isabs(path_arg) or os.path.exists(path_arg):
        return os.path.abspath(path_arg)
    return os.path.join(base_dir, path_arg)


def restrict_encoder_training(backbone: nn.Module, count: int) -> None:
    """Giữ nguyên cấu trúc state_dict cho suy luận, giảm lượng gradient và trạng thái AdamW."""
    layers = backbone.encoder.layer
    if not 1 <= count <= len(layers):
        raise ValueError(f"--train_last_layers phải nằm trong khoảng 1..{len(layers)}")
    backbone.requires_grad_(False)
    for layer in layers[-count:]:
        layer.requires_grad_(True)


def sha256_file(path: str) -> str:
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> None:
    args = parse_args()
    canonical_type = normalize_model_type(args.model_type)
    spec = MODEL_SPECS[canonical_type]

    pretrained_name = args.pretrained_name or spec["pretrained_name"]
    max_length = args.max_length or spec["default_max_length"]
    use_pyvi = bool(spec["use_pyvi"])
    grad_accum = max(1, int(args.grad_accum))
    eval_batch_size = args.eval_batch_size or max(args.batch_size * 2, 16)
    eps = max(0.0, min(0.15, float(args.label_smoothing)))

    set_seed(args.seed)

    base_dir = os.path.dirname(os.path.abspath(__file__))
    output_dir = args.output_dir if os.path.isabs(args.output_dir) else os.path.join(base_dir, args.output_dir)
    os.makedirs(output_dir, exist_ok=True)

    train_file = resolve_path(args.train_file, base_dir)
    val_file = resolve_path(args.val_file, base_dir)
    test_file = resolve_path(args.test_file, base_dir)
    tokenizer_name = args.tokenizer_name or pretrained_name
    if args.tokenizer_name and os.path.isdir(resolve_path(args.tokenizer_name, base_dir)):
        tokenizer_name = resolve_path(args.tokenizer_name, base_dir)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_fp16 = bool(args.fp16) and (device.type == "cuda")

    print("=" * 80)
    print(f"  HUẤN LUYỆN VI DUAL-PLM v4: {spec['display_name']}")
    print("=" * 80)
    print(f"[*] Backbone         : {pretrained_name} (model_type={canonical_type}, PyVi={use_pyvi})")
    print(f"[*] Thiết bị thực thi: {device} (FP16 AMP: {use_fp16})")
    if device.type == "cuda":
        print(f"[*] GPU              : {torch.cuda.get_device_name(0)}")
    print(
        f"[*] Siêu tham số     : Epochs={args.epochs}, Batch={args.batch_size}, GradAccum={grad_accum} "
        f"(EffBatch={args.batch_size * grad_accum}), LR={args.lr}, MaxLen={max_length}, LabelSmooth={eps}"
    )
    print(f"[*] Thư mục đầu ra   : {output_dir}")

    # 1. Nạp dữ liệu & kiểm tra chống rò rỉ Hold-Out (Qwen/Phi)
    print(f"[*] Đang đọc dữ liệu:\n    - Train: {train_file}\n    - Val  : {val_file}\n    - Test : {test_file}")
    df_train = pd.read_csv(train_file)
    df_val = pd.read_csv(val_file)
    assert_split_isolation(df_val, test_file, train=df_train)
    train_sha256, val_sha256 = sha256_file(train_file), sha256_file(val_file)

    if args.max_train_samples:
        df_train = df_train.iloc[: args.max_train_samples].reset_index(drop=True)
    if args.max_val_samples:
        df_val = df_val.iloc[: args.max_val_samples].reset_index(drop=True)

    val_cf_mask = get_counterfactual_mask(df_val)
    n_val_cf = int(val_cf_mask.sum())
    n_val_seen = int((~val_cf_mask).sum())
    has_val_cf = n_val_cf > 0 and n_val_seen > 0

    print(
        f"  [v] Train: {len(df_train):,} mẫu | Val: {len(df_val):,} mẫu "
        f"(Seen={n_val_seen:,}, Counterfactual={n_val_cf:,})"
    )

    # 2. Khởi tạo Tokenizer (ưu tiên cache cục bộ offline-first) & Pre-tokenize Datasets
    print(f"[*] Đang nạp Tokenizer: {tokenizer_name} ...")
    try:
        tokenizer = AutoTokenizer.from_pretrained(tokenizer_name, local_files_only=True)
        print("  [v] Đã nạp Tokenizer từ cache cục bộ (offline-first).")
    except Exception:
        tokenizer = AutoTokenizer.from_pretrained(tokenizer_name)
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 1

    train_ds = VietnameseV4Dataset(
        df_train, tokenizer, max_length=max_length, use_pyvi=use_pyvi, use_sample_weights=True, split_label="Train"
    )
    val_ds = VietnameseV4Dataset(
        df_val, tokenizer, max_length=max_length, use_pyvi=use_pyvi, use_sample_weights=False, split_label="Val"
    )
    print(f"  [*] Sample weight stats (Train): {train_ds.weight_stats}")

    collate = lambda b: dynamic_collate_fn(b, pad_token_id=pad_id)
    pin_mem = device.type == "cuda"
    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, collate_fn=collate, pin_memory=pin_mem)
    val_loader = DataLoader(val_ds, batch_size=eval_batch_size, shuffle=False, collate_fn=collate, pin_memory=pin_mem)

    # 3. Khởi tạo mô hình
    print(f"[*] Đang nạp backbone {canonical_type} ({pretrained_name})...")
    model = build_model(
        model_type=canonical_type,
        pretrained_name=pretrained_name,
        dropout_rate=args.dropout,
        init_pretrained=(not args.no_init_pretrained),
    )
    if args.freeze_word_embeddings:
        frozen_cnt = 0
        for name, param in model.named_parameters():
            if "embeddings.word_embeddings" in name:
                param.requires_grad = False
                frozen_cnt += param.numel()
        print(f"  [*] Đã đóng băng word_embeddings: {frozen_cnt:,} tham số (giảm mạnh VRAM AdamW).")
    backbone = getattr(model, canonical_type)
    if args.train_last_layers is not None:
        restrict_encoder_training(backbone, args.train_last_layers)
        print(f"  [*] Chỉ tinh chỉnh {args.train_last_layers} lớp cuối và đầu phân loại.")
    if args.gradient_checkpointing:
        backbone.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        print("  [*] Đã bật gradient_checkpointing trên backbone Transformer.")
    model.to(device)

    # 4. Optimizer (AdamW no-decay bias/LayerNorm, phân tách head_lr cho XLM-R ổn định hội tụ)
    no_decay = ["bias", "LayerNorm.weight", "LayerNorm.bias", "norm.weight", "norm.bias"]
    head_lr = min(2e-4, args.lr * 10.0) if canonical_type == "xlmr" else args.lr
    backbone_prefix = "xlmr." if canonical_type == "xlmr" else "phobert."
    optimizer_grouped_parameters = [
        {
            "params": [p for n, p in model.named_parameters() if p.requires_grad and n.startswith(backbone_prefix) and not any(nd in n for nd in no_decay)],
            "weight_decay": args.weight_decay,
            "lr": args.lr,
        },
        {
            "params": [p for n, p in model.named_parameters() if p.requires_grad and n.startswith(backbone_prefix) and any(nd in n for nd in no_decay)],
            "weight_decay": 0.0,
            "lr": args.lr,
        },
        {
            "params": [p for n, p in model.named_parameters() if p.requires_grad and not n.startswith(backbone_prefix) and not any(nd in n for nd in no_decay)],
            "weight_decay": args.weight_decay,
            "lr": head_lr,
        },
        {
            "params": [p for n, p in model.named_parameters() if p.requires_grad and not n.startswith(backbone_prefix) and any(nd in n for nd in no_decay)],
            "weight_decay": 0.0,
            "lr": head_lr,
        },
    ]
    optimizer_grouped_parameters = [g for g in optimizer_grouped_parameters if g["params"]]
    optimizer = torch.optim.AdamW(optimizer_grouped_parameters, lr=args.lr, foreach=False)
    print(f"  [*] Optimizer LR: backbone={args.lr:.2e}, head={head_lr:.2e}")

    steps_per_epoch = math.ceil(len(train_loader) / grad_accum)
    total_steps = max(1, steps_per_epoch * args.epochs)
    warmup_steps = int(total_steps * args.warmup_ratio)
    scheduler = get_cosine_schedule_with_warmup(
        optimizer, num_warmup_steps=warmup_steps, num_training_steps=total_steps
    )
    criterion_none = nn.BCEWithLogitsLoss(reduction="none")
    use_bf16 = use_fp16 and torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    amp_dtype = torch.bfloat16 if use_bf16 else torch.float16
    scaler = torch.amp.GradScaler("cuda", enabled=(use_fp16 and not use_bf16))
    if use_fp16:
        print(f"  [*] AMP Dtype: {'bfloat16 (Ampere native, zero overflow)' if use_bf16 else 'float16 + GradScaler'}")

    best_selection_score = -1.0
    best_epoch = -1
    best_val_logits = best_val_labels = None
    best_checkpoint_path = os.path.join(output_dir, spec["ckpt_name"])
    history: List[Dict[str, Any]] = []

    print("\n" + "=" * 80)
    print("  BẮT ĐẦU HUẤN LUYỆN (WEIGHTED BCE + LABEL SMOOTHING + DUAL-VAL SELECTION)")
    print("=" * 80)

    num_batches = len(train_loader)
    full_groups = num_batches // grad_accum
    remainder = num_batches % grad_accum

    for epoch in range(1, args.epochs + 1):
        model.train()
        epoch_loss = 0.0
        t_epoch_start = time.time()
        optimizer.zero_grad(set_to_none=True)

        for step, batch in enumerate(train_loader, 1):
            input_ids = batch["input_ids"].to(device, non_blocking=pin_mem)
            attention_mask = batch["attention_mask"].to(device, non_blocking=pin_mem)
            raw_labels = batch["labels"].to(device, non_blocking=pin_mem)
            sample_weights = batch["sample_weights"].to(device, non_blocking=pin_mem)
            smooth_labels = raw_labels * (1.0 - eps) + 0.5 * eps

            with torch.amp.autocast("cuda", dtype=amp_dtype, enabled=use_fp16):
                logits = model(input_ids=input_ids, attention_mask=attention_mask)
                per_sample_loss = criterion_none(logits, smooth_labels)
                raw_loss = (per_sample_loss * sample_weights).mean()

            # Xác định chính xác mẫu số cho nhóm tích lũy (kể cả phần dư cuối epoch)
            in_remainder_group = remainder > 0 and step > full_groups * grad_accum
            denom = remainder if in_remainder_group else grad_accum
            scaled_loss = raw_loss / float(denom)

            scaler.scale(scaled_loss).backward()
            epoch_loss += float(raw_loss.item())

            if (step % grad_accum == 0) or (step == num_batches):
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=args.max_grad_norm)
                scaler.step(optimizer)
                scaler.update()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)

            if step % 100 == 0 or step == num_batches:
                cur_lr = scheduler.get_last_lr()[0]
                print(
                    f"  [Epoch {epoch}/{args.epochs}] Step {step:>4}/{num_batches} | "
                    f"Loss: {raw_loss.item():.4f} | LR: {cur_lr:.2e}"
                )

        avg_train_loss = epoch_loss / max(num_batches, 1)
        epoch_time = time.time() - t_epoch_start

        # Đánh giá tách bạch val_seen & val_counterfactual trong 1 pass duy nhất
        val_logits, val_labels = collect_logits(model, val_loader, device, use_fp16=use_fp16, amp_dtype=amp_dtype)
        if not np.isfinite(val_logits).all():
            raise FloatingPointError("Logits Validation chứa NaN hoặc Inf, dừng trước khi ghi checkpoint.")
        val_all_m = compute_metrics_from_logits(val_logits, val_labels, temperature=1.0)
        val_seen_m = compute_metrics_from_logits(val_logits[~val_cf_mask], val_labels[~val_cf_mask], temperature=1.0)
        val_cf_m = (
            compute_metrics_from_logits(val_logits[val_cf_mask], val_labels[val_cf_mask], temperature=1.0)
            if has_val_cf
            else {"count": 0, "accuracy": 0.0, "precision": 0.0, "recall": 0.0, "f1": 0.0, "auc": None}
        )
        # Tính thêm ROC-AUC phân tách giữa Seen Human (y=0) và Counterfactual AI (y=1) để chọn checkpoint không bị lệch ngưỡng
        val_cf_vs_human_auc = None
        if has_val_cf:
            hum_seen_mask = (~val_cf_mask) & (val_labels == 0)
            cf_ai_mask = val_cf_mask & (val_labels == 1)
            if np.any(hum_seen_mask) and np.any(cf_ai_mask):
                comb_m = hum_seen_mask | cf_ai_mask
                try:
                    val_cf_vs_human_auc = float(roc_auc_score(val_labels[comb_m], val_logits[comb_m]))
                except Exception:
                    val_cf_vs_human_auc = None

        if has_val_cf and val_cf_vs_human_auc is not None and val_seen_m.get("auc") is not None:
            selection_score = 0.40 * float(val_seen_m["auc"]) + 0.60 * float(val_cf_vs_human_auc)
            selection_metric = "0.4*Seen_AUC + 0.6*CF_vs_Human_AUC"
        elif has_val_cf:
            selection_score = 0.5 * val_seen_m["f1"] + 0.5 * val_cf_m["f1"]
            selection_metric = "0.5*Seen_F1 + 0.5*CF_F1"
        elif val_seen_m.get("auc") is not None:
            selection_score = val_seen_m["auc"]
            selection_metric = "Seen_AUC"
        else:
            selection_score = val_seen_m["f1"]
            selection_metric = "Seen_F1"

        print(f"\n>> [EPOCH {epoch}/{args.epochs} KẾT QUẢ] ({epoch_time:.1f}s)")
        print(f"   Train Loss        : {avg_train_loss:.4f} | Val All Loss: {val_all_m['loss']:.4f}")
        seen_fpr_str = f"{val_seen_m['fpr']*100:.2f}%" if val_seen_m["fpr"] is not None else "N/A"
        seen_auc_str = f"{val_seen_m['auc']:.4f}" if val_seen_m["auc"] is not None else "N/A"
        print(
            f"   Val Seen (n={val_seen_m['count']:>4}) : Acc={val_seen_m['accuracy']*100:.2f}% | "
            f"F1={val_seen_m['f1']*100:.2f}% | FPR={seen_fpr_str} | AUC={seen_auc_str}"
        )
        if has_val_cf:
            cf_auc_str = f"{val_cf_vs_human_auc:.4f}" if val_cf_vs_human_auc is not None else "N/A"
            print(
                f"   Val CF   (n={val_cf_m['count']:>4}) : Acc={val_cf_m['accuracy']*100:.2f}% | "
                f"Rec={val_cf_m['recall']*100:.2f}% | F1={val_cf_m['f1']*100:.2f}% | AUC_vs_Human={cf_auc_str}"
            )
        print(f"   Selection Score   : {selection_score*100:.2f}% ({selection_metric})")

        history.append(
            {
                "epoch": epoch,
                "train_loss": round(avg_train_loss, 5),
                "val_all_loss": round(val_all_m["loss"], 5),
                "val_all_accuracy": round(val_all_m["accuracy"], 5),
                "val_all_f1": round(val_all_m["f1"], 5),
                "val_seen_accuracy": round(val_seen_m["accuracy"], 5),
                "val_seen_precision": round(val_seen_m["precision"], 5),
                "val_seen_recall": round(val_seen_m["recall"], 5),
                "val_seen_f1": round(val_seen_m["f1"], 5),
                "val_seen_fpr": round(val_seen_m["fpr"], 5) if val_seen_m["fpr"] is not None else None,
                "val_seen_auc": round(val_seen_m["auc"], 5) if val_seen_m["auc"] is not None else None,
                "val_cf_accuracy": round(val_cf_m["accuracy"], 5) if has_val_cf else None,
                "val_cf_recall": round(val_cf_m["recall"], 5) if has_val_cf else None,
                "val_cf_f1": round(val_cf_m["f1"], 5) if has_val_cf else None,
                "val_cf_vs_human_auc": val_cf_vs_human_auc,
                "selection_metric": selection_metric,
                "selection_score": round(selection_score, 5),
                "duration_sec": round(epoch_time, 2),
            }
        )

        if selection_score > best_selection_score:
            best_selection_score = selection_score
            best_epoch = epoch
            best_val_logits, best_val_labels = val_logits, val_labels
            torch.save(model.state_dict(), best_checkpoint_path)
            print(f"   [*] Checkpoint tối ưu mới (Epoch {epoch}) -> {best_checkpoint_path}")

        print("-" * 80)

    if best_val_logits is None or best_val_labels is None:
        raise RuntimeError("Không có checkpoint hợp lệ để hiệu chuẩn.")
    del optimizer, scheduler, scaler

    # 5. Lưu training log & tokenizer
    log_path = os.path.join(output_dir, spec["log_name"])
    pd.DataFrame(history).to_csv(log_path, index=False)
    print(f"[v] Đã lưu training log: {log_path}")

    tokenizer_dir = os.path.join(output_dir, spec["tokenizer_dir"])
    tokenizer.save_pretrained(tokenizer_dir)
    print(f"[v] Đã lưu Tokenizer: {tokenizer_dir}")

    # 6. Dùng đúng logits Validation ở epoch tốt nhất, tránh nạp thêm một bản model vào VRAM.
    print("\n" + "=" * 80)
    print("  TEMPERATURE SCALING TRÊN VALIDATION")
    print("=" * 80)

    calib = fit_temperature_scaling_from_logits(
        best_val_logits, best_val_labels, cf_mask=val_cf_mask, model_type=canonical_type
    )
    best_temp = float(calib["temperature"])
    print(f"  [*] Optimal Temperature T* = {best_temp:.4f}")
    print(f"      - Val NLL : {calib['val_nll_before']:.5f} -> {calib['val_nll_after']:.5f}")
    print(f"      - Val ECE : {calib['val_ece_before']:.5f} -> {calib['val_ece_after']:.5f}")

    temp_path = os.path.join(output_dir, spec["temp_name"])
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(calib, f, indent=2, ensure_ascii=False)
    print(f"  [v] Đã lưu Temperature Scaling: {temp_path}")

    # Đính kèm metadata & validation metrics sau hiệu chuẩn
    val_seen_cal = compute_metrics_from_logits(best_val_logits[~val_cf_mask], best_val_labels[~val_cf_mask], temperature=best_temp)
    val_cf_cal = (
        compute_metrics_from_logits(best_val_logits[val_cf_mask], best_val_labels[val_cf_mask], temperature=best_temp)
        if has_val_cf
        else None
    )

    val_report: Dict[str, Any] = {
        "model_type": canonical_type,
        "pretrained_name": pretrained_name,
        "train_sha256": train_sha256,
        "val_sha256": val_sha256,
        "training_args": vars(args),
        "selection_metric": history[best_epoch - 1]["selection_metric"],
        "max_length": max_length,
        "use_pyvi": use_pyvi,
        "best_epoch": best_epoch,
        "best_selection_score": round(best_selection_score, 5),
        "train_samples": len(df_train),
        "val_seen_samples": n_val_seen,
        "val_cf_samples": n_val_cf,
        "calibration": calib,
        "val_seen_metrics": val_seen_cal,
        "val_cf_metrics": val_cf_cal,
    }
    val_path = os.path.join(output_dir, spec["test_result_name"].replace("_test_", "_val_"))
    with open(val_path, "w", encoding="utf-8") as f:
        json.dump(val_report, f, indent=2, ensure_ascii=False)
    print(f"[v] Đã lưu báo cáo Validation: {val_path}")
    if args.skip_test:
        return

    # 7. Chỉ đánh giá Test sau khi cố định checkpoint và hiệu chuẩn.
    df_test = pd.read_csv(test_file)
    if args.max_test_samples:
        df_test = df_test.iloc[: args.max_test_samples].reset_index(drop=True)
    test_ds = VietnameseV4Dataset(
        df_test, tokenizer, max_length=max_length, use_pyvi=use_pyvi, use_sample_weights=False, split_label="Test"
    )
    test_loader = DataLoader(test_ds, batch_size=eval_batch_size, shuffle=False, collate_fn=collate, pin_memory=pin_mem)
    model.load_state_dict(torch.load(best_checkpoint_path, map_location="cpu", weights_only=True))
    test_logits, test_labels = collect_logits(model, test_loader, device, use_fp16=use_fp16, amp_dtype=amp_dtype)
    test_metrics = compute_metrics_from_logits(
        test_logits, test_labels, temperature=best_temp, threshold=0.5, genres=test_ds.genres
    )
    test_report = {**val_report, "test_samples": len(df_test), **test_metrics}

    fpr_str = f"{test_metrics['fpr']*100:.2f}%" if test_metrics["fpr"] is not None else "N/A"
    auc_str = f"{test_metrics['auc']:.4f}" if test_metrics["auc"] is not None else "N/A"
    print(f"\n  [TEST RESULTS — {os.path.basename(test_file)} (n={test_metrics['count']:,})]")
    print(f"  - Accuracy  : {test_metrics['accuracy']*100:.2f}%")
    print(f"  - Precision : {test_metrics['precision']*100:.2f}%")
    print(f"  - Recall    : {test_metrics['recall']*100:.2f}%")
    print(f"  - F1-Score  : {test_metrics['f1']*100:.2f}%")
    print(f"  - AUC-ROC   : {auc_str}")
    print(f"  - FPR       : {fpr_str} | ECE: {test_metrics['ece']:.5f}")

    if "per_genre_metrics" in test_metrics:
        print("\n  --- BREAKDOWN CHI TIẾT TỪNG THỂ LOẠI (PER-GENRE) ---")
        for g, st in sorted(test_metrics["per_genre_metrics"].items()):
            lbl_str = "Human" if st["true_label"] == 0 else "AI   "
            print(
                f"    • [{lbl_str}] {g:<26} (n={st['count']:>3}): "
                f"Acc={st['accuracy']*100:>6.2f}% | MeanProb={st['mean_ai_prob']*100:>5.1f}% | "
                f"FP={st['fp_count']:>2} FN={st['fn_count']:>2}"
            )

    test_result_path = os.path.join(output_dir, spec["test_result_name"])
    with open(test_result_path, "w", encoding="utf-8") as f:
        json.dump(test_report, f, indent=2, ensure_ascii=False)
    print(f"\n[v] Đã lưu báo cáo Test JSON: {test_result_path}")
    print("=" * 80)
    print(f"HOÀN TẤT HUẤN LUYỆN {canonical_type.upper()} v4! Checkpoint: {best_checkpoint_path}")
    print("=" * 80)


if __name__ == "__main__":
    main()
