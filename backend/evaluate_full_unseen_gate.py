"""
Trình Kiểm Toán Cổng Thăng Hạng Chính Thức VeriText AI v4 (Full-Scale Unseen LLM Gate Auditor).
Tuân thủ tuyệt đối Rule `.agents/rules/ml-unseen-gate.md`:
- Kiểm định trên TOÀN BỘ 100% tập dữ liệu độc lập (không rút gọn mẫu):
  + Full EN Test (`english_v2_test.csv` — 1.200 mẫu)
  + Full VI Test (`vietnamese_v3_test.csv` — 2.250 mẫu)
  + Full TOEFL Zero-Shot (`toefl_dataset.csv` — 252 mẫu)
  + Full Unseen Hold-Out (`en_test_holdout_qwen25.csv`, `vi_test_holdout_qwen25.csv`,
    `en_test_holdout_phi35.csv`, `vi_test_holdout_phi35.csv`)
- Hỗ trợ 2 chế độ `--mode`:
  + `v3_baseline`: Chấm hệ thống v3 hiện tại (`backup_v3_stable` hoặc `output`)
  + `v4_candidate`: Chấm bộ ứng viên v4 (`v4_candidate`) với Hybrid Stacking + ZeroShotFeatureExtractor
- An toàn VRAM tuyệt đối trên RTX 3050 4 GB:
  + Nạp tuần tự TỪNG mô hình FP16, chạy batch inference (batch_size=16, Longformer=4),
    sau đó giải phóng triệt để (`gc.collect(); torch.cuda.empty_cache()`) trước khi nạp mô hình kế tiếp.
- Xuất báo cáo JSON sạch (`all_gates_passed`) và bảng phân tích lỗi theo miền/thể loại (`--error_csv`).
"""

import argparse
import gc
import inspect
import json
import os
import sys
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from transformers import AutoConfig, AutoModel, AutoModelForSequenceClassification, AutoTokenizer

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent
DATA_DIR = CURRENT_DIR / "data"
OUTPUT_DIR = CURRENT_DIR / "output"

if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from models import build_model  # noqa: E402
import text_forensics as tfx  # noqa: E402

try:
    from pyvi import ViTokenizer as _ViTokenizer
except ImportError:
    _ViTokenizer = None


# Ngưỡng Cổng Thăng Hạng Cứng theo `.agents/rules/ml-unseen-gate.md`
GATE_THRESHOLDS = {
    "en_base_accuracy": 0.9500,
    "en_base_fpr": 0.0500,
    "vi_base_accuracy": 0.9800,
    "vi_base_fpr": 0.0500,
    "toefl_accuracy": 0.8400,
    "unseen_s1_recall": 0.8400,
    "unseen_s2_recall": 0.8400,
    "unseen_s2_balanced_acc": 0.8400,
}

UNSEEN_FAMILIES = ("qwen25", "phi35")


# ==============================================================================
# 1. CÁC HÀM TIỆN ÍCH CƠ BẢN (CHUNKING, METRICS, PHÂN GIẢI SCHEMA CSV)
# ==============================================================================


def _release_cuda_memory() -> None:
    """Giải phóng triệt để RAM & CUDA VRAM giữa các pha nạp mô hình."""
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        try:
            torch.cuda.ipc_collect()
        except Exception:
            pass


def _prob_to_scaled_logit(probs: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    """Chuyển đổi xác suất đã hiệu chuẩn về logit an toàn (tránh ±inf)."""
    p = np.clip(np.asarray(probs, dtype=np.float64), eps, 1.0 - eps)
    return np.log(p / (1.0 - p))


def _split_into_sliding_chunks(
    text: str,
    chunk_words: int = 175,
    overlap_words: int = 30,
    max_chunks: int = 24,
) -> Tuple[List[str], List[int]]:
    """Chia văn bản dài thành các cửa sổ trượt chồng lấp theo ranh giới câu tự nhiên."""
    raw_sents = tfx.split_sentences_smart(text)
    if not raw_sents:
        clean = text.strip()
        return [clean], [max(1, len(clean.split()))]

    norm_sents: List[str] = []
    for s in raw_sents:
        sw = s.split()
        if len(sw) <= chunk_words:
            norm_sents.append(s)
        else:
            step = max(40, chunk_words - overlap_words)
            for i in range(0, len(sw), step):
                part = " ".join(sw[i : i + chunk_words]).strip()
                if part:
                    norm_sents.append(part)

    chunks: List[str] = []
    weights: List[int] = []
    cur_sents: List[str] = []
    cur_words = 0

    for s in norm_sents:
        sw_len = len(s.split())
        if cur_words + sw_len > chunk_words and cur_sents:
            chunks.append(" ".join(cur_sents).strip())
            weights.append(max(1, cur_words))
            if len(chunks) >= max_chunks:
                break
            overlap_buf: List[str] = []
            ov_cnt = 0
            for prev_s in reversed(cur_sents):
                pw = len(prev_s.split())
                if ov_cnt + pw > overlap_words and overlap_buf:
                    break
                overlap_buf.insert(0, prev_s)
                ov_cnt += pw
                if ov_cnt >= overlap_words:
                    break
            cur_sents = overlap_buf + [s]
            cur_words = ov_cnt + sw_len
        else:
            cur_sents.append(s)
            cur_words += sw_len

    if cur_sents and len(chunks) < max_chunks:
        chunk_str = " ".join(cur_sents).strip()
        if not chunks or chunk_str != chunks[-1]:
            chunks.append(chunk_str)
            weights.append(max(1, cur_words))

    if not chunks:
        clean = text.strip()
        return [clean], [max(1, len(clean.split()))]

    return chunks, weights


def _aggregate_chunk_probs(probs: np.ndarray, weights: List[int]) -> float:
    """Hợp nhất xác suất đa đoạn giống hệt `backend/inference.py`."""
    if len(probs) == 0:
        return 0.5
    if len(probs) == 1:
        return float(probs[0])
    w_arr = np.array(weights[: len(probs)], dtype=np.float64)
    w_arr = w_arr / max(float(w_arr.sum()), 1.0)
    p_mean = float(np.sum(probs * w_arr))
    p_peak = float(np.max(probs))
    if p_peak >= 0.80 and p_mean >= 0.22:
        return float(0.65 * p_mean + 0.35 * p_peak)
    return float(p_mean)


def compute_binary_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float = 0.5,
) -> Dict[str, Any]:
    """Tính đầy đủ các chỉ số phân loại nhị phân, FPR/FNR, Balanced Accuracy và AUC."""
    y_arr = np.asarray(y_true, dtype=int)
    p_arr = np.asarray(y_prob, dtype=float)
    preds = (p_arr >= threshold).astype(int)

    human_mask = y_arr == 0
    ai_mask = y_arr == 1
    n_human = int(np.sum(human_mask))
    n_ai = int(np.sum(ai_mask))

    acc = float(accuracy_score(y_arr, preds)) if len(y_arr) > 0 else 0.0
    prec = float(precision_score(y_arr, preds, zero_division=0)) if n_ai > 0 else 0.0
    rec = float(recall_score(y_arr, preds, zero_division=0)) if n_ai > 0 else 0.0
    f1 = float(f1_score(y_arr, preds, zero_division=0)) if n_ai > 0 else 0.0

    if n_human > 0 and n_ai > 0:
        try:
            auc = float(roc_auc_score(y_arr, p_arr))
        except Exception:
            auc = 0.5
        tn, fp, fn, tp = confusion_matrix(y_arr, preds, labels=[0, 1]).ravel()
    else:
        auc = None
        tp = int(np.sum(preds[ai_mask] == 1)) if n_ai > 0 else 0
        fn = int(np.sum(preds[ai_mask] == 0)) if n_ai > 0 else 0
        fp = int(np.sum(preds[human_mask] == 1)) if n_human > 0 else 0
        tn = int(np.sum(preds[human_mask] == 0)) if n_human > 0 else 0

    fpr = float(fp / n_human) if n_human > 0 else 0.0
    fnr = float(fn / n_ai) if n_ai > 0 else 0.0
    tnr = 1.0 - fpr
    if n_human > 0 and n_ai > 0:
        balanced_acc = 0.5 * (tnr + rec)
    elif n_ai > 0:
        balanced_acc = rec
    else:
        balanced_acc = tnr

    return {
        "n_samples": int(len(y_arr)),
        "n_human": n_human,
        "n_ai": n_ai,
        "threshold": round(float(threshold), 4),
        "accuracy": round(acc, 6),
        "balanced_accuracy": round(float(balanced_acc), 6),
        "precision": round(prec, 6),
        "recall": round(rec, 6),
        "f1": round(f1, 6),
        "auc": round(auc, 6) if auc is not None else None,
        "fpr": round(fpr, 6),
        "fnr": round(fnr, 6),
        "tp": int(tp),
        "fp": int(fp),
        "tn": int(tn),
        "fn": int(fn),
        "mean_prob_human": round(float(np.mean(p_arr[human_mask])), 6) if n_human > 0 else None,
        "mean_prob_ai": round(float(np.mean(p_arr[ai_mask])), 6) if n_ai > 0 else None,
    }


# ==============================================================================
# 2. NẠP DỮ LIỆU & PHÂN GIẢI SCHEMA HOLDOUT LINH HOẠT
# ==============================================================================


def _extract_group_series(df: pd.DataFrame, default_group: str = "unknown") -> pd.Series:
    for col in ("domain", "genre", "group", "category", "prompt_question", "source"):
        if col in df.columns:
            ser = df[col].fillna(default_group).astype(str).str.strip()
            ser = ser.replace("", default_group)
            return ser
    return pd.Series([default_group] * len(df), index=df.index)


def load_base_dataset(csv_path: Path, lang: str, name: str) -> pd.DataFrame:
    """Nạp 100% tập dữ liệu kiểm định chuẩn gốc (không lấy mẫu con)."""
    if not csv_path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp dữ liệu {name}: {csv_path}")
    df = pd.read_csv(csv_path)
    if "text" not in df.columns or "label" not in df.columns:
        raise ValueError(f"Tệp {csv_path} thiếu cột 'text' hoặc 'label'.")
    out = pd.DataFrame({
        "text": df["text"].fillna("").astype(str).str.strip(),
        "label": df["label"].astype(int),
        "group": _extract_group_series(df, default_group=name),
        "source": df["source"].fillna("").astype(str) if "source" in df.columns else "",
        "language": lang,
    })
    if "id" in df.columns:
        out["id"] = df["id"]
    return out


def _classify_scenario_value(val: str) -> Optional[str]:
    v = str(val or "").strip().lower()
    if not v:
        return None
    if "baseline" in v or "orig" in v:
        return None
    if "paraphrase" in v or "s1" in v or "scenario_1" in v or "ai_to_ai" in v:
        return "scenario_1"
    if "rewrite" in v or "s2" in v or "scenario_2" in v or "human_to_ai" in v:
        return "scenario_2"
    return None


def parse_holdout_csv(
    csv_path: Path,
    base_df: pd.DataFrame,
    lang: str,
    family: str,
) -> Dict[str, Any]:
    """
    Phân giải linh hoạt nhiều định dạng CSV Hold-Out cho Kịch bản 1 (AI->Paraphrase)
    và Kịch bản 2 (Human->Rewrite), giữ lại thông tin miền/thể loại để phân tích lỗi.
    """
    df = pd.read_csv(csv_path)

    # Xác định cột văn bản đã viết lại
    text_col = None
    for cand in ("rewritten_text", "generated_text", "attack_text", "paraphrased_text", "text"):
        if cand in df.columns:
            text_col = cand
            break
    if text_col is None:
        raise ValueError(f"Tệp holdout {csv_path} không có cột văn bản hợp lệ.")

    # Bản đồ khôi phục group từ tập gốc nếu CSV holdout thiếu domain/genre
    orig_text_to_group: Dict[str, str] = {}
    if "orig_text" in df.columns or "original_text" in df.columns:
        orig_text_to_group = dict(zip(base_df["text"].astype(str), base_df["group"].astype(str)))

    id_to_group: Dict[Any, str] = {}
    if "id" in base_df.columns and "id" in df.columns:
        id_to_group = dict(zip(base_df["id"], base_df["group"].astype(str)))

    # Xác định cột scenario nếu có
    scen_col = None
    for cand in ("scenario", "attack_type", "mode", "task"):
        if cand in df.columns:
            scen_col = cand
            break

    # Xác định cột nhãn gốc
    orig_label_col = None
    for cand in ("orig_label", "original_label", "source_label"):
        if cand in df.columns:
            orig_label_col = cand
            break

    use_label_as_orig = False
    if scen_col is None and orig_label_col is None and "label" in df.columns:
        uniq = set(df["label"].dropna().astype(int).unique().tolist())
        if uniq == {0, 1}:
            use_label_as_orig = True

    s1_rows: List[Dict[str, Any]] = []
    s2_rows: List[Dict[str, Any]] = []
    skipped_empty = 0

    groups_series = _extract_group_series(df, default_group="")
    orig_col = "orig_text" if "orig_text" in df.columns else ("original_text" if "original_text" in df.columns else None)

    for idx, row in df.iterrows():
        scen: Optional[str] = None
        if scen_col is not None:
            scen = _classify_scenario_value(row[scen_col])
            if scen is None and str(row[scen_col]).strip().lower().startswith("baseline"):
                continue
        if scen is None and orig_label_col is not None:
            try:
                ol = int(row[orig_label_col])
                scen = "scenario_1" if ol == 1 else "scenario_2"
            except Exception:
                scen = None
        if scen is None and use_label_as_orig:
            try:
                ol = int(row["label"])
                scen = "scenario_1" if ol == 1 else "scenario_2"
            except Exception:
                scen = None

        if scen is None:
            continue

        txt_raw = row[text_col]
        txt = "" if pd.isna(txt_raw) else str(txt_raw).strip()
        if not txt or txt.lower() == "nan" or len(txt.split()) < 5:
            skipped_empty += 1
            continue

        grp = str(groups_series.iloc[idx]).strip()
        if not grp and id_to_group and "id" in df.columns:
            grp = id_to_group.get(row["id"], "")
        if not grp and orig_col is not None and orig_text_to_group:
            grp = orig_text_to_group.get(str(row[orig_col]).strip(), "")
        if not grp:
            grp = "unknown"

        rec = {
            "text": txt,
            "label": 1,  # Cả S1 (AI Paraphrase) & S2 (Human->Unseen Rewrite) đều là văn bản do LLM sinh
            "group": grp,
            "source": f"{family}_{scen}",
            "language": lang,
        }
        if scen == "scenario_1":
            s1_rows.append(rec)
        else:
            s2_rows.append(rec)

    return {
        "path": str(csv_path),
        "total_raw_rows": int(len(df)),
        "skipped_empty": int(skipped_empty),
        "s1_df": pd.DataFrame(s1_rows) if s1_rows else pd.DataFrame(columns=["text", "label", "group", "source", "language"]),
        "s2_df": pd.DataFrame(s2_rows) if s2_rows else pd.DataFrame(columns=["text", "label", "group", "source", "language"]),
    }


# ==============================================================================
# 3. NẠP & CHẠY TUẦN TỰ TỪNG MÔ HÌNH PLM (TIẾT KIỆM VRAM TUYỆT ĐỐI)
# ==============================================================================


class _XLMRClassifierWrapper(nn.Module):
    """Wrapper linh hoạt hỗ trợ checkpoint XLM-R dù lưu theo RoBERTATextClassifier hay HF ForSequenceClassification."""

    def __init__(self, backbone: nn.Module, classifier: nn.Module, backbone_attr: str = "roberta"):
        super().__init__()
        setattr(self, backbone_attr, backbone)
        self._backbone_attr = backbone_attr
        self.dropout = nn.Dropout(0.1)
        self.classifier = classifier

    def forward(self, input_ids: torch.Tensor, attention_mask: Optional[torch.Tensor] = None, **kwargs) -> torch.Tensor:
        backbone = getattr(self, self._backbone_attr)
        outputs = backbone(input_ids=input_ids, attention_mask=attention_mask)
        cls_out = outputs.last_hidden_state[:, 0, :]
        logits = self.classifier(self.dropout(cls_out))
        if logits.ndim == 2 and logits.shape[-1] == 2:
            return logits[:, 1] - logits[:, 0]
        return logits.squeeze(-1)


class _HFSeqClsLogitWrapper(nn.Module):
    """Wrapper chuẩn hóa đầu ra logit 1 chiều từ AutoModelForSequenceClassification."""

    def __init__(self, hf_model: nn.Module):
        super().__init__()
        self.hf_model = hf_model

    def forward(self, input_ids: torch.Tensor, attention_mask: Optional[torch.Tensor] = None, **kwargs) -> torch.Tensor:
        out = self.hf_model(input_ids=input_ids, attention_mask=attention_mask)
        logits = out.logits
        if logits.ndim == 2 and logits.shape[-1] == 2:
            return logits[:, 1] - logits[:, 0]
        return logits.squeeze(-1)


def _load_tokenizer_safe(models_dir: Path, local_subdir: str, hf_name: str):
    """Nạp tokenizer ưu tiên thư mục mô hình -> output/ chung -> HF cache -> HF Hub."""
    for base in (models_dir, OUTPUT_DIR):
        local_dir = base / local_subdir
        if local_dir.is_dir():
            try:
                return AutoTokenizer.from_pretrained(str(local_dir), local_files_only=True)
            except Exception:
                pass
    try:
        return AutoTokenizer.from_pretrained(hf_name, local_files_only=True)
    except Exception:
        return AutoTokenizer.from_pretrained(hf_name)


def _load_torch_checkpoint(ckpt_path: Path) -> Any:
    try:
        return torch.load(str(ckpt_path), map_location="cpu", weights_only=True)
    except Exception:
        return torch.load(str(ckpt_path), map_location="cpu", weights_only=False)


def _load_standard_plm(
    model_type: str,
    ckpt_path: Path,
    device: torch.device,
    use_fp16: bool,
) -> Optional[nn.Module]:
    if not ckpt_path.exists():
        return None
    model = build_model(model_type, init_pretrained=False)
    ckpt = _load_torch_checkpoint(ckpt_path)
    state_dict = ckpt["model_state_dict"] if (isinstance(ckpt, dict) and "model_state_dict" in ckpt) else ckpt
    model.load_state_dict(state_dict)
    del ckpt, state_dict
    model.eval()
    if use_fp16:
        model = model.half()
    return model.to(device)


def _load_xlmr_vi_model(
    ckpt_path: Path,
    device: torch.device,
    use_fp16: bool,
) -> Tuple[Optional[nn.Module], str]:
    """Nạp linh hoạt checkpoint `xlmr_vi_best.pt` với nhiều dạng state_dict khả dĩ."""
    if not ckpt_path.exists():
        return None, "xlm-roberta-base"

    ckpt = _load_torch_checkpoint(ckpt_path)
    pretrained_name = "xlm-roberta-base"
    if isinstance(ckpt, dict):
        pretrained_name = str(ckpt.get("pretrained_name") or ckpt.get("model_name") or "xlm-roberta-base")
        state_dict = ckpt.get("model_state_dict") or ckpt.get("state_dict") or ckpt
    else:
        state_dict = ckpt

    # Tự nhận diện pretrained_name (vd: uitnlp/visobert) từ báo cáo v4 hoặc kích thước vocab embedding
    meta_json = ckpt_path.parent / "xlmr_vi_v4_test_results.json"
    if pretrained_name == "xlm-roberta-base" and meta_json.is_file():
        try:
            pretrained_name = str(json.loads(meta_json.read_text(encoding="utf-8")).get("pretrained_name") or pretrained_name)
        except Exception:
            pass
    if pretrained_name == "xlm-roberta-base":
        for k, v in state_dict.items():
            if k.endswith("embeddings.word_embeddings.weight") and hasattr(v, "shape") and int(v.shape[0]) == 15004:
                pretrained_name = "uitnlp/visobert"
                break

    # 1. Thử qua build_model nếu backend/models.py đã hỗ trợ 'xlmr'
    try:
        model = build_model("xlmr", pretrained_name=pretrained_name, init_pretrained=False)
        model.load_state_dict(state_dict)
        del ckpt, state_dict
        model.eval()
        if use_fp16:
            model = model.half()
        return model.to(device), pretrained_name
    except Exception:
        pass

    try:
        cfg = AutoConfig.from_pretrained(pretrained_name, local_files_only=True)
    except Exception:
        cfg = AutoConfig.from_pretrained(pretrained_name)

    keys = list(state_dict.keys())
    has_out_proj = any("classifier.out_proj." in k for k in keys)

    if has_out_proj:
        num_labels = 2
        if "classifier.out_proj.weight" in state_dict:
            num_labels = int(state_dict["classifier.out_proj.weight"].shape[0])
        cfg.num_labels = num_labels
        hf_model = AutoModelForSequenceClassification.from_config(cfg)
        hf_model.load_state_dict(state_dict)
        model: nn.Module = _HFSeqClsLogitWrapper(hf_model)
    else:
        # Phát hiện prefix backbone ('roberta.', 'xlmr.', 'backbone.', 'encoder.')
        backbone_attr = "roberta"
        for prefix in ("roberta", "xlmr", "backbone", "encoder", "model"):
            if any(k.startswith(f"{prefix}.") for k in keys):
                backbone_attr = prefix
                break

        out_dim = 1
        for k in ("classifier.weight", "head.weight", "fc.weight"):
            if k in state_dict:
                out_dim = int(state_dict[k].shape[0])
                break

        backbone = AutoModel.from_config(cfg)
        cls_head = nn.Linear(cfg.hidden_size, out_dim)
        model = _XLMRClassifierWrapper(backbone, cls_head, backbone_attr=backbone_attr)
        model.load_state_dict(state_dict, strict=False)

    del ckpt, state_dict
    model.eval()
    if use_fp16:
        model = model.half()
    return model.to(device), pretrained_name


def run_single_model_on_texts(
    model: nn.Module,
    tokenizer,
    texts: List[str],
    device: torch.device,
    use_fp16: bool,
    max_length: int,
    batch_size: int,
    temperature: float,
    use_token_type_ids: bool = False,
    use_global_attention: bool = False,
    chunk_words: int = 0,
    overlap_words: int = 30,
    max_chunks: int = 12,
    segment_pyvi: bool = False,
    desc: str = "",
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Chạy suy luận batch tối ưu cho 1 mô hình duy nhất trên toàn bộ danh sách văn bản.
    Trả về `(probs, scaled_logits)` shape `(len(texts),)`.
    """
    n_docs = len(texts)
    if n_docs == 0:
        return np.array([], dtype=np.float64), np.array([], dtype=np.float64)

    safe_temp = max(float(temperature), 0.2)

    # 1. Chuẩn bị danh sách đoạn (single-chunk hoặc sliding-window cho văn bản rất dài)
    flat_chunks: List[str] = []
    doc_ranges: List[Tuple[int, int, List[int]]] = []

    for doc_text in texts:
        clean = doc_text.strip()
        wc = len(clean.split())
        need_chunk = False
        if chunk_words > 0 and wc > int(chunk_words * 0.90):
            # Chỉ kiểm tra token_count khi độ dài từ gần ngưỡng cắt
            check_str = clean
            if segment_pyvi and _ViTokenizer is not None and wc <= chunk_words + 60:
                check_str = _ViTokenizer.tokenize(clean)
            tok_len = len(tokenizer.encode(check_str, add_special_tokens=False, truncation=False))
            if tok_len > max_length - 6:
                need_chunk = True

        if need_chunk:
            chunks, weights = _split_into_sliding_chunks(
                clean, chunk_words=chunk_words, overlap_words=overlap_words, max_chunks=max_chunks
            )
            if segment_pyvi and _ViTokenizer is not None:
                chunks = [_ViTokenizer.tokenize(c) for c in chunks]
        else:
            c_str = _ViTokenizer.tokenize(clean) if (segment_pyvi and _ViTokenizer is not None) else clean
            chunks = [c_str]
            weights = [max(1, wc)]

        start_idx = len(flat_chunks)
        flat_chunks.extend(chunks)
        doc_ranges.append((start_idx, len(flat_chunks), weights))

    # 2. Sắp xếp toàn bộ chunks theo độ dài để giảm padding thừa trên GPU
    n_chunks = len(flat_chunks)
    if n_chunks > batch_size:
        order = sorted(range(n_chunks), key=lambda i: len(flat_chunks[i]))
        ordered_chunks = [flat_chunks[i] for i in order]
    else:
        order = None
        ordered_chunks = flat_chunks

    autocast_ctx = (lambda: torch.amp.autocast("cuda", enabled=True)) if use_fp16 else nullcontext
    chunk_probs_ordered = np.empty(n_chunks, dtype=np.float64)
    chunk_logits_ordered = np.empty(n_chunks, dtype=np.float64)

    t0 = time.time()
    for start in range(0, n_chunks, batch_size):
        end = min(start + batch_size, n_chunks)
        batch_txt = ordered_chunks[start:end]
        encoded_cpu = tokenizer(
            batch_txt,
            padding=True,
            truncation=True,
            max_length=max_length,
            return_tensors="pt",
        )
        with torch.inference_mode():
            encoded = encoded_cpu.to(device)
            kwargs: Dict[str, Any] = {
                "input_ids": encoded["input_ids"],
                "attention_mask": encoded["attention_mask"],
            }
            if use_token_type_ids and "token_type_ids" in encoded:
                kwargs["token_type_ids"] = encoded["token_type_ids"]
            if use_global_attention:
                gmask = torch.zeros_like(encoded["input_ids"])
                gmask[:, 0] = 1
                kwargs["global_attention_mask"] = gmask

            with autocast_ctx():
                logits = model(**kwargs)
            scaled = (logits.float() / safe_temp).cpu().numpy().reshape(-1)
            probs = 1.0 / (1.0 + np.exp(-np.clip(scaled, -30.0, 30.0)))
            chunk_logits_ordered[start:end] = scaled
            chunk_probs_ordered[start:end] = probs
            del encoded, kwargs, logits

    # Khôi phục thứ tự gốc
    if order is not None:
        chunk_probs = np.empty_like(chunk_probs_ordered)
        chunk_logits = np.empty_like(chunk_logits_ordered)
        for pos, orig_idx in enumerate(order):
            chunk_probs[orig_idx] = chunk_probs_ordered[pos]
            chunk_logits[orig_idx] = chunk_logits_ordered[pos]
    else:
        chunk_probs = chunk_probs_ordered
        chunk_logits = chunk_logits_ordered

    # 3. Hợp nhất về mức tài liệu
    doc_probs = np.empty(n_docs, dtype=np.float64)
    doc_logits = np.empty(n_docs, dtype=np.float64)
    for d_idx, (s_i, e_i, w_list) in enumerate(doc_ranges):
        if e_i - s_i == 1:
            doc_probs[d_idx] = float(chunk_probs[s_i])
            doc_logits[d_idx] = float(np.clip(chunk_logits[s_i], -13.8155, 13.8155))
        else:
            p_agg = _aggregate_chunk_probs(chunk_probs[s_i:e_i], w_list)
            doc_probs[d_idx] = p_agg
            doc_logits[d_idx] = float(_prob_to_scaled_logit(np.array([p_agg]))[0])

    elapsed = time.time() - t0
    print(f"    [v] {desc}: {n_docs:,} văn bản ({n_chunks:,} đoạn) xong trong {elapsed:.1f}s", flush=True)
    return doc_probs, doc_logits


# ==============================================================================
# 4. ZERO-SHOT FEATURE EXTRACTOR & HYBRID STACKING FEATURE ASSEMBLY
# ==============================================================================


def _import_zeroshot_extractor():
    """Tìm và nạp lớp ZeroShotFeatureExtractor (nếu đã được tạo trong backend)."""
    for mod_name in ("zero_shot_features", "backend.zero_shot_features", "text_forensics"):
        try:
            mod = __import__(mod_name, fromlist=["ZeroShotFeatureExtractor"])
            cls = getattr(mod, "ZeroShotFeatureExtractor", None)
            if cls is not None:
                return cls, mod_name
        except Exception:
            continue
    return None, None


def extract_zeroshot_features_safe(
    texts: List[str],
    lang: str,
    device: torch.device,
    use_fp16: bool,
    batch_size: int,
) -> Tuple[Optional[np.ndarray], Optional[List[str]], str]:
    """
    Trích xuất đặc trưng thống kê Zero-Shot + XAI theo lô và giải phóng VRAM ngay sau đó.
    Trả về `(matrix [N, F], feature_names_or_None, status_str)`.
    """
    if not texts:
        return np.zeros((0, 0), dtype=np.float64), None, "empty"

    cls, mod_name = _import_zeroshot_extractor()
    if cls is None:
        return None, None, "missing_module"

    extractor = None
    try:
        sig = inspect.signature(cls.__init__)
        init_kwargs: Dict[str, Any] = {}
        if "device" in sig.parameters:
            init_kwargs["device"] = str(device)
        if "use_fp16" in sig.parameters:
            init_kwargs["use_fp16"] = use_fp16
        if "batch_size" in sig.parameters:
            init_kwargs["batch_size"] = batch_size

        # Thử truyền lang theo positional hoặc keyword
        if "lang" in sig.parameters:
            extractor = cls(lang=lang, **init_kwargs)
        elif "language" in sig.parameters:
            extractor = cls(language=lang, **init_kwargs)
        else:
            extractor = cls(lang, **init_kwargs)

        feat_names = None
        for attr in ("feature_names", "FEATURE_NAMES", "get_feature_names"):
            if hasattr(extractor, attr):
                val = getattr(extractor, attr)
                feat_names = list(val()) if callable(val) else list(val)
                break

        t0 = time.time()
        rows: Optional[np.ndarray] = None

        if hasattr(extractor, "extract_batch"):
            eb_sig = inspect.signature(extractor.extract_batch)
            eb_kw = {"batch_size": batch_size} if "batch_size" in eb_sig.parameters else {}
            raw = extractor.extract_batch(texts, **eb_kw)
            if isinstance(raw, pd.DataFrame):
                feat_names = list(raw.columns)
                rows = raw.to_numpy(dtype=np.float64)
            elif isinstance(raw, list) and raw and isinstance(raw[0], dict):
                if feat_names is None:
                    feat_names = list(raw[0].keys())
                rows = np.array([[float(r.get(k, 0.0)) for k in feat_names] for r in raw], dtype=np.float64)
            else:
                rows = np.asarray(raw, dtype=np.float64)
        elif hasattr(extractor, "transform"):
            raw = extractor.transform(texts)
            rows = np.asarray(raw, dtype=np.float64)
        else:
            extract_fn = getattr(extractor, "extract_features", None) or getattr(extractor, "extract", None)
            if extract_fn is None:
                return None, None, "incompatible_api"
            collected = []
            for t in texts:
                v = extract_fn(t)
                if isinstance(v, dict):
                    if feat_names is None:
                        feat_names = list(v.keys())
                    collected.append([float(v.get(k, 0.0)) for k in feat_names])
                else:
                    collected.append(np.asarray(v, dtype=np.float64).reshape(-1))
            rows = np.asarray(collected, dtype=np.float64)

        rows = np.nan_to_num(rows, nan=0.0, posinf=0.0, neginf=0.0)
        print(
            f"    [v] ZeroShotFeatureExtractor({lang}) [{mod_name}]: "
            f"shape={rows.shape} trong {time.time() - t0:.1f}s",
            flush=True,
        )
        return rows, feat_names, "ok"
    except Exception as e:
        print(f"    [!] Lỗi ZeroShotFeatureExtractor({lang}): {e}", flush=True)
        return None, None, f"error: {type(e).__name__}: {e}"
    finally:
        if extractor is not None:
            del extractor
        _release_cuda_memory()


def build_hybrid_feature_matrix(
    lang: str,
    plm_outputs: Dict[str, Tuple[np.ndarray, np.ndarray]],
    zs_matrix: Optional[np.ndarray],
    zs_names: Optional[List[str]],
    bundle_feature_names: Optional[List[str]],
    human_norm_stats: Optional[Dict[str, Any]] = None,
    en_zs_matrix: Optional[np.ndarray] = None,
    en_zs_names: Optional[List[str]] = None,
) -> Tuple[Optional[np.ndarray], str]:
    """
    Khớp chính xác vector đặc trưng theo `feature_names` của bundle `.joblib`:
    - EN: `3 probs + 3 scaled logits + mean_p, max_p, min_p, std_p + zero-shot/XAI (+ optional HumanNorm)`
    - VI: `p_phobert, p_xlmr, logit_phobert, logit_xlmr, mean_p, max_p, abs_diff (+ optional phobert_v3 anchor) + zero-shot/XAI (+ optional HumanNorm)`
    """
    col_map: Dict[str, np.ndarray] = {}

    if lang == "en":
        pb, lb = plm_outputs["bert"]
        pr, lr = plm_outputs["roberta"]
        pl, ll = plm_outputs["longformer"]
        p_stack = np.column_stack([pb, pr, pl])
        mean_p = np.mean(p_stack, axis=1)
        max_p = np.max(p_stack, axis=1)
        min_p = np.min(p_stack, axis=1)
        std_p = np.std(p_stack, axis=1)
        n_rows = len(pb)

        col_map.update({
            "p_bert": pb, "bert_prob": pb, "prob_bert": pb,
            "p_roberta": pr, "roberta_prob": pr, "prob_roberta": pr,
            "p_longformer": pl, "longformer_prob": pl, "prob_longformer": pl,
            "logit_bert": lb, "bert_logit": lb, "scaled_logit_bert": lb, "z_bert": lb,
            "logit_roberta": lr, "roberta_logit": lr, "scaled_logit_roberta": lr, "z_roberta": lr,
            "logit_longformer": ll, "longformer_logit": ll, "scaled_logit_longformer": ll, "z_longformer": ll,
            "mean_p": mean_p, "prob_mean": mean_p, "mean_prob": mean_p,
            "max_p": max_p, "prob_max": max_p, "max_prob": max_p,
            "min_p": min_p, "prob_min": min_p, "min_prob": min_p,
            "std_p": std_p, "prob_std": std_p, "std_prob": std_p,
            "range_p": max_p - min_p,
        })
        default_plm_order = [
            "p_bert", "p_roberta", "p_longformer",
            "logit_bert", "logit_roberta", "logit_longformer",
            "mean_p", "max_p", "min_p", "std_p",
        ]
    else:
        pp, lp = plm_outputs["phobert"]
        px, lx = plm_outputs["xlmr"]
        p_stack = np.column_stack([pp, px])
        mean_p = np.mean(p_stack, axis=1)
        max_p = np.max(p_stack, axis=1)
        min_p = np.min(p_stack, axis=1)
        abs_diff = np.abs(pp - px)
        n_rows = len(pp)

        col_map.update({
            "p_phobert": pp, "phobert_prob": pp, "prob_phobert": pp,
            "p_xlmr": px, "xlmr_prob": px, "prob_xlmr": px,
            "logit_phobert": lp, "phobert_logit": lp, "scaled_logit_phobert": lp, "z_phobert": lp,
            "logit_xlmr": lx, "xlmr_logit": lx, "scaled_logit_xlmr": lx, "z_xlmr": lx,
            "mean_p": mean_p, "prob_mean": mean_p, "mean_prob": mean_p,
            "max_p": max_p, "prob_max": max_p, "max_prob": max_p,
            "min_p": min_p, "prob_min": min_p,
            "abs_diff": abs_diff, "diff_p": abs_diff, "prob_diff": abs_diff,
        })
        if "phobert_v3" in plm_outputs:
            pv3, lv3 = plm_outputs["phobert_v3"]
            col_map.update({
                "p_phobert_v3": pv3,
                "logit_phobert_v3": lv3,
                "diff_v4_v3": pp - pv3,
                "abs_diff_v4_v3": np.abs(pp - pv3),
            })
        default_plm_order = [
            "p_phobert", "p_xlmr",
            "logit_phobert", "logit_xlmr",
            "mean_p", "max_p", "abs_diff",
        ]

    if zs_matrix is not None and zs_matrix.ndim == 2 and zs_matrix.shape[0] == n_rows:
        if zs_names and len(zs_names) == zs_matrix.shape[1]:
            for j, name in enumerate(zs_names):
                col_map[name] = zs_matrix[:, j]
                col_map[f"zs_{name}"] = zs_matrix[:, j]
        for j in range(zs_matrix.shape[1]):
            col_map[f"zs_{j}"] = zs_matrix[:, j]

        if human_norm_stats is not None and zs_names:
            try:
                from zero_shot_features import HUMAN_NORM_FEATURE_NAMES, compute_human_normality_features
                hn_mat = compute_human_normality_features(zs_matrix, zs_names, human_norm_stats)
                for j, hname in enumerate(HUMAN_NORM_FEATURE_NAMES):
                    if j < hn_mat.shape[1]:
                        col_map[hname] = hn_mat[:, j]
            except Exception as exc:
                print(f"    [!] Lỗi tính human_norm_features: {exc}", flush=True)

        if en_zs_matrix is not None and en_zs_names and zs_names:
            try:
                from zero_shot_features import CROSS_LM_ALL_FEATURE_NAMES, compute_cross_lm_features
                cross_mat = compute_cross_lm_features(zs_matrix, zs_names, en_zs_matrix, en_zs_names)
                for j, cname in enumerate(CROSS_LM_ALL_FEATURE_NAMES):
                    if j < cross_mat.shape[1]:
                        col_map[cname] = cross_mat[:, j]
            except Exception as exc:
                print(f"    [!] Lỗi tính cross_lm_features: {exc}", flush=True)

    if bundle_feature_names:
        cols: List[np.ndarray] = []
        missing_names: List[str] = []
        for fname in bundle_feature_names:
            if fname in col_map:
                cols.append(col_map[fname])
            else:
                missing_names.append(fname)

        # Nếu tên cột Zero-Shot trong bundle khớp số chiều còn lại với zs_matrix -> ánh xạ theo vị trí
        if missing_names and zs_matrix is not None and len(missing_names) == zs_matrix.shape[1]:
            zs_idx = 0
            cols = []
            for fname in bundle_feature_names:
                if fname in col_map:
                    cols.append(col_map[fname])
                else:
                    cols.append(zs_matrix[:, zs_idx])
                    zs_idx += 1
            missing_names = []

        if missing_names:
            return None, f"missing_features: {missing_names[:5]}"

        X = np.column_stack(cols)
        return np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0), "matched_feature_names"

    # Không có `feature_names` trong bundle -> ghép theo thứ tự chuẩn
    base_mat = np.column_stack([col_map[k] for k in default_plm_order])
    if zs_matrix is not None and zs_matrix.shape[1] > 0:
        X = np.hstack([base_mat, zs_matrix])
    else:
        X = base_mat
    return np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0), "default_order"


# ==============================================================================
# 5. ĐỌC ARTIFACTS MÔ HÌNH & CHẤM ĐIỂM THEO NGÔN NGỮ
# ==============================================================================


def _load_json_if_exists(path: Path) -> Optional[Dict[str, Any]]:
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
    return None


def _parse_bundle(path: Path) -> Tuple[Optional[Any], Dict[str, Any]]:
    """Đọc bundle `.joblib` (hỗ trợ cả dict v4/v4.1 lẫn sklearn estimator thuần v3)."""
    if not path.exists():
        return None, {}
    obj = joblib.load(str(path))
    if isinstance(obj, dict):
        pipe = obj.get("pipeline") or obj.get("model") or obj.get("classifier") or obj.get("estimator")
        temps = obj.get("temperatures") or obj.get("vi_temperatures") or obj.get("en_temperatures") or {}
        meta = {
            "feature_names": obj.get("feature_names"),
            "optimal_threshold": float(obj.get("optimal_threshold", obj.get("threshold", 0.5))),
            "temperatures": temps,
            "human_norm_stats": obj.get("human_norm_stats"),
            "has_phobert_v3_anchor": bool(obj.get("has_phobert_v3_anchor", False)),
            "use_cross_lm": bool(obj.get("use_cross_lm", False)),
            "is_dict_bundle": True,
        }
        return pipe, meta
    return obj, {
        "feature_names": None,
        "optimal_threshold": 0.5,
        "temperatures": {},
        "human_norm_stats": None,
        "has_phobert_v3_anchor": False,
        "use_cross_lm": False,
        "is_dict_bundle": False,
    }


def score_english_corpus(
    unique_texts: List[str],
    models_dir: Path,
    mode: str,
    device: torch.device,
    use_fp16: bool,
    batch_size: int,
    longformer_batch_size: int,
    threshold_override: Optional[float],
    skip_zeroshot: bool,
) -> Dict[str, Any]:
    """Chấm điểm tuần tự cho toàn bộ văn bản Tiếng Anh (giải phóng từng model để bảo vệ VRAM)."""
    print("\n" + "-" * 72, flush=True)
    print(f"  [PHA EN] Chấm {len(unique_texts):,} văn bản Tiếng Anh độc nhất ({mode})", flush=True)
    print("-" * 72, flush=True)

    missing_artifacts: List[str] = []

    # 1. Đọc metadata temperatures, weights & stacking bundle
    en_temp_json = _load_json_if_exists(models_dir / "en_temperature.json") or {}
    t_map = en_temp_json.get("temperatures", en_temp_json)
    temps = {
        "bert": max(0.2, float(t_map.get("bert", 1.0))),
        "roberta": max(0.2, float(t_map.get("roberta", 1.0))),
        "longformer": max(0.2, float(t_map.get("longformer", 1.0))),
    }

    weights_json = _load_json_if_exists(models_dir / "ensemble_weights.json") or {}
    w_dict = weights_json.get("weights", {})
    weights = np.array([
        float(w_dict.get("bert", 1.0 / 3.0)),
        float(w_dict.get("roberta", 1.0 / 3.0)),
        float(w_dict.get("longformer", 1.0 / 3.0)),
    ], dtype=np.float64)
    if weights.sum() > 0:
        weights = weights / weights.sum()

    v4_bundle_path = models_dir / "en_hybrid_stacking_v4.joblib"
    v3_bundle_path = models_dir / "stacking_meta_learner.joblib"

    stacking_pipe, bundle_meta = (None, {})
    bundle_source = None
    if mode == "v4_candidate":
        if v4_bundle_path.exists():
            stacking_pipe, bundle_meta = _parse_bundle(v4_bundle_path)
            bundle_source = str(v4_bundle_path.name)
            for k in ("bert", "roberta", "longformer"):
                if k in bundle_meta.get("temperatures", {}):
                    temps[k] = max(0.2, float(bundle_meta["temperatures"][k]))
        else:
            missing_artifacts.append("en_hybrid_stacking_v4.joblib")
            if v3_bundle_path.exists():
                stacking_pipe, bundle_meta = _parse_bundle(v3_bundle_path)
                bundle_source = f"{v3_bundle_path.name} (fallback)"
    else:
        if v3_bundle_path.exists():
            stacking_pipe, bundle_meta = _parse_bundle(v3_bundle_path)
            bundle_source = str(v3_bundle_path.name)

    print(
        f"  [*] Temperatures EN: BERT={temps['bert']:.4f}, "
        f"RoBERTa={temps['roberta']:.4f}, Longformer={temps['longformer']:.4f}",
        flush=True,
    )

    # 2. Suy luận tuần tự từng PLM Tiếng Anh (mỗi lần chỉ 1 model trên GPU)
    plm_specs = [
        ("bert", "bert_best.pt", "tokenizer_bert", "bert-base-uncased", 512, batch_size, True, False),
        ("roberta", "roberta_best.pt", "tokenizer_roberta", "roberta-base", 512, batch_size, False, False),
        ("longformer", "longformer_best.pt", "tokenizer_longformer", "allenai/longformer-base-4096", 1024, longformer_batch_size, False, True),
    ]

    plm_outputs: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    loaded_models: List[str] = []

    for mtype, ckpt_name, tok_dir, hf_name, max_len, bs, use_tti, use_ga in plm_specs:
        ckpt_path = models_dir / ckpt_name
        if not ckpt_path.exists():
            missing_artifacts.append(ckpt_name)
            plm_outputs[mtype] = (
                np.full(len(unique_texts), 0.5, dtype=np.float64),
                np.zeros(len(unique_texts), dtype=np.float64),
            )
            print(f"    [!] Thiếu checkpoint {ckpt_path}, gán mặc định P=0.5.", flush=True)
            continue

        model = _load_standard_plm(mtype, ckpt_path, device=device, use_fp16=use_fp16)
        tokenizer = _load_tokenizer_safe(models_dir, tok_dir, hf_name)
        loaded_models.append(mtype)
        probs, logits = run_single_model_on_texts(
            model=model,
            tokenizer=tokenizer,
            texts=unique_texts,
            device=device,
            use_fp16=use_fp16,
            max_length=max_len,
            batch_size=bs,
            temperature=temps[mtype],
            use_token_type_ids=use_tti,
            use_global_attention=use_ga,
            chunk_words=680 if mtype != "longformer" else 680,
            overlap_words=80,
            max_chunks=12,
            segment_pyvi=False,
            desc=f"EN-{mtype.upper()}",
        )
        plm_outputs[mtype] = (probs, logits)
        del model, tokenizer
        _release_cuda_memory()

    # 3. Tính xác suất Weighted Soft Voting & Hybrid Stacking
    pb = plm_outputs["bert"][0]
    pr = plm_outputs["roberta"][0]
    pl = plm_outputs["longformer"][0]
    p_weighted = weights[0] * pb + weights[1] * pr + weights[2] * pl

    zeroshot_status = "not_requested"
    strategy = "weighted_voting"
    final_probs = p_weighted
    threshold_used = 0.50

    if stacking_pipe is not None:
        feat_names = bundle_meta.get("feature_names")
        n_expected = getattr(stacking_pipe, "n_features_in_", None)
        needs_hybrid = (
            mode == "v4_candidate"
            and (bundle_meta.get("is_dict_bundle") or (n_expected is not None and n_expected > 3))
        )

        if needs_hybrid:
            zs_matrix, zs_names = None, None
            if not skip_zeroshot:
                zs_matrix, zs_names, zeroshot_status = extract_zeroshot_features_safe(
                    unique_texts, lang="en", device=device, use_fp16=use_fp16, batch_size=batch_size
                )
            else:
                zeroshot_status = "skipped_by_flag"

            X_hyb, align_status = build_hybrid_feature_matrix(
                lang="en",
                plm_outputs=plm_outputs,
                zs_matrix=zs_matrix,
                zs_names=zs_names,
                bundle_feature_names=feat_names,
                human_norm_stats=bundle_meta.get("human_norm_stats"),
            )
            if X_hyb is not None and (n_expected is None or X_hyb.shape[1] == n_expected):
                final_probs = stacking_pipe.predict_proba(X_hyb)[:, 1]
                strategy = f"hybrid_stacking_v4 ({bundle_source}, {align_status})"
                threshold_used = float(bundle_meta.get("optimal_threshold", 0.5))
            else:
                strategy = f"fallback_weighted_voting (shape/feature mismatch: {align_status}, expected={n_expected})"
                print(f"    [!] {strategy}", flush=True)
        else:
            # v3 Stacking 3 chiều: [p_bert, p_roberta, p_longformer]
            X_v3 = np.column_stack([pb, pr, pl])
            final_probs = stacking_pipe.predict_proba(X_v3)[:, 1]
            strategy = f"stacking_v3 ({bundle_source})"
            threshold_used = float(bundle_meta.get("optimal_threshold", 0.5))
    else:
        strategy = "fallback_weighted_voting (no stacking joblib)"

    if threshold_override is not None:
        threshold_used = float(threshold_override)

    print(f"  [v] Chiến lược EN: {strategy} | Threshold={threshold_used:.4f}", flush=True)

    return {
        "final_probs": final_probs,
        "individual_probs": {"bert": pb, "roberta": pr, "longformer": pl},
        "weighted_probs": p_weighted,
        "strategy": strategy,
        "threshold": threshold_used,
        "temperatures": temps,
        "weights": {"bert": float(weights[0]), "roberta": float(weights[1]), "longformer": float(weights[2])},
        "loaded_models": loaded_models,
        "missing_artifacts": missing_artifacts,
        "zeroshot_status": zeroshot_status,
        "bundle_source": bundle_source,
    }


def score_vietnamese_corpus(
    unique_texts: List[str],
    models_dir: Path,
    mode: str,
    device: torch.device,
    use_fp16: bool,
    batch_size: int,
    threshold_override: Optional[float],
    skip_zeroshot: bool,
) -> Dict[str, Any]:
    """Chấm điểm tuần tự cho toàn bộ văn bản Tiếng Việt (PhoBERT + XLM-R VI nếu có)."""
    print("\n" + "-" * 72, flush=True)
    print(f"  [PHA VI] Chấm {len(unique_texts):,} văn bản Tiếng Việt độc nhất ({mode})", flush=True)
    print("-" * 72, flush=True)

    missing_artifacts: List[str] = []

    phobert_temp_json = _load_json_if_exists(models_dir / "phobert_temperature.json") or {}
    phobert_v3_temp_json = _load_json_if_exists(models_dir / "phobert_v3_anchor_temperature.json") or {}
    xlmr_temp_json = _load_json_if_exists(models_dir / "xlmr_vi_temperature.json") or {}
    vi_temp_json = _load_json_if_exists(models_dir / "vi_temperature.json") or {}
    t_map = vi_temp_json.get("temperatures", vi_temp_json)
    temps = {
        "phobert": max(0.2, float(t_map.get("phobert", phobert_temp_json.get("temperature", 1.0)))),
        "phobert_v3": max(0.2, float(t_map.get("phobert_v3", phobert_v3_temp_json.get("temperature", 1.0)))),
        "xlmr": max(0.2, float(t_map.get("xlmr", xlmr_temp_json.get("temperature", 1.0)))),
    }

    v4_bundle_path = models_dir / "vi_hybrid_stacking_v4.joblib"
    stacking_pipe, bundle_meta = (None, {})
    bundle_source = None
    if mode == "v4_candidate":
        if v4_bundle_path.exists():
            stacking_pipe, bundle_meta = _parse_bundle(v4_bundle_path)
            bundle_source = str(v4_bundle_path.name)
            for k in ("phobert", "phobert_v3", "xlmr"):
                if k in bundle_meta.get("temperatures", {}):
                    temps[k] = max(0.2, float(bundle_meta["temperatures"][k]))
        else:
            missing_artifacts.append("vi_hybrid_stacking_v4.joblib")

    print(
        f"  [*] Temperatures VI: PhoBERT={temps['phobert']:.4f}, "
        f"PhoBERT_v3={temps['phobert_v3']:.4f}, XLM-R={temps['xlmr']:.4f}",
        flush=True,
    )

    plm_outputs: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    loaded_models: List[str] = []

    # 1. PhoBERT base v2 (+ PyVi)
    phobert_ckpt = models_dir / "phobert_best.pt"
    if phobert_ckpt.exists():
        model_pb = _load_standard_plm("phobert", phobert_ckpt, device=device, use_fp16=use_fp16)
        tok_pb = _load_tokenizer_safe(models_dir, "tokenizer_phobert", "vinai/phobert-base-v2")
        loaded_models.append("phobert")
        probs_pb, logits_pb = run_single_model_on_texts(
            model=model_pb,
            tokenizer=tok_pb,
            texts=unique_texts,
            device=device,
            use_fp16=use_fp16,
            max_length=256,
            batch_size=batch_size,
            temperature=temps["phobert"],
            chunk_words=175,
            overlap_words=30,
            max_chunks=24,
            segment_pyvi=True,
            desc="VI-PhoBERT",
        )
        plm_outputs["phobert"] = (probs_pb, logits_pb)
        del model_pb, tok_pb
        _release_cuda_memory()
    else:
        missing_artifacts.append("phobert_best.pt")
        plm_outputs["phobert"] = (
            np.full(len(unique_texts), 0.5, dtype=np.float64),
            np.zeros(len(unique_texts), dtype=np.float64),
        )
        print(f"    [!] Thiếu checkpoint {phobert_ckpt}, gán mặc định P=0.5.", flush=True)

    # 1b. PhoBERT v3 Anchor (nếu bundle v4.1 yêu cầu đặc trưng `p_phobert_v3`)
    req_feats = bundle_meta.get("feature_names") or []
    needs_v3_anchor = (
        mode == "v4_candidate"
        and (bundle_meta.get("has_phobert_v3_anchor") or any("phobert_v3" in str(f) or "v4_v3" in str(f) for f in req_feats))
    )
    if needs_v3_anchor:
        phobert_v3_ckpt = models_dir / "phobert_v3_anchor.pt"
        if not phobert_v3_ckpt.exists():
            phobert_v3_ckpt = OUTPUT_DIR / "backup_v3_stable" / "phobert_best.pt"
        if phobert_v3_ckpt.exists():
            model_pb3 = _load_standard_plm("phobert", phobert_v3_ckpt, device=device, use_fp16=use_fp16)
            tok_pb3 = _load_tokenizer_safe(models_dir, "tokenizer_phobert", "vinai/phobert-base-v2")
            loaded_models.append("phobert_v3_anchor")
            probs_pb3, logits_pb3 = run_single_model_on_texts(
                model=model_pb3,
                tokenizer=tok_pb3,
                texts=unique_texts,
                device=device,
                use_fp16=use_fp16,
                max_length=256,
                batch_size=batch_size,
                temperature=temps["phobert_v3"],
                chunk_words=175,
                overlap_words=30,
                max_chunks=24,
                segment_pyvi=True,
                desc="VI-PhoBERT-v3-Anchor",
            )
            plm_outputs["phobert_v3"] = (probs_pb3, logits_pb3)
            del model_pb3, tok_pb3
            _release_cuda_memory()
        else:
            missing_artifacts.append("phobert_v3_anchor.pt")
            print(f"    [!] Thiếu checkpoint PhoBERT v3 anchor: {phobert_v3_ckpt}", flush=True)

    # 2. XLM-RoBERTa VI (nếu có trong v4_candidate)
    xlmr_ckpt = models_dir / "xlmr_vi_best.pt"
    has_xlmr = xlmr_ckpt.exists()
    if has_xlmr:
        model_xr, xlmr_hf_name = _load_xlmr_vi_model(xlmr_ckpt, device=device, use_fp16=use_fp16)
        tok_xr = _load_tokenizer_safe(models_dir, "tokenizer_xlmr_vi", xlmr_hf_name)
        loaded_models.append("xlmr")
        probs_xr, logits_xr = run_single_model_on_texts(
            model=model_xr,
            tokenizer=tok_xr,
            texts=unique_texts,
            device=device,
            use_fp16=use_fp16,
            max_length=512,
            batch_size=batch_size,
            temperature=temps["xlmr"],
            chunk_words=320,
            overlap_words=45,
            max_chunks=16,
            segment_pyvi=False,
            desc="VI-XLM-RoBERTa",
        )
        plm_outputs["xlmr"] = (probs_xr, logits_xr)
        del model_xr, tok_xr
        _release_cuda_memory()
    else:
        if mode == "v4_candidate":
            missing_artifacts.append("xlmr_vi_best.pt")
        plm_outputs["xlmr"] = (
            plm_outputs["phobert"][0].copy(),
            plm_outputs["phobert"][1].copy(),
        )

    # 3. Hợp nhất VI Hybrid Stacking hoặc fallback
    pp = plm_outputs["phobert"][0]
    px = plm_outputs["xlmr"][0]
    zeroshot_status = "not_requested"
    threshold_used = 0.50
    final_probs = pp
    strategy = "phobert_only"

    if mode == "v4_candidate" and stacking_pipe is not None:
        feat_names = bundle_meta.get("feature_names")
        n_expected = getattr(stacking_pipe, "n_features_in_", None)
        zs_matrix, zs_names = None, None
        en_zs_matrix, en_zs_names = None, None
        needs_cross_lm = bool(bundle_meta.get("use_cross_lm")) or any(
            str(f).startswith("x_") or str(f).startswith("en_") for f in (feat_names or [])
        )
        if not skip_zeroshot:
            zs_matrix, zs_names, zeroshot_status = extract_zeroshot_features_safe(
                unique_texts, lang="vi", device=device, use_fp16=use_fp16, batch_size=min(batch_size, 8)
            )
            if needs_cross_lm:
                en_zs_matrix, en_zs_names, _ = extract_zeroshot_features_safe(
                    unique_texts, lang="en", device=device, use_fp16=use_fp16, batch_size=min(batch_size, 8)
                )
        else:
            zeroshot_status = "skipped_by_flag"

        X_hyb, align_status = build_hybrid_feature_matrix(
            lang="vi",
            plm_outputs=plm_outputs,
            zs_matrix=zs_matrix,
            zs_names=zs_names,
            bundle_feature_names=feat_names,
            human_norm_stats=bundle_meta.get("human_norm_stats"),
            en_zs_matrix=en_zs_matrix,
            en_zs_names=en_zs_names,
        )
        if X_hyb is not None and (n_expected is None or X_hyb.shape[1] == n_expected):
            final_probs = stacking_pipe.predict_proba(X_hyb)[:, 1]
            prefix = "dual_plm_hybrid_stacking_v4" if has_xlmr else "fallback_phobert_hybrid_stacking_v4"
            strategy = f"{prefix} ({bundle_source}, {align_status})"
            threshold_used = float(bundle_meta.get("optimal_threshold", 0.5))
        else:
            final_probs = 0.5 * (pp + px) if has_xlmr else pp
            strategy = (
                f"fallback_dual_plm_mean (mismatch: {align_status}, expected={n_expected})"
                if has_xlmr
                else f"fallback_phobert_only (mismatch: {align_status}, expected={n_expected})"
            )
            print(f"    [!] {strategy}", flush=True)
    elif has_xlmr:
        final_probs = 0.5 * (pp + px)
        strategy = "fallback_dual_plm_mean (no vi_hybrid_stacking_v4.joblib)"
    else:
        final_probs = pp
        strategy = "phobert_v3_single_plm" if mode == "v3_baseline" else "fallback_phobert_only"

    if threshold_override is not None:
        threshold_used = float(threshold_override)

    print(f"  [v] Chiến lược VI: {strategy} | Threshold={threshold_used:.4f}", flush=True)

    indiv = {"phobert": pp}
    if has_xlmr:
        indiv["xlmr"] = px

    return {
        "final_probs": final_probs,
        "individual_probs": indiv,
        "strategy": strategy,
        "threshold": threshold_used,
        "temperatures": temps,
        "has_xlmr": has_xlmr,
        "loaded_models": loaded_models,
        "missing_artifacts": missing_artifacts,
        "zeroshot_status": zeroshot_status,
        "bundle_source": bundle_source,
    }


# ==============================================================================
# 6. TỔNG HỢP CHỈ SỐ, PHÂN TÍCH LỖI THEO DOMAIN/GENRE & KIỂM ĐỊNH CỔNG
# ==============================================================================


def build_domain_error_rows(
    split_name: str,
    language: str,
    family: str,
    scenario: str,
    groups: List[str],
    y_true: np.ndarray,
    probs: np.ndarray,
    threshold: float,
) -> List[Dict[str, Any]]:
    """Thống kê lỗi chi tiết theo từng domain / genre để phục vụ Vòng lặp Tự Chữa Lành."""
    df_tmp = pd.DataFrame({
        "group": groups,
        "y_true": np.asarray(y_true, dtype=int),
        "prob": np.asarray(probs, dtype=float),
    })
    rows: List[Dict[str, Any]] = []
    for grp, sub in df_tmp.groupby("group", sort=True):
        m = compute_binary_metrics(sub["y_true"].values, sub["prob"].values, threshold=threshold)
        rows.append({
            "split": split_name,
            "language": language,
            "family": family,
            "scenario": scenario,
            "domain_or_genre": str(grp),
            "n_samples": m["n_samples"],
            "n_human": m["n_human"],
            "n_ai": m["n_ai"],
            "accuracy": m["accuracy"],
            "recall": m["recall"],
            "fpr": m["fpr"],
            "fnr": m["fnr"],
            "fp_count": m["fp"],
            "fn_count": m["fn"],
            "mean_prob_ai": m["mean_prob_ai"],
            "mean_prob_human": m["mean_prob_human"],
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Kiểm toán Cổng Thăng Hạng VeriText AI v4 trên 100% Full Test & Unseen Holdout (Qwen2.5 + Phi-3.5)"
    )
    parser.add_argument("--mode", choices=["v3_baseline", "v4_candidate"], default="v4_candidate")
    parser.add_argument("--models_dir", type=str, default=None, help="Thư mục chứa checkpoint & stacking bundle")
    parser.add_argument("--en_test", type=str, default=str(DATA_DIR / "english_v2_test.csv"))
    parser.add_argument("--vi_test", type=str, default=str(DATA_DIR / "vietnamese_v3_test.csv"))
    parser.add_argument("--toefl_test", type=str, default=str(DATA_DIR / "toefl_dataset.csv"))
    parser.add_argument("--holdout_dir", type=str, default=str(DATA_DIR / "unseen_holdout"))
    parser.add_argument("--output_json", type=str, default=None)
    parser.add_argument("--error_csv", type=str, default=None)
    parser.add_argument("--batch_size", type=int, default=16)
    parser.add_argument("--longformer_batch_size", type=int, default=4)
    parser.add_argument("--device", type=str, default=None)
    parser.add_argument("--no_fp16", action="store_true")
    parser.add_argument("--threshold_en", type=float, default=None)
    parser.add_argument("--threshold_vi", type=float, default=None)
    parser.add_argument("--skip_zeroshot", action="store_true")
    args = parser.parse_args()

    # Phân giải thư mục models_dir & output
    if args.models_dir:
        models_dir = Path(args.models_dir).resolve()
    elif args.mode == "v3_baseline":
        backup_dir = OUTPUT_DIR / "backup_v3_stable"
        models_dir = backup_dir if backup_dir.is_dir() else OUTPUT_DIR
    else:
        models_dir = OUTPUT_DIR / "v4_candidate"

    out_json = Path(args.output_json).resolve() if args.output_json else (OUTPUT_DIR / f"full_unseen_gate_{args.mode}.json")
    out_err_csv = Path(args.error_csv).resolve() if args.error_csv else (OUTPUT_DIR / f"full_unseen_gate_{args.mode}_errors.csv")
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_err_csv.parent.mkdir(parents=True, exist_ok=True)

    device = torch.device(args.device) if args.device else torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_fp16 = (not args.no_fp16) and (device.type == "cuda")

    print("=" * 82, flush=True)
    print(f"  VERITEXT AI — KIỂM TOÁN CỔNG THĂNG HẠNG FULL DATASET ({args.mode.upper()})", flush=True)
    print("=" * 82, flush=True)
    print(f"  [*] Models Dir : {models_dir}", flush=True)
    print(f"  [*] Device     : {device} | FP16: {use_fp16} | Batch: {args.batch_size} (LF={args.longformer_batch_size})", flush=True)

    # --------------------------------------------------------------------------
    # BƯỚC 1: NẠP 100% TẬP DỮ LIỆU GỐC & UNSEEN HOLDOUT
    # --------------------------------------------------------------------------
    en_base_df = load_base_dataset(Path(args.en_test), "en", "english_v2_test")
    vi_base_df = load_base_dataset(Path(args.vi_test), "vi", "vietnamese_v3_test")
    toefl_df = load_base_dataset(Path(args.toefl_test), "en", "toefl_dataset")
    holdout_dir = Path(args.holdout_dir)

    print(
        f"  [*] Đã nạp 100% tập chuẩn: EN={len(en_base_df):,}, VI={len(vi_base_df):,}, TOEFL={len(toefl_df):,}",
        flush=True,
    )

    holdout_parsed: Dict[Tuple[str, str], Optional[Dict[str, Any]]] = {}
    missing_holdout_files: List[str] = []
    for fam in UNSEEN_FAMILIES:
        for lang, b_df in (("en", en_base_df), ("vi", vi_base_df)):
            fpath = holdout_dir / f"{lang}_test_holdout_{fam}.csv"
            if fpath.exists():
                parsed = parse_holdout_csv(fpath, b_df, lang=lang, family=fam)
                holdout_parsed[(fam, lang)] = parsed
                print(
                    f"  [v] Holdout {lang.upper()} / {fam}: S1={len(parsed['s1_df']):,}, "
                    f"S2={len(parsed['s2_df']):,} (skipped_empty={parsed['skipped_empty']})",
                    flush=True,
                )
            else:
                holdout_parsed[(fam, lang)] = None
                missing_holdout_files.append(str(fpath))
                print(f"  [!] Thiếu tệp holdout: {fpath}", flush=True)

    # Gom tất cả văn bản duy nhất theo từng ngôn ngữ để suy luận đúng 1 lần / văn bản
    en_all_texts: List[str] = (
        en_base_df["text"].tolist()
        + toefl_df["text"].tolist()
        + [
            t
            for fam in UNSEEN_FAMILIES
            if holdout_parsed[(fam, "en")] is not None
            for t in (
                holdout_parsed[(fam, "en")]["s1_df"]["text"].tolist()
                + holdout_parsed[(fam, "en")]["s2_df"]["text"].tolist()
            )
        ]
    )
    en_unique_texts = list(dict.fromkeys(en_all_texts))

    vi_all_texts: List[str] = vi_base_df["text"].tolist() + [
        t
        for fam in UNSEEN_FAMILIES
        if holdout_parsed[(fam, "vi")] is not None
        for t in (
            holdout_parsed[(fam, "vi")]["s1_df"]["text"].tolist()
            + holdout_parsed[(fam, "vi")]["s2_df"]["text"].tolist()
        )
    ]
    vi_unique_texts = list(dict.fromkeys(vi_all_texts))

    t_start = time.time()

    # --------------------------------------------------------------------------
    # BƯỚC 2: CHẠY PHA EN, GIẢI PHÓNG VRAM, SAU ĐÓ CHẠY PHA VI
    # --------------------------------------------------------------------------
    en_res = score_english_corpus(
        unique_texts=en_unique_texts,
        models_dir=models_dir,
        mode=args.mode,
        device=device,
        use_fp16=use_fp16,
        batch_size=args.batch_size,
        longformer_batch_size=args.longformer_batch_size,
        threshold_override=args.threshold_en,
        skip_zeroshot=args.skip_zeroshot,
    )
    en_prob_map = dict(zip(en_unique_texts, en_res["final_probs"]))
    en_indiv_maps = {m: dict(zip(en_unique_texts, arr)) for m, arr in en_res["individual_probs"].items()}

    _release_cuda_memory()

    vi_res = score_vietnamese_corpus(
        unique_texts=vi_unique_texts,
        models_dir=models_dir,
        mode=args.mode,
        device=device,
        use_fp16=use_fp16,
        batch_size=args.batch_size,
        threshold_override=args.threshold_vi,
        skip_zeroshot=args.skip_zeroshot,
    )
    vi_prob_map = dict(zip(vi_unique_texts, vi_res["final_probs"]))
    vi_indiv_maps = {m: dict(zip(vi_unique_texts, arr)) for m, arr in vi_res["individual_probs"].items()}

    _release_cuda_memory()
    total_eval_sec = round(time.time() - t_start, 2)

    # --------------------------------------------------------------------------
    # BƯỚC 3: TÍNH METRIC TOÀN BỘ CÁC TẬP & CÁC CỔNG THĂNG HẠNG
    # --------------------------------------------------------------------------
    th_en = en_res["threshold"]
    th_vi = vi_res["threshold"]
    gates: Dict[str, Dict[str, Any]] = {}
    error_rows: List[Dict[str, Any]] = []

    def _lookup_probs(df: pd.DataFrame, pmap: Dict[str, float]) -> np.ndarray:
        return np.array([float(pmap[t]) for t in df["text"].tolist()], dtype=np.float64)

    # 3.1. Base EN, Base VI, TOEFL
    en_base_probs = _lookup_probs(en_base_df, en_prob_map)
    en_base_metrics = compute_binary_metrics(en_base_df["label"].values, en_base_probs, threshold=th_en)
    en_base_metrics["individual_models"] = {
        m: compute_binary_metrics(en_base_df["label"].values, _lookup_probs(en_base_df, mmap), threshold=0.5)
        for m, mmap in en_indiv_maps.items()
    }
    error_rows.extend(build_domain_error_rows(
        "en_base", "en", "base", "in_domain",
        en_base_df["group"].tolist(), en_base_df["label"].values, en_base_probs, th_en
    ))

    vi_base_probs = _lookup_probs(vi_base_df, vi_prob_map)
    vi_base_metrics = compute_binary_metrics(vi_base_df["label"].values, vi_base_probs, threshold=th_vi)
    vi_base_metrics["individual_models"] = {
        m: compute_binary_metrics(vi_base_df["label"].values, _lookup_probs(vi_base_df, mmap), threshold=0.5)
        for m, mmap in vi_indiv_maps.items()
    }
    error_rows.extend(build_domain_error_rows(
        "vi_base", "vi", "base", "in_domain",
        vi_base_df["group"].tolist(), vi_base_df["label"].values, vi_base_probs, th_vi
    ))

    toefl_probs = _lookup_probs(toefl_df, en_prob_map)
    toefl_metrics = compute_binary_metrics(toefl_df["label"].values, toefl_probs, threshold=th_en)
    toefl_metrics["individual_models"] = {
        m: compute_binary_metrics(toefl_df["label"].values, _lookup_probs(toefl_df, mmap), threshold=0.5)
        for m, mmap in en_indiv_maps.items()
    }
    error_rows.extend(build_domain_error_rows(
        "toefl_zero_shot", "en", "toefl", "zero_shot",
        toefl_df["group"].tolist(), toefl_df["label"].values, toefl_probs, th_en
    ))

    gates["en_base"] = {
        "passed": bool(
            en_base_metrics["accuracy"] >= GATE_THRESHOLDS["en_base_accuracy"]
            and en_base_metrics["fpr"] <= GATE_THRESHOLDS["en_base_fpr"]
        ),
        "criteria": f"Acc >= {GATE_THRESHOLDS['en_base_accuracy']*100:.2f}% & FPR <= {GATE_THRESHOLDS['en_base_fpr']*100:.2f}%",
        "accuracy": en_base_metrics["accuracy"],
        "fpr": en_base_metrics["fpr"],
    }
    gates["vi_base"] = {
        "passed": bool(
            vi_base_metrics["accuracy"] >= GATE_THRESHOLDS["vi_base_accuracy"]
            and vi_base_metrics["fpr"] <= GATE_THRESHOLDS["vi_base_fpr"]
        ),
        "criteria": f"Acc >= {GATE_THRESHOLDS['vi_base_accuracy']*100:.2f}% & FPR <= {GATE_THRESHOLDS['vi_base_fpr']*100:.2f}%",
        "accuracy": vi_base_metrics["accuracy"],
        "fpr": vi_base_metrics["fpr"],
    }
    gates["toefl_zero_shot"] = {
        "passed": bool(toefl_metrics["accuracy"] >= GATE_THRESHOLDS["toefl_accuracy"]),
        "criteria": f"Acc >= {GATE_THRESHOLDS['toefl_accuracy']*100:.2f}%",
        "accuracy": toefl_metrics["accuracy"],
    }

    # 3.2. Unseen Holdout per family & language
    en_human_mask = en_base_df["label"].values == 0
    en_human_probs = en_base_probs[en_human_mask]
    vi_human_mask = vi_base_df["label"].values == 0
    vi_human_probs = vi_base_probs[vi_human_mask]

    unseen_results: Dict[str, Dict[str, Any]] = {}
    for fam in UNSEEN_FAMILIES:
        unseen_results[fam] = {}
        for lang in ("en", "vi"):
            parsed = holdout_parsed[(fam, lang)]
            if parsed is None:
                unseen_results[fam][lang] = {"status": "MISSING", "path": str(holdout_dir / f"{lang}_test_holdout_{fam}.csv")}
                gates[f"{lang}_{fam}_s1_paraphrase"] = {"passed": False, "status": "MISSING"}
                gates[f"{lang}_{fam}_s2_rewrite"] = {"passed": False, "status": "MISSING"}
                continue

            pmap = en_prob_map if lang == "en" else vi_prob_map
            imaps = en_indiv_maps if lang == "en" else vi_indiv_maps
            th = th_en if lang == "en" else th_vi
            h_probs = en_human_probs if lang == "en" else vi_human_probs
            h_labels = np.zeros(len(h_probs), dtype=int)

            # Scenario 1: AI -> Unseen Paraphrase
            s1_df = parsed["s1_df"]
            s1_probs = _lookup_probs(s1_df, pmap) if len(s1_df) > 0 else np.array([], dtype=np.float64)
            s1_only = compute_binary_metrics(np.ones(len(s1_probs), dtype=int), s1_probs, threshold=th)
            s1_bal = compute_binary_metrics(
                np.concatenate([h_labels, np.ones(len(s1_probs), dtype=int)]),
                np.concatenate([h_probs, s1_probs]),
                threshold=th,
            )
            if len(s1_df) > 0:
                error_rows.extend(build_domain_error_rows(
                    f"{lang}_{fam}_s1_paraphrase", lang, fam, "s1_paraphrase_ai",
                    s1_df["group"].tolist(), np.ones(len(s1_df), dtype=int), s1_probs, th
                ))

            # Scenario 2: Human -> Unseen Rewrite
            s2_df = parsed["s2_df"]
            s2_probs = _lookup_probs(s2_df, pmap) if len(s2_df) > 0 else np.array([], dtype=np.float64)
            s2_only = compute_binary_metrics(np.ones(len(s2_probs), dtype=int), s2_probs, threshold=th)
            s2_bal = compute_binary_metrics(
                np.concatenate([h_labels, np.ones(len(s2_probs), dtype=int)]),
                np.concatenate([h_probs, s2_probs]),
                threshold=th,
            )
            if len(s2_df) > 0:
                error_rows.extend(build_domain_error_rows(
                    f"{lang}_{fam}_s2_rewrite", lang, fam, "s2_rewrite_human",
                    s2_df["group"].tolist(), np.ones(len(s2_df), dtype=int), s2_probs, th
                ))

            # Thống kê từng mô hình con
            indiv_unseen = {}
            b_df_ref = en_base_df if lang == "en" else vi_base_df
            h_df_ref = b_df_ref[b_df_ref["label"] == 0]
            for m, mmap in imaps.items():
                mh = _lookup_probs(h_df_ref, mmap)
                ms1 = _lookup_probs(s1_df, mmap) if len(s1_df) > 0 else np.array([])
                ms2 = _lookup_probs(s2_df, mmap) if len(s2_df) > 0 else np.array([])
                indiv_unseen[m] = {
                    "s1_recall": round(float(np.mean(ms1 >= 0.5)), 6) if len(ms1) else None,
                    "s1_auc": compute_binary_metrics(
                        np.concatenate([np.zeros(len(mh)), np.ones(len(ms1))]),
                        np.concatenate([mh, ms1]), 0.5
                    )["auc"] if len(ms1) else None,
                    "s2_recall": round(float(np.mean(ms2 >= 0.5)), 6) if len(ms2) else None,
                    "s2_balanced_acc": compute_binary_metrics(
                        np.concatenate([np.zeros(len(mh)), np.ones(len(ms2))]),
                        np.concatenate([mh, ms2]), 0.5
                    )["balanced_accuracy"] if len(ms2) else None,
                    "s2_auc": compute_binary_metrics(
                        np.concatenate([np.zeros(len(mh)), np.ones(len(ms2))]),
                        np.concatenate([mh, ms2]), 0.5
                    )["auc"] if len(ms2) else None,
                }

            s1_pass = bool(len(s1_df) > 0 and s1_only["recall"] >= GATE_THRESHOLDS["unseen_s1_recall"])
            s2_pass = bool(
                len(s2_df) > 0
                and s2_only["recall"] >= GATE_THRESHOLDS["unseen_s2_recall"]
                and s2_bal["balanced_accuracy"] >= GATE_THRESHOLDS["unseen_s2_balanced_acc"]
            )

            gates[f"{lang}_{fam}_s1_paraphrase"] = {
                "passed": s1_pass,
                "status": "EVALUATED",
                "criteria": f"Recall >= {GATE_THRESHOLDS['unseen_s1_recall']*100:.2f}%",
                "recall": s1_only["recall"],
                "balanced_accuracy": s1_bal["balanced_accuracy"],
            }
            gates[f"{lang}_{fam}_s2_rewrite"] = {
                "passed": s2_pass,
                "status": "EVALUATED",
                "criteria": (
                    f"Recall >= {GATE_THRESHOLDS['unseen_s2_recall']*100:.2f}% & "
                    f"Balanced Acc >= {GATE_THRESHOLDS['unseen_s2_balanced_acc']*100:.2f}%"
                ),
                "recall": s2_only["recall"],
                "balanced_accuracy": s2_bal["balanced_accuracy"],
            }

            unseen_results[fam][lang] = {
                "status": "EVALUATED",
                "path": parsed["path"],
                "skipped_empty": parsed["skipped_empty"],
                "scenario_1_paraphrase_ai": {
                    "n_samples": s1_only["n_samples"],
                    "recall": s1_only["recall"],
                    "mean_prob_ai": s1_only["mean_prob_ai"],
                    "balanced_accuracy_vs_human": s1_bal["balanced_accuracy"],
                    "accuracy_vs_human": s1_bal["accuracy"],
                    "f1_vs_human": s1_bal["f1"],
                    "auc_vs_human": s1_bal["auc"],
                    "fpr_human": s1_bal["fpr"],
                    "passed": s1_pass,
                },
                "scenario_2_rewrite_human": {
                    "n_samples": s2_only["n_samples"],
                    "recall": s2_only["recall"],
                    "mean_prob_ai": s2_only["mean_prob_ai"],
                    "balanced_accuracy_vs_human": s2_bal["balanced_accuracy"],
                    "accuracy_vs_human": s2_bal["accuracy"],
                    "f1_vs_human": s2_bal["f1"],
                    "auc_vs_human": s2_bal["auc"],
                    "fpr_human": s2_bal["fpr"],
                    "passed": s2_pass,
                },
                "individual_models": indiv_unseen,
            }

    all_gates_passed = all(g["passed"] for g in gates.values())
    evaluated_gates = [g for g in gates.values() if g.get("status", "EVALUATED") == "EVALUATED"]
    evaluated_gates_passed = bool(evaluated_gates and all(g["passed"] for g in evaluated_gates))

    # Xuất bảng lỗi CSV sắp xếp ưu tiên các miền lỗi cao nhất lên đầu
    err_df = pd.DataFrame(error_rows)
    if len(err_df) > 0:
        err_df = err_df.sort_values(by=["split", "fnr", "fpr", "domain_or_genre"], ascending=[True, False, False, True])
    err_df.to_csv(out_err_csv, index=False, encoding="utf-8-sig")

    # Tóm tắt top miền yếu nhất ở các kịch bản Unseen để hỗ trợ Tự Chữa Lành
    worst_domains: List[Dict[str, Any]] = []
    if len(err_df) > 0:
        unseen_err = err_df[err_df["scenario"].isin(["s1_paraphrase_ai", "s2_rewrite_human"])].copy()
        if len(unseen_err) > 0:
            unseen_err = unseen_err[unseen_err["n_samples"] >= 5].sort_values(by="recall", ascending=True)
            worst_domains = unseen_err.head(12).to_dict("records")

    report = {
        "mode": args.mode,
        "models_dir": str(models_dir),
        "device": str(device),
        "use_fp16": use_fp16,
        "evaluation_time_sec": total_eval_sec,
        "all_gates_passed": all_gates_passed,
        "evaluated_gates_passed": evaluated_gates_passed,
        "missing_holdout_files": missing_holdout_files,
        "gate_thresholds": GATE_THRESHOLDS,
        "gates": gates,
        "pipeline_status": {
            "en": {
                "strategy": en_res["strategy"],
                "threshold": en_res["threshold"],
                "loaded_models": en_res["loaded_models"],
                "missing_artifacts": en_res["missing_artifacts"],
                "zeroshot_status": en_res["zeroshot_status"],
                "bundle_source": en_res["bundle_source"],
                "temperatures": en_res["temperatures"],
                "weights": en_res["weights"],
            },
            "vi": {
                "strategy": vi_res["strategy"],
                "threshold": vi_res["threshold"],
                "has_xlmr": vi_res["has_xlmr"],
                "loaded_models": vi_res["loaded_models"],
                "missing_artifacts": vi_res["missing_artifacts"],
                "zeroshot_status": vi_res["zeroshot_status"],
                "bundle_source": vi_res["bundle_source"],
                "temperatures": vi_res["temperatures"],
            },
        },
        "base_benchmarks": {
            "english_v2_test": en_base_metrics,
            "vietnamese_v3_test": vi_base_metrics,
            "toefl_zero_shot": toefl_metrics,
        },
        "unseen_holdout": unseen_results,
        "worst_unseen_domains": worst_domains,
        "error_csv_path": str(out_err_csv),
    }

    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # --------------------------------------------------------------------------
    # BƯỚC 4: IN BẢNG TỔNG HỢP PASS / FAIL CỔNG THĂNG HẠNG
    # --------------------------------------------------------------------------
    print("\n" + "=" * 82, flush=True)
    print(f"  BẢNG TỔNG HỢP CỔNG THĂNG HẠNG ({args.mode.upper()}) — {total_eval_sec:.1f}s", flush=True)
    print("=" * 82, flush=True)
    print(f"{'Cổng Kiểm Định':<28} | {'Kết Quả Thực Tế':<38} | {'Trạng Thái'}", flush=True)
    print("-" * 82, flush=True)

    def _pf(ok: bool, status: str = "EVALUATED") -> str:
        if status == "MISSING":
            return "MISSING"
        return "PASS" if ok else "FAIL"

    print(
        f"{'1. EN Base (1.200)':<28} | "
        f"Acc={en_base_metrics['accuracy']*100:5.2f}% FPR={en_base_metrics['fpr']*100:4.2f}% AUC={en_base_metrics['auc']*100:5.2f}% | "
        f"{_pf(gates['en_base']['passed'])}",
        flush=True,
    )
    print(
        f"{'2. VI Base (2.250)':<28} | "
        f"Acc={vi_base_metrics['accuracy']*100:5.2f}% FPR={vi_base_metrics['fpr']*100:4.2f}% AUC={vi_base_metrics['auc']*100:5.2f}% | "
        f"{_pf(gates['vi_base']['passed'])}",
        flush=True,
    )
    print(
        f"{'3. TOEFL Zero-Shot (252)':<28} | "
        f"Acc={toefl_metrics['accuracy']*100:5.2f}% Rec={toefl_metrics['recall']*100:5.2f}% AUC={toefl_metrics['auc']*100:5.2f}% | "
        f"{_pf(gates['toefl_zero_shot']['passed'])}",
        flush=True,
    )

    for fam in UNSEEN_FAMILIES:
        for lang in ("en", "vi"):
            u = unseen_results[fam][lang]
            g1 = gates[f"{lang}_{fam}_s1_paraphrase"]
            g2 = gates[f"{lang}_{fam}_s2_rewrite"]
            if u["status"] == "MISSING":
                print(f"{f'4. {lang.upper()} {fam} S1 Paraphrase':<28} | {'(Chưa có tệp holdout)':<38} | MISSING", flush=True)
                print(f"{f'5. {lang.upper()} {fam} S2 Rewrite':<28} | {'(Chưa có tệp holdout)':<38} | MISSING", flush=True)
                continue
            s1 = u["scenario_1_paraphrase_ai"]
            s2 = u["scenario_2_rewrite_human"]
            s1_str = f"Rec={s1['recall']*100:5.2f}% Bal={s1['balanced_accuracy_vs_human']*100:5.2f}% AUC={(s1['auc_vs_human'] or 0)*100:5.2f}%"
            s2_str = f"Rec={s2['recall']*100:5.2f}% Bal={s2['balanced_accuracy_vs_human']*100:5.2f}% AUC={(s2['auc_vs_human'] or 0)*100:5.2f}%"
            print(f"{f'4. {lang.upper()} {fam} S1 Paraphrase':<28} | {s1_str:<38} | {_pf(g1['passed'])}", flush=True)
            print(f"{f'5. {lang.upper()} {fam} S2 Rewrite':<28} | {s2_str:<38} | {_pf(g2['passed'])}", flush=True)

    print("-" * 82, flush=True)
    print(f"  ==> ALL GATES PASSED (100%): {all_gates_passed} | EVALUATED GATES PASSED: {evaluated_gates_passed}", flush=True)
    print(f"  [v] JSON Báo Cáo : {out_json}", flush=True)
    print(f"  [v] CSV Lỗi Miền : {out_err_csv}", flush=True)
    print("=" * 82, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
