"""
Pipeline Huấn Luyện Thống Nhất Thế Hệ v4 Cho Cả 3 Backbone Tiếng Anh (BERT, RoBERTa, Longformer)
Phục vụ Chiến dịch Nâng Cấp Độ Bền Vững Unseen LLM (VeriText AI v4).

Tính năng cốt lõi:
1. Dùng chung kiến trúc `models.py` (`build_model`) và cấu hình `dataset.py` (`MODEL_CONFIGS`, `LengthBucketedBatchSampler`).
2. Hàng rào chống rò rỉ dữ liệu (Zero-Leakage Guard theo `ml-unseen-gate.md`):
   - Tự động kiểm tra và chặn đứng ngay lập tức nếu phát hiện bất kỳ dòng dữ liệu nào thuộc họ hold-out `Qwen/*` hoặc `Phi-*`.
3. Weighted BCEWithLogitsLoss + Label Smoothing (0.05):
   - Đọc cột `sample_weight` từ `english_v3_train.csv` (mặc định 1.0 nếu vắng mặt).
   - Công thức: `smooth_y = y * (1 - eps) + 0.5 * eps`,
     `loss = (BCE(logits, smooth_y, reduction='none') * sample_weight).sum() / sample_weight.sum()`.
4. Tối ưu huấn luyện hiện đại:
   - Mixed Precision FP16 (`torch.amp.autocast("cuda")` + `GradScaler`).
   - AdamW có chọn lọc (no weight decay cho `bias` & `LayerNorm`).
   - Cosine Learning Rate Schedule with Warmup (`get_cosine_schedule_with_warmup`).
   - Gradient Clipping (`1.0`) và `gradient_accumulation_steps` (chuẩn cho Longformer 1024 với `bs=4, grad_accum=4`).
5. Chọn Checkpoint chống đánh đổi (`--val_ext_file`):
   - Khi tập Validation mở rộng có cột `aug_type` (Seen Val + Cross-Family Counterfactual Val),
     chọn `*_best.pt` theo điểm cân bằng `0.5 * val_seen_f1 + 0.5 * val_counterfactual_f1`
     để không bao giờ hy sinh tập gốc lấy tập đối chứng hay ngược lại.
6. Hậu kiểm tự động:
   - Post-hoc Temperature Scaling (`*_temperature.json`) tối ưu NLL & ECE trên Validation.
   - Đánh giá đầy đủ 100% trên `english_v2_test.csv` (1.200 mẫu, kèm breakdown theo `domain`)
     và `toefl_dataset.csv` (252 mẫu Zero-Shot), lưu ra `*_v4_test_results.json`.
"""

import argparse
import json
import math
import os
import random
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

_CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if _CURRENT_DIR not in sys.path:
    sys.path.insert(0, _CURRENT_DIR)

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from sklearn.metrics import accuracy_score, precision_recall_fscore_support, roc_auc_score
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset
from transformers import AutoTokenizer, PreTrainedTokenizerBase, get_cosine_schedule_with_warmup

from dataset import LengthBucketedBatchSampler, MODEL_CONFIGS
from models import build_model


# ==============================================================================
# 1. CẤU HÌNH MẶC ĐỊNH THEO BACKBONE & HÀNG RÀO CHỐNG RÒ RỈ (ZERO LEAKAGE)
# ==============================================================================

DEFAULT_HPARAMS: Dict[str, Dict[str, Any]] = {
    "bert": {
        "max_length": 512,
        "batch_size": 16,
        "gradient_accumulation_steps": 1,
        "lr": 2e-5,
        "length_bucketing": False,
        "log_interval": 100,
    },
    "roberta": {
        "max_length": 512,
        "batch_size": 16,
        "gradient_accumulation_steps": 1,
        "lr": 1.5e-5,
        "length_bucketing": False,
        "log_interval": 100,
    },
    "longformer": {
        "max_length": 1024,
        "batch_size": 4,
        "gradient_accumulation_steps": 4,
        "lr": 1.5e-5,
        "length_bucketing": True,
        "log_interval": 200,
    },
}

# Các nhãn `aug_type` đại diện cho dữ liệu gốc (Seen) so với dữ liệu đối chứng (Counterfactual)
SEEN_AUG_VALUES = {"", "none", "nan", "original", "orig", "seen", "base", "clean", "raw", "real"}

# Biểu thức chính quy phát hiện họ LLM Hold-Out cấm tuyệt đối trong Train/Val (Qwen/* & Phi-*)
_FORBIDDEN_HOLDOUT_RE = re.compile(r"(?:^|[^a-z0-9])(?:qwen|phi[\s_\-]?[234])", flags=re.IGNORECASE)
_METADATA_CHECK_COLS = (
    "source",
    "source_llm",
    "generator",
    "generator_model",
    "llm_family",
    "model",
    "aug_type",
    "prompt_style",
    "domain",
    "split_source",
)


def set_seed(seed: int = 42) -> None:
    """Cố định seed đảm bảo tái lập 100%."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False


def assert_no_holdout_leakage(df: pd.DataFrame, split_name: str) -> None:
    """
    Kiểm tra nghiêm ngặt theo `ml-unseen-gate.md`:
    Cấm tuyệt đối sự xuất hiện của các họ Hold-Out (Qwen/* hoặc Phi-*) trong tập Train/Val.
    """
    for col in _METADATA_CHECK_COLS:
        if col not in df.columns:
            continue
        series = df[col].fillna("").astype(str)
        bad_mask = series.str.contains(_FORBIDDEN_HOLDOUT_RE, regex=True)
        if bool(bad_mask.any()):
            bad_examples = series[bad_mask].unique()[:5].tolist()
            raise ValueError(
                f"[DATA LEAKAGE BLOCKED] Phát hiện {int(bad_mask.sum())} dòng thuộc họ Hold-Out "
                f"Qwen/Phi trong tập {split_name} (cột '{col}'): {bad_examples}. "
                "Vi phạm quy tắc thép ml-unseen-gate.md — hủy huấn luyện ngay lập tức!"
            )


def resolve_path(custom_path: Optional[str], data_dir: str, default_name: str) -> str:
    """Phân giải đường dẫn file CSV linh hoạt theo thư mục hiện hành hoặc backend/data."""
    if not custom_path:
        return os.path.join(data_dir, default_name)
    if os.path.isabs(custom_path) or os.path.exists(custom_path):
        return custom_path
    candidate = os.path.join(data_dir, custom_path)
    if os.path.exists(candidate):
        return candidate
    return custom_path


def load_tokenizer_offline_first(pretrained_name: str) -> PreTrainedTokenizerBase:
    """Ưu tiên nạp tokenizer từ cache cục bộ trước khi tải từ Hugging Face Hub."""
    try:
        return AutoTokenizer.from_pretrained(pretrained_name, local_files_only=True)
    except Exception:
        return AutoTokenizer.from_pretrained(pretrained_name)


# ==============================================================================
# 2. DATASET CÓ TRỌNG SỐ MẪU & DYNAMIC PADDING COLLATOR
# ==============================================================================

class WeightedTextDetectionDataset(Dataset):
    """
    Dataset mở rộng hỗ trợ `sample_weight`, `aug_type`, `domain` tương thích 100% với
    `MODEL_CONFIGS` và `LengthBucketedBatchSampler` của `dataset.py`.
    """

    def __init__(
        self,
        df: pd.DataFrame,
        tokenizer: PreTrainedTokenizerBase,
        max_length: int = 512,
        model_type: str = "bert",
        text_column: str = "text",
        label_column: str = "label",
    ):
        self.model_type = model_type.lower().strip()
        if self.model_type not in MODEL_CONFIGS:
            raise ValueError(f"Không hỗ trợ model_type='{model_type}'. Chọn trong: {list(MODEL_CONFIGS.keys())}")
        self.config = MODEL_CONFIGS[self.model_type]
        self.tokenizer = tokenizer
        self.max_length = int(max_length)

        self.texts: List[str] = [str(t) if pd.notna(t) else "" for t in df[text_column].tolist()]
        self.labels: List[float] = [float(y) for y in df[label_column].tolist()]

        # Đọc cột `sample_weight` (mặc định 1.0 nếu không có hoặc giá trị NaN/<=0)
        if "sample_weight" in df.columns:
            raw_w = pd.to_numeric(df["sample_weight"], errors="coerce").fillna(1.0).to_numpy(dtype=np.float64)
            raw_w = np.where(np.isfinite(raw_w) & (raw_w > 0.0), raw_w, 1.0)
            self.sample_weights: List[float] = raw_w.astype(np.float32).tolist()
            self.has_custom_weights = True
        else:
            self.sample_weights = [1.0] * len(self.texts)
            self.has_custom_weights = False

        if "aug_type" in df.columns:
            self.aug_types: List[str] = [
                str(a).strip().lower() if pd.notna(a) else "original" for a in df["aug_type"].tolist()
            ]
            self.has_aug_type = True
        else:
            self.aug_types = ["original"] * len(self.texts)
            self.has_aug_type = False

        if "domain" in df.columns:
            self.domains: List[str] = [
                str(d).strip() if pd.notna(d) else "unknown" for d in df["domain"].tolist()
            ]
        else:
            self.domains = ["unknown"] * len(self.texts)

    def __len__(self) -> int:
        return len(self.texts)

    def __getitem__(self, idx: int) -> Dict[str, torch.Tensor]:
        text = self.texts[idx]
        encoding = self.tokenizer(
            text,
            truncation=True,
            max_length=self.max_length,
            padding=False,
            return_tensors=None,
            return_token_type_ids=self.config["needs_token_type_ids"],
            add_special_tokens=True,
        )

        input_ids = torch.tensor(encoding["input_ids"], dtype=torch.long)
        attention_mask = torch.tensor(encoding["attention_mask"], dtype=torch.long)

        item: Dict[str, torch.Tensor] = {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
            "labels": torch.tensor(self.labels[idx], dtype=torch.float32),
            "sample_weights": torch.tensor(self.sample_weights[idx], dtype=torch.float32),
        }

        if self.config["needs_token_type_ids"] and "token_type_ids" in encoding:
            item["token_type_ids"] = torch.tensor(encoding["token_type_ids"], dtype=torch.long)

        if self.config["needs_global_attention"]:
            global_attention_mask = torch.zeros_like(input_ids)
            if len(global_attention_mask) > 0:
                global_attention_mask[0] = 1
            item["global_attention_mask"] = global_attention_mask

        return item


class WeightedDynamicPaddingCollator:
    """Dynamic Padding Collator (đệm bội số 8 tối ưu Tensor Core) kèm `sample_weights`."""

    def __init__(self, tokenizer: PreTrainedTokenizerBase, pad_to_multiple_of: Optional[int] = 8):
        self.pad_token_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 0
        self.pad_to_multiple_of = pad_to_multiple_of

    def __call__(self, batch: List[Dict[str, torch.Tensor]]) -> Dict[str, torch.Tensor]:
        max_len = max(len(item["input_ids"]) for item in batch)
        if self.pad_to_multiple_of is not None and self.pad_to_multiple_of > 0:
            max_len = ((max_len + self.pad_to_multiple_of - 1) // self.pad_to_multiple_of) * self.pad_to_multiple_of

        batch_input_ids: List[torch.Tensor] = []
        batch_attention_mask: List[torch.Tensor] = []
        batch_token_type_ids: List[torch.Tensor] = []
        batch_global_attention: List[torch.Tensor] = []
        batch_labels: List[torch.Tensor] = []
        batch_weights: List[torch.Tensor] = []

        has_token_types = "token_type_ids" in batch[0]
        has_global_attn = "global_attention_mask" in batch[0]

        for item in batch:
            input_id = item["input_ids"]
            attn_mask = item["attention_mask"]
            pad_len = max_len - len(input_id)

            if pad_len > 0:
                padded_input_id = torch.cat([input_id, torch.full((pad_len,), self.pad_token_id, dtype=torch.long)])
                padded_attn_mask = torch.cat([attn_mask, torch.zeros((pad_len,), dtype=torch.long)])
            else:
                padded_input_id = input_id[:max_len]
                padded_attn_mask = attn_mask[:max_len]

            batch_input_ids.append(padded_input_id)
            batch_attention_mask.append(padded_attn_mask)
            batch_labels.append(item["labels"])
            batch_weights.append(item["sample_weights"])

            if has_token_types:
                token_type = item["token_type_ids"]
                padded_type = (
                    torch.cat([token_type, torch.zeros((pad_len,), dtype=torch.long)])
                    if pad_len > 0
                    else token_type[:max_len]
                )
                batch_token_type_ids.append(padded_type)

            if has_global_attn:
                global_attn = item["global_attention_mask"]
                padded_global = (
                    torch.cat([global_attn, torch.zeros((pad_len,), dtype=torch.long)])
                    if pad_len > 0
                    else global_attn[:max_len]
                )
                batch_global_attention.append(padded_global)

        result: Dict[str, torch.Tensor] = {
            "input_ids": torch.stack(batch_input_ids),
            "attention_mask": torch.stack(batch_attention_mask),
            "labels": torch.stack(batch_labels),
            "sample_weights": torch.stack(batch_weights),
        }
        if has_token_types:
            result["token_type_ids"] = torch.stack(batch_token_type_ids)
        if has_global_attn:
            result["global_attention_mask"] = torch.stack(batch_global_attention)
        return result


# ==============================================================================
# 3. HÀM MẤT MÁT, HIỆU CHUẨN TEMPERATURE SCALING & ĐÁNH GIÁ TOÀN DIỆN
# ==============================================================================

def compute_weighted_smoothed_bce(
    logits: torch.Tensor,
    labels: torch.Tensor,
    sample_weights: torch.Tensor,
    label_smoothing: float = 0.05,
) -> torch.Tensor:
    """
    Weighted BCEWithLogitsLoss kết hợp Label Smoothing (eps = 0.05):
      smooth_y = y * (1 - eps) + 0.5 * eps
      loss = (BCE(logits, smooth_y, reduction='none') * sample_weight).sum() / sample_weight.sum()
    """
    eps = max(0.0, min(0.20, float(label_smoothing)))
    logits_f = logits.float()
    labels_f = labels.float()
    smooth_y = labels_f * (1.0 - eps) + 0.5 * eps
    weights_f = sample_weights.float().clamp(min=1e-4)
    per_sample_loss = F.binary_cross_entropy_with_logits(logits_f, smooth_y, reduction="none")
    return (per_sample_loss * weights_f).sum() / weights_f.sum().clamp(min=1e-6)


def compute_ece(probs: np.ndarray, labels: np.ndarray, n_bins: int = 10) -> float:
    """Tính Expected Calibration Error (ECE)."""
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    n = len(probs)
    if n == 0:
        return 0.0
    ece = 0.0
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (probs >= lo) & (probs <= hi if i == n_bins - 1 else probs < hi)
        if np.any(mask):
            acc_bin = float(np.mean((probs[mask] >= 0.5) == labels[mask]))
            conf_bin = float(np.mean(np.where(probs[mask] >= 0.5, probs[mask], 1.0 - probs[mask])))
            ece += (float(np.sum(mask)) / n) * abs(acc_bin - conf_bin)
    return float(ece)


def apply_temperature(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    """Chuyển raw logits sang xác suất đã hiệu chuẩn Temperature Scaling."""
    safe_t = max(float(temperature), 0.1)
    scaled = np.clip(np.asarray(logits, dtype=np.float64) / safe_t, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-scaled))


def fit_temperature_from_logits(logits: np.ndarray, labels: np.ndarray) -> Dict[str, float]:
    """Tìm nhiệt độ hiệu chuẩn T* tối thiểu hóa Validation NLL."""
    logits_f = np.asarray(logits, dtype=np.float64)
    labels_f = np.asarray(labels, dtype=np.float64)

    def _nll(temp: float) -> float:
        p = apply_temperature(logits_f, temp)
        p = np.clip(p, 1e-7, 1.0 - 1e-7)
        return float(-np.mean(labels_f * np.log(p) + (1.0 - labels_f) * np.log(1.0 - p)))

    nll_before = _nll(1.0)
    ece_before = compute_ece(apply_temperature(logits_f, 1.0), labels_f)

    opt = minimize_scalar(_nll, bounds=(0.5, 5.0), method="bounded")
    best_t = float(opt.x)
    nll_after = _nll(best_t)
    ece_after = compute_ece(apply_temperature(logits_f, best_t), labels_f)

    return {
        "temperature": round(best_t, 4),
        "val_nll_before": round(nll_before, 5),
        "val_nll_after": round(nll_after, 5),
        "val_ece_before": round(ece_before, 5),
        "val_ece_after": round(ece_after, 5),
    }


def compute_binary_metrics(
    labels: np.ndarray,
    probs: np.ndarray,
    logits: Optional[np.ndarray] = None,
    threshold: float = 0.5,
) -> Dict[str, float]:
    """Tính đầy đủ Accuracy, Precision, Recall, F1, AUC-ROC, FPR và NLL Loss."""
    y_true = np.asarray(labels, dtype=int)
    p = np.asarray(probs, dtype=np.float64)
    y_pred = (p >= threshold).astype(int)

    acc = float(accuracy_score(y_true, y_pred)) if len(y_true) > 0 else 0.0
    prec, rec, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="binary", zero_division=0
    )
    try:
        auc = float(roc_auc_score(y_true, p)) if len(np.unique(y_true)) >= 2 else 0.5
    except Exception:
        auc = 0.5

    human_mask = y_true == 0
    if np.any(human_mask):
        fpr = float(np.mean(y_pred[human_mask] == 1))
    else:
        fpr = 0.0

    p_clip = np.clip(p, 1e-7, 1.0 - 1e-7)
    nll = float(-np.mean(y_true * np.log(p_clip) + (1.0 - y_true) * np.log(1.0 - p_clip))) if len(y_true) > 0 else 0.0

    return {
        "n_samples": int(len(y_true)),
        "loss": nll,
        "accuracy": acc,
        "precision": float(prec),
        "recall": float(rec),
        "f1": float(f1),
        "auc": auc,
        "fpr": fpr,
        "threshold": float(threshold),
    }


def forward_batch(model: nn.Module, batch: Dict[str, torch.Tensor], device: torch.device) -> torch.Tensor:
    """Chạy forward chung cho cả 3 kiến trúc BERT / RoBERTa / Longformer."""
    kwargs: Dict[str, Any] = {
        "input_ids": batch["input_ids"].to(device, non_blocking=(device.type == "cuda")),
        "attention_mask": batch["attention_mask"].to(device, non_blocking=(device.type == "cuda")),
    }
    if "token_type_ids" in batch:
        kwargs["token_type_ids"] = batch["token_type_ids"].to(device, non_blocking=(device.type == "cuda"))
    if "global_attention_mask" in batch:
        kwargs["global_attention_mask"] = batch["global_attention_mask"].to(device, non_blocking=(device.type == "cuda"))
    return model(**kwargs)


@torch.inference_mode()
def collect_logits_and_labels(
    model: nn.Module,
    dataloader: DataLoader,
    device: torch.device,
    use_fp16: bool = False,
    max_batches: Optional[int] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """Thu thập toàn bộ raw logits và nhãn thực tế trên 1 DataLoader."""
    model.eval()
    all_logits: List[np.ndarray] = []
    all_labels: List[np.ndarray] = []

    for step, batch in enumerate(dataloader, 1):
        if max_batches is not None and step > max_batches:
            break
        with torch.amp.autocast("cuda", enabled=use_fp16):
            logits = forward_batch(model, batch, device)
        all_logits.append(logits.float().cpu().numpy().reshape(-1))
        all_labels.append(batch["labels"].numpy().reshape(-1))

    if not all_logits:
        return np.zeros((0,), dtype=np.float64), np.zeros((0,), dtype=np.int64)

    return np.concatenate(all_logits).astype(np.float64), np.concatenate(all_labels).astype(np.int64)


def evaluate_validation_extended(
    model: nn.Module,
    val_loader: DataLoader,
    val_dataset: WeightedTextDetectionDataset,
    device: torch.device,
    use_fp16: bool = False,
    temperature: float = 1.0,
    max_batches: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Đánh giá Validation mở rộng (Seen Val + Cross-Family Counterfactual Val):
    - Nếu có cột `aug_type` với cả 2 nhóm Seen và Counterfactual:
      `selection_score = 0.5 * val_seen_f1 + 0.5 * val_counterfactual_f1`
    - Nếu không có cột `aug_type`:
      `selection_score = val_overall_f1`
    """
    logits, labels = collect_logits_and_labels(
        model=model,
        dataloader=val_loader,
        device=device,
        use_fp16=use_fp16,
        max_batches=max_batches,
    )
    probs = apply_temperature(logits, temperature=temperature)
    overall = compute_binary_metrics(labels, probs, logits=logits)

    n_eval = len(labels)
    aug_slice = val_dataset.aug_types[:n_eval]
    seen_mask = np.array([a in SEEN_AUG_VALUES for a in aug_slice], dtype=bool)
    cf_mask = ~seen_mask

    has_both_groups = bool(val_dataset.has_aug_type and np.any(seen_mask) and np.any(cf_mask))
    result: Dict[str, Any] = {
        "overall": overall,
        "has_counterfactual_split": has_both_groups,
        "val_seen_f1": overall["f1"],
        "val_counterfactual_f1": overall["f1"],
        "val_seen_metrics": None,
        "val_counterfactual_metrics": None,
        "selection_score": overall["f1"],
        "raw_logits": logits,
        "raw_labels": labels,
    }

    if has_both_groups:
        seen_metrics = compute_binary_metrics(labels[seen_mask], probs[seen_mask])
        cf_metrics = compute_binary_metrics(labels[cf_mask], probs[cf_mask])
        result["val_seen_metrics"] = seen_metrics
        result["val_counterfactual_metrics"] = cf_metrics
        result["val_seen_f1"] = seen_metrics["f1"]
        result["val_counterfactual_f1"] = cf_metrics["f1"]
        result["selection_score"] = 0.5 * seen_metrics["f1"] + 0.5 * cf_metrics["f1"]

    return result


def evaluate_test_split(
    model: nn.Module,
    test_loader: DataLoader,
    test_dataset: WeightedTextDetectionDataset,
    device: torch.device,
    use_fp16: bool = False,
    temperature: float = 1.0,
    max_batches: Optional[int] = None,
) -> Dict[str, Any]:
    """Đánh giá đầy đủ tập Test (overall + per-domain breakdown nếu có cột `domain`)."""
    logits, labels = collect_logits_and_labels(
        model=model,
        dataloader=test_loader,
        device=device,
        use_fp16=use_fp16,
        max_batches=max_batches,
    )
    probs = apply_temperature(logits, temperature=temperature)
    overall = compute_binary_metrics(labels, probs, logits=logits)
    overall["ece"] = compute_ece(probs, labels.astype(np.float64))

    n_eval = len(labels)
    domains = test_dataset.domains[:n_eval]
    unique_domains = sorted(set(domains))
    per_domain: Dict[str, Dict[str, float]] = {}
    if len(unique_domains) > 1 or (len(unique_domains) == 1 and unique_domains[0] != "unknown"):
        dom_arr = np.array(domains)
        for dom in unique_domains:
            mask = dom_arr == dom
            if np.any(mask):
                per_domain[dom] = compute_binary_metrics(labels[mask], probs[mask])

    return {
        "overall": overall,
        "per_domain": per_domain,
    }


# ==============================================================================
# 4. QUY TRÌNH HUẤN LUYỆN CHÍNH
# ==============================================================================

def train_en_v4(args: argparse.Namespace) -> None:
    model_type = args.model_type.lower().strip()
    if model_type not in MODEL_CONFIGS:
        raise ValueError(f"model_type='{model_type}' không hợp lệ. Chọn trong: {list(MODEL_CONFIGS.keys())}")

    defaults = DEFAULT_HPARAMS[model_type]
    max_length = args.max_length if args.max_length is not None else defaults["max_length"]
    batch_size = args.batch_size if args.batch_size is not None else defaults["batch_size"]
    grad_accum = (
        args.gradient_accumulation_steps
        if args.gradient_accumulation_steps is not None
        else defaults["gradient_accumulation_steps"]
    )
    lr = args.lr if args.lr is not None else defaults["lr"]
    length_bucketing = bool(args.length_bucketing or (defaults["length_bucketing"] and not args.no_length_bucketing))
    log_interval = args.log_interval if args.log_interval is not None else defaults["log_interval"]

    pretrained_name = MODEL_CONFIGS[model_type]["pretrained_name"]

    print("=" * 80)
    print(f"  VERITEXT AI v4 — HUẤN LUYỆN THỐNG NHẤT BACKBONE EN: {model_type.upper()} ({pretrained_name})")
    print("=" * 80)

    set_seed(args.seed)
    os.makedirs(args.output_dir, exist_ok=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_fp16 = bool(args.fp16 and not args.no_fp16 and device.type == "cuda")

    print(f"[*] Thiết bị thực thi    : {device}")
    if device.type == "cuda":
        print(f"    - GPU                : {torch.cuda.get_device_name(0)}")
        print(f"    - VRAM               : {torch.cuda.get_device_properties(0).total_memory / (1024**3):.2f} GB")
        print(f"    - Mixed Precision    : {use_fp16} (FP16)")

    # 1. Phân giải đường dẫn dữ liệu
    train_csv = resolve_path(args.train_file, args.data_dir, "english_v3_train.csv")
    val_csv = resolve_path(args.val_ext_file or args.val_file, args.data_dir, "english_v3_val_ext.csv")
    if not os.path.exists(val_csv) and not args.val_ext_file and not args.val_file:
        val_csv = resolve_path(None, args.data_dir, "english_v2_val.csv")
    test_csv = resolve_path(args.test_file, args.data_dir, "english_v2_test.csv")
    toefl_csv = resolve_path(args.toefl_file, args.data_dir, "toefl_dataset.csv")

    for path, name in [(train_csv, "Train"), (val_csv, "Val Ext"), (test_csv, "Test")]:
        if not os.path.exists(path):
            raise FileNotFoundError(f"Không tìm thấy tập {name}: {path}")

    print(f"\n[*] Đang nạp dữ liệu:")
    print(f"    - Train   : {train_csv}")
    print(f"    - Val Ext : {val_csv}")
    print(f"    - Test    : {test_csv}")
    print(f"    - TOEFL   : {toefl_csv} ({'sẵn sàng' if os.path.exists(toefl_csv) else 'bỏ qua - không có file'})")

    df_train = pd.read_csv(train_csv)
    df_val = pd.read_csv(val_csv)
    df_test = pd.read_csv(test_csv)

    # Kiểm định Zero-Leakage bắt buộc trước khi đụng vào GPU
    assert_no_holdout_leakage(df_train, "Train")
    assert_no_holdout_leakage(df_val, "Val Ext")
    print("  [v] Kiểm định Zero-Leakage (ml-unseen-gate.md): PASS 100% (0 mẫu Qwen/Phi).")

    # 2. Khởi tạo Tokenizer, Datasets & DataLoaders
    tokenizer = load_tokenizer_offline_first(pretrained_name)
    train_ds = WeightedTextDetectionDataset(df_train, tokenizer=tokenizer, max_length=max_length, model_type=model_type)
    val_ds = WeightedTextDetectionDataset(df_val, tokenizer=tokenizer, max_length=max_length, model_type=model_type)
    test_ds = WeightedTextDetectionDataset(df_test, tokenizer=tokenizer, max_length=max_length, model_type=model_type)

    collator = WeightedDynamicPaddingCollator(tokenizer=tokenizer, pad_to_multiple_of=8)
    pin_mem = device.type == "cuda"

    if length_bucketing:
        train_sampler = LengthBucketedBatchSampler(train_ds.texts, batch_size=batch_size, seed=args.seed)
        train_loader = DataLoader(
            train_ds,
            batch_sampler=train_sampler,
            collate_fn=collator,
            num_workers=args.num_workers,
            pin_memory=pin_mem,
        )
    else:
        train_loader = DataLoader(
            train_ds,
            batch_size=batch_size,
            shuffle=True,
            collate_fn=collator,
            num_workers=args.num_workers,
            pin_memory=pin_mem,
        )

    eval_bs = batch_size if model_type == "longformer" else max(batch_size, 16)
    val_loader = DataLoader(val_ds, batch_size=eval_bs, shuffle=False, collate_fn=collator, num_workers=args.num_workers, pin_memory=pin_mem)
    test_loader = DataLoader(test_ds, batch_size=eval_bs, shuffle=False, collate_fn=collator, num_workers=args.num_workers, pin_memory=pin_mem)

    print(f"  [v] Train: {len(train_ds):,} mẫu ({len(train_loader)} batches) | custom sample_weight={train_ds.has_custom_weights}")
    if train_ds.has_custom_weights:
        w_arr = np.asarray(train_ds.sample_weights, dtype=np.float64)
        print(f"      -> sample_weight stats: min={w_arr.min():.2f}, mean={w_arr.mean():.2f}, max={w_arr.max():.2f}")
    print(f"  [v] Val  : {len(val_ds):,} mẫu ({len(val_loader)} batches) | has_aug_type={val_ds.has_aug_type}")
    print(f"  [v] Test : {len(test_ds):,} mẫu ({len(test_loader)} batches)")

    # 3. Khởi tạo Mô hình (dùng chung build_model từ models.py)
    print(f"\n[*] Đang khởi tạo {model_type.upper()} từ models.build_model()...")
    model = build_model(model_type=model_type, dropout_rate=args.dropout_rate, init_pretrained=True)
    if getattr(args, "freeze_word_embeddings", False):
        frozen_cnt = 0
        for n, p in model.named_parameters():
            if "embeddings.word_embeddings" in n:
                p.requires_grad = False
                frozen_cnt += p.numel()
        print(f"  [*] Đã đóng băng word_embeddings: {frozen_cnt:,} tham số.")
    if getattr(args, "gradient_checkpointing", False):
        backbone = getattr(model, model_type, None)
        if backbone is not None and hasattr(backbone, "gradient_checkpointing_enable"):
            backbone.gradient_checkpointing_enable()
            if hasattr(backbone, "enable_input_require_grads"):
                backbone.enable_input_require_grads()
            print(f"  [*] Đã bật gradient_checkpointing + enable_input_require_grads() cho {model_type}.")
    model.to(device)
    total_params = sum(p.numel() for p in model.parameters())
    print(f"  [v] Tổng số tham số: {total_params:,}")

    # 4. AdamW (no decay cho bias & LayerNorm) + Cosine LR Schedule with Warmup
    no_decay = ["bias", "LayerNorm.weight", "layer_norm.weight", "LayerNorm.bias", "layer_norm.bias"]
    optimizer_grouped_parameters = [
        {
            "params": [p for n, p in model.named_parameters() if p.requires_grad and not any(nd in n for nd in no_decay)],
            "weight_decay": args.weight_decay,
        },
        {
            "params": [p for n, p in model.named_parameters() if p.requires_grad and any(nd in n for nd in no_decay)],
            "weight_decay": 0.0,
        },
    ]
    optimizer = torch.optim.AdamW(optimizer_grouped_parameters, lr=lr, eps=1e-8)

    steps_per_epoch = math.ceil(len(train_loader) / max(1, grad_accum))
    num_training_steps = max(1, steps_per_epoch * args.epochs)
    num_warmup_steps = int(num_training_steps * args.warmup_ratio)
    scheduler = get_cosine_schedule_with_warmup(
        optimizer,
        num_warmup_steps=num_warmup_steps,
        num_training_steps=num_training_steps,
    )
    scaler = torch.amp.GradScaler("cuda", enabled=use_fp16)

    print(f"\n[*] Cấu hình Huấn luyện v4 ({model_type.upper()}):")
    print(f"    - Epochs                    : {args.epochs}")
    print(f"    - Micro Batch Size          : {batch_size} | Grad Accum: {grad_accum} -> Effective BS: {batch_size * grad_accum}")
    print(f"    - Max Length                : {max_length} | Length Bucketing: {length_bucketing}")
    print(f"    - Learning Rate (Cosine)    : {lr:.2e} (Warmup: {num_warmup_steps}/{num_training_steps} steps)")
    print(f"    - Weight Decay / Label Smth : {args.weight_decay} / {args.label_smoothing}")
    print(f"    - Max Grad Norm             : {args.max_grad_norm}")
    print(f"    - Output Dir                : {args.output_dir}")

    # 5. Vòng lặp Huấn luyện (Training Loop)
    best_selection_score = -1.0
    best_epoch = 0
    history: List[Dict[str, Any]] = []
    best_checkpoint_path = os.path.join(args.output_dir, f"{model_type}_best.pt")

    t_total_start = time.time()
    max_dry_train_steps = 4 if args.dry_run else None
    max_dry_eval_steps = 4 if args.dry_run else None

    for epoch in range(1, args.epochs + 1):
        t_ep = time.time()
        model.train()
        optimizer.zero_grad(set_to_none=True)

        running_loss_sum = 0.0
        running_weight_sum = 0.0
        accum_count = 0

        print(f"\n>>> Epoch {epoch}/{args.epochs} [{model_type.upper()}]")
        print("-" * 65)

        total_batches = len(train_loader)
        for step, batch in enumerate(train_loader, 1):
            if max_dry_train_steps is not None and step > max_dry_train_steps:
                print(f"  [*] Dry Run: Dừng sớm sau {max_dry_train_steps} batches.")
                break

            labels = batch["labels"].to(device, non_blocking=pin_mem)
            sample_weights = batch["sample_weights"].to(device, non_blocking=pin_mem)

            with torch.amp.autocast("cuda", enabled=use_fp16):
                logits = forward_batch(model, batch, device)
                loss = compute_weighted_smoothed_bce(
                    logits=logits,
                    labels=labels,
                    sample_weights=sample_weights,
                    label_smoothing=args.label_smoothing,
                )
                loss_scaled = loss / max(1, grad_accum)

            scaler.scale(loss_scaled).backward()
            accum_count += 1

            w_sum = float(sample_weights.sum().item())
            running_loss_sum += float(loss.item()) * w_sum
            running_weight_sum += w_sum

            is_last_step = (step == total_batches) or (max_dry_train_steps is not None and step == max_dry_train_steps)
            if (accum_count >= grad_accum) or is_last_step:
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=args.max_grad_norm)
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)
                scheduler.step()
                accum_count = 0

            if step % log_interval == 0 or is_last_step:
                cur_lr = scheduler.get_last_lr()[0]
                elapsed = time.time() - t_ep
                print(
                    f"  Batch [{step:>4}/{total_batches}] | "
                    f"WeightedLoss: {loss.item():.4f} | LR: {cur_lr:.2e} | {elapsed:.1f}s"
                )

        avg_train_loss = running_loss_sum / max(running_weight_sum, 1e-6)
        ep_sec = time.time() - t_ep

        # Đánh giá trên tập Validation mở rộng
        print(f"\n[*] Đánh giá Validation mở rộng — Epoch {epoch}...")
        val_eval = evaluate_validation_extended(
            model=model,
            val_loader=val_loader,
            val_dataset=val_ds,
            device=device,
            use_fp16=use_fp16,
            temperature=1.0,
            max_batches=max_dry_eval_steps,
        )
        ov = val_eval["overall"]
        sel_score = float(val_eval["selection_score"])

        print(f"  + Train Weighted Loss  : {avg_train_loss:.4f}")
        print(f"  + Val Overall Loss     : {ov['loss']:.4f} | Acc: {ov['accuracy']*100:.2f}% | F1: {ov['f1']*100:.2f}% | AUC: {ov['auc']*100:.2f}% | FPR: {ov['fpr']*100:.2f}%")
        if val_eval["has_counterfactual_split"]:
            sm = val_eval["val_seen_metrics"]
            cm = val_eval["val_counterfactual_metrics"]
            print(f"  + Val Seen Subset      : F1={sm['f1']*100:.2f}% | Acc={sm['accuracy']*100:.2f}% | FPR={sm['fpr']*100:.2f}% (n={sm['n_samples']})")
            print(f"  + Val Counterfactual   : F1={cm['f1']*100:.2f}% | Rec={cm['recall']*100:.2f}% | Acc={cm['accuracy']*100:.2f}% (n={cm['n_samples']})")
            print(f"  + Selection Score      : {sel_score*100:.2f}% (0.5*Seen_F1 + 0.5*CF_F1)")
        else:
            print(f"  + Selection Score      : {sel_score*100:.2f}% (Val Overall F1)")
        print(f"  + Thời gian Epoch      : {ep_sec:.1f}s")

        history.append({
            "epoch": epoch,
            "model_type": model_type,
            "train_loss": avg_train_loss,
            "val_loss": ov["loss"],
            "val_accuracy": ov["accuracy"],
            "val_precision": ov["precision"],
            "val_recall": ov["recall"],
            "val_f1": ov["f1"],
            "val_auc": ov["auc"],
            "val_fpr": ov["fpr"],
            "val_seen_f1": float(val_eval["val_seen_f1"]),
            "val_counterfactual_f1": float(val_eval["val_counterfactual_f1"]),
            "selection_score": sel_score,
            "learning_rate": scheduler.get_last_lr()[0],
            "epoch_duration_sec": ep_sec,
        })

        if sel_score > best_selection_score:
            best_selection_score = sel_score
            best_epoch = epoch
            print(f"  [*] Điểm chọn lọc cao nhất mới ({best_selection_score*100:.2f}%) -> Lưu {best_checkpoint_path}")
            torch.save(
                {
                    "epoch": int(epoch),
                    "model_type": model_type,
                    "pretrained_name": pretrained_name,
                    "max_length": int(max_length),
                    "model_state_dict": model.state_dict(),
                    "val_selection_score": float(best_selection_score),
                    "val_f1": float(ov["f1"]),
                    "val_seen_f1": float(val_eval["val_seen_f1"]),
                    "val_counterfactual_f1": float(val_eval["val_counterfactual_f1"]),
                    "val_auc": float(ov["auc"]),
                    "val_accuracy": float(ov["accuracy"]),
                    "version": "v4",
                },
                best_checkpoint_path,
            )

    total_min = (time.time() - t_total_start) / 60.0
    print("\n" + "=" * 80)
    print(f"  HOÀN TẤT HUẤN LUYỆN {model_type.upper()} TRONG {total_min:.2f} PHÚT | Best Epoch: {best_epoch} ({best_selection_score*100:.2f}%)")
    print("=" * 80)

    # 6. Lưu lịch sử huấn luyện & tokenizer offline-ready
    log_csv_path = os.path.join(args.output_dir, f"training_log_{model_type}.csv")
    pd.DataFrame(history).to_csv(log_csv_path, index=False)
    print(f"[*] Đã lưu log huấn luyện : {log_csv_path}")

    tok_dir = os.path.join(args.output_dir, f"tokenizer_{model_type}")
    tokenizer.save_pretrained(tok_dir)
    print(f"[*] Đã lưu tokenizer      : {tok_dir}")

    # 7. Nạp lại Checkpoint tốt nhất -> Post-hoc Temperature Scaling -> Full Test Evaluation
    ckpt = torch.load(best_checkpoint_path, map_location=device, weights_only=False)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()

    print(f"\n[*] Đang chạy Post-hoc Temperature Scaling trên tập Validation ({len(val_ds):,} mẫu)...")
    val_logits, val_labels = collect_logits_and_labels(
        model=model,
        dataloader=val_loader,
        device=device,
        use_fp16=use_fp16,
        max_batches=max_dry_eval_steps,
    )
    calib = fit_temperature_from_logits(val_logits, val_labels)
    best_temp = float(calib["temperature"])
    calib_payload = {"model_type": model_type, **calib}

    temp_json_path = os.path.join(args.output_dir, f"{model_type}_temperature.json")
    with open(temp_json_path, "w", encoding="utf-8") as f:
        json.dump(calib_payload, f, indent=2, ensure_ascii=False)
    print(
        f"  [v] Temperature T* = {best_temp:.4f} | "
        f"NLL {calib['val_nll_before']:.4f} -> {calib['val_nll_after']:.4f} | "
        f"ECE {calib['val_ece_before']:.4f} -> {calib['val_ece_after']:.4f}"
    )
    print(f"  [v] Đã lưu Temperature Scaling: {temp_json_path}")

    # Đánh giá lại Validation sau Temperature Scaling
    val_post = evaluate_validation_extended(
        model=model,
        val_loader=val_loader,
        val_dataset=val_ds,
        device=device,
        use_fp16=use_fp16,
        temperature=best_temp,
        max_batches=max_dry_eval_steps,
    )

    # Đánh giá 100% tập english_v2_test.csv (1.200 mẫu)
    print(f"\n[*] Đang chấm điểm đầy đủ trên {os.path.basename(test_csv)} ({len(test_ds):,} mẫu)...")
    en_test_eval = evaluate_test_split(
        model=model,
        test_loader=test_loader,
        test_dataset=test_ds,
        device=device,
        use_fp16=use_fp16,
        temperature=best_temp,
        max_batches=max_dry_eval_steps,
    )
    tm = en_test_eval["overall"]
    print(
        f"  [v] Test ({os.path.basename(test_csv)}): "
        f"Acc={tm['accuracy']*100:.2f}% | Prec={tm['precision']*100:.2f}% | Rec={tm['recall']*100:.2f}% | "
        f"F1={tm['f1']*100:.2f}% | AUC={tm['auc']*100:.2f}% | FPR={tm['fpr']*100:.2f}%"
    )

    # Đánh giá 100% tập TOEFL Zero-Shot (252 mẫu) nếu tồn tại
    toefl_eval = None
    if os.path.exists(toefl_csv):
        df_toefl = pd.read_csv(toefl_csv)
        toefl_ds = WeightedTextDetectionDataset(df_toefl, tokenizer=tokenizer, max_length=max_length, model_type=model_type)
        toefl_loader = DataLoader(toefl_ds, batch_size=eval_bs, shuffle=False, collate_fn=collator, num_workers=args.num_workers, pin_memory=pin_mem)
        print(f"\n[*] Đang chấm điểm đầy đủ trên TOEFL Zero-Shot ({len(toefl_ds):,} mẫu)...")
        toefl_eval = evaluate_test_split(
            model=model,
            test_loader=toefl_loader,
            test_dataset=toefl_ds,
            device=device,
            use_fp16=use_fp16,
            temperature=best_temp,
            max_batches=max_dry_eval_steps,
        )
        tlm = toefl_eval["overall"]
        print(
            f"  [v] TOEFL Zero-Shot: "
            f"Acc={tlm['accuracy']*100:.2f}% | Prec={tlm['precision']*100:.2f}% | Rec={tlm['recall']*100:.2f}% | "
            f"F1={tlm['f1']*100:.2f}% | AUC={tlm['auc']*100:.2f}% | FPR={tlm['fpr']*100:.2f}%"
        )

    # Lưu báo cáo tổng hợp JSON
    report = {
        "version": "v4",
        "model_type": model_type,
        "pretrained_name": pretrained_name,
        "best_epoch": int(best_epoch),
        "best_selection_score": float(best_selection_score),
        "training_minutes": round(total_min, 2),
        "config": {
            "train_file": train_csv,
            "val_ext_file": val_csv,
            "test_file": test_csv,
            "toefl_file": toefl_csv if os.path.exists(toefl_csv) else None,
            "epochs": int(args.epochs),
            "batch_size": int(batch_size),
            "gradient_accumulation_steps": int(grad_accum),
            "effective_batch_size": int(batch_size * grad_accum),
            "max_length": int(max_length),
            "length_bucketing": bool(length_bucketing),
            "lr": float(lr),
            "weight_decay": float(args.weight_decay),
            "warmup_ratio": float(args.warmup_ratio),
            "label_smoothing": float(args.label_smoothing),
            "max_grad_norm": float(args.max_grad_norm),
            "dropout_rate": float(args.dropout_rate),
            "seed": int(args.seed),
            "fp16": bool(use_fp16),
        },
        "temperature_calibration": calib_payload,
        "val_ext_metrics": {
            "overall": val_post["overall"],
            "has_counterfactual_split": val_post["has_counterfactual_split"],
            "val_seen_metrics": val_post["val_seen_metrics"],
            "val_counterfactual_metrics": val_post["val_counterfactual_metrics"],
            "selection_score": float(val_post["selection_score"]),
        },
        "english_v2_test": en_test_eval,
        "toefl_test": toefl_eval,
    }

    report_path = os.path.join(args.output_dir, f"{model_type}_v4_test_results.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"\n[*] Đã lưu báo cáo tổng hợp v4: {report_path}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Huấn luyện thống nhất VeriText AI v4 cho EN PLMs (BERT / RoBERTa / Longformer)")
    parser.add_argument("--model_type", type=str, required=True, choices=["bert", "roberta", "longformer"], help="Backbone EN cần huấn luyện")
    parser.add_argument("--data_dir", type=str, default="data", help="Thư mục dữ liệu mặc định")
    parser.add_argument("--train_file", type=str, default=None, help="Đường dẫn file train CSV (vd: english_v3_train.csv)")
    parser.add_argument("--val_ext_file", type=str, default=None, help="Đường dẫn tập Validation mở rộng (Seen + Counterfactual, cấm Qwen/Phi)")
    parser.add_argument("--val_file", type=str, default=None, help="Alias dự phòng cho --val_ext_file")
    parser.add_argument("--test_file", type=str, default=None, help="Đường dẫn tập Test (mặc định: english_v2_test.csv)")
    parser.add_argument("--toefl_file", type=str, default=None, help="Đường dẫn tập TOEFL Zero-Shot (mặc định: toefl_dataset.csv)")
    parser.add_argument("--output_dir", type=str, default="output/v4_candidate", help="Thư mục lưu checkpoint và kết quả")
    parser.add_argument("--epochs", type=int, default=3, help="Số epochs huấn luyện")
    parser.add_argument("--batch_size", type=int, default=None, help="Micro-batch size (mặc định: 16 cho BERT/RoBERTa, 4 cho Longformer)")
    parser.add_argument("--gradient_accumulation_steps", type=int, default=None, help="Số bước tích lũy gradient (mặc định: 1 cho BERT/RoBERTa, 4 cho Longformer)")
    parser.add_argument("--lr", type=float, default=None, help="Learning rate (mặc định: 2e-5 BERT, 1.5e-5 RoBERTa/Longformer)")
    parser.add_argument("--weight_decay", type=float, default=0.01, help="Weight decay cho AdamW")
    parser.add_argument("--warmup_ratio", type=float, default=0.1, help="Tỷ lệ warmup cho Cosine LR schedule")
    parser.add_argument("--label_smoothing", type=float, default=0.05, help="Hệ số Label Smoothing (mặc định: 0.05)")
    parser.add_argument("--max_grad_norm", type=float, default=1.0, help="Ngưỡng Gradient Clipping")
    parser.add_argument("--max_length", type=int, default=None, help="Độ dài tối đa token (mặc định: 512 BERT/RoBERTa, 1024 Longformer)")
    parser.add_argument("--dropout_rate", type=float, default=0.3, help="Tỷ lệ Dropout cho classification head")
    parser.add_argument("--length_bucketing", action="store_true", default=False, help="Bật gom cụm độ dài mini-batch")
    parser.add_argument("--no_length_bucketing", action="store_true", default=False, help="Tắt length bucketing ngay cả với Longformer")
    parser.add_argument("--num_workers", type=int, default=0, help="Số worker DataLoader")
    parser.add_argument("--seed", type=int, default=42, help="Seed cố định")
    parser.add_argument("--log_interval", type=int, default=None, help="Tần suất in log theo số batch")
    parser.add_argument("--fp16", action="store_true", default=True, help="Bật Mixed Precision FP16 trên CUDA")
    parser.add_argument("--no_fp16", action="store_true", default=False, help="Tắt Mixed Precision FP16")
    parser.add_argument("--gradient_checkpointing", action="store_true", default=False, help="Bật gradient checkpointing tiết kiệm VRAM cho Longformer 1024")
    parser.add_argument("--freeze_word_embeddings", action="store_true", default=False, help="Đóng băng word_embeddings tiết kiệm VRAM AdamW")
    parser.add_argument("--dry_run", action="store_true", default=False, help="Chế độ kiểm thử nhanh 4 batches")
    return parser.parse_args()


if __name__ == "__main__":
    train_en_v4(parse_args())
