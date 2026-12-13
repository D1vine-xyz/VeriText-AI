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
- Chỉ bản v4 dùng đúng ngưỡng đã lưu và đủ 11 cổng mới có thể xác nhận thăng hạng.
"""

import argparse
import gc
import hashlib
import json
import sys
import time
from contextlib import nullcontext
from io import StringIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from huggingface_hub import try_to_load_from_cache
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from transformers import AutoTokenizer

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent
DATA_DIR = CURRENT_DIR / "data"
OUTPUT_DIR = CURRENT_DIR / "output"

if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from models import _find_local_hf_snapshot, build_model  # noqa: E402
from zero_shot_features import ZeroShotFeatureExtractor  # noqa: E402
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

UNSEEN_MODELS = {"qwen25": "Qwen/Qwen2.5-1.5B-Instruct", "phi35": "microsoft/Phi-3.5-mini-instruct"}
UNSEEN_FAMILIES = tuple(UNSEEN_MODELS)
BASE_COUNTS = {
    "english_v2_test": ("en", 600, 600),
    "vietnamese_v3_test": ("vi", 1126, 1124),
    "toefl_dataset": ("en", 126, 126),
}

# Bộ kiểm định đã dùng cho v3 và v4. Khóa theo nội dung, độc lập tên tệp và thư mục.
BENCHMARK_SHA256 = {
    "english_v2_test": "9ac2784cc3ffc457742f422fe75c6f0f2403acdad8fcd22ff465078a2354c939",
    "vietnamese_v3_test": "73de1b25832e377eb5350f3dea319b3312e4303afaf57303146d6e6e5661ed9d",
    "toefl_dataset": "d020cb1fea06e4db9aaff142103e2b34411fb35bed7ef2ff1b8876d84b687718",
    "en_test_holdout_qwen25": "dc3639a8c4cf49e0c08a4eb8f2fca43c7488194791c9026a1565b6d7e91072d9",
    "en_test_holdout_phi35": "0511418dfbf9e8d454c80b282f87b3dbc638c7f29be37aec31091e9078aaae71",
    "vi_test_holdout_qwen25": "ca282f2a61c3fad6d51cc875ab14c8a7a59778e66ee3f38a9c5121a02057c6a9",
    "vi_test_holdout_phi35": "11cc9d3c2bfe8ad17ad1bd5377f14c2cc8306755fcee2fbf330ea70267988637",
}

# Danh sách đóng gói v4. Nhiệt độ của ba PLM EN nằm trong en_temperature.json.
V4_FILES = (
    "bert_best.pt", "roberta_best.pt", "longformer_best.pt",
    "phobert_best.pt", "phobert_v3_anchor.pt", "xlmr_vi_best.pt",
    "en_hybrid_stacking_v4.joblib", "vi_hybrid_stacking_v4.joblib", "stacking_meta_learner.joblib",
    "ensemble_weights.json", "vi_ensemble_weights.json", "en_temperature.json",
    "phobert_temperature.json", "phobert_v3_anchor_temperature.json", "xlmr_vi_temperature.json",
)
V4_BACKBONES = {
    "bert": "bert-base-uncased", "roberta": "roberta-base", "longformer": "allenai/longformer-base-4096",
    "phobert": "vinai/phobert-base-v2", "xlmr_vi": "xlm-roberta-base",
}


def _sha256_file(path: Path) -> str:
    """Băm nhị phân theo luồng, không giải tuần tự checkpoint hoặc nạp toàn bộ vào RAM."""
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"Tệp mô hình thiếu hoặc rỗng: {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _candidate_files(models_dir: Path) -> Dict[str, Path]:
    files = {name: models_dir / name for name in V4_FILES}
    for backbone in V4_BACKBONES:
        directory = models_dir / f"tokenizer_{backbone}"
        required = ("vocab.txt", "bpe.codes") if backbone == "phobert" else ("tokenizer.json",)
        for name in ("tokenizer_config.json", *required):
            if not (directory / name).is_file():
                raise FileNotFoundError(directory / name)
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                files[path.relative_to(models_dir).as_posix()] = path
    return files


def _reference_files() -> Dict[str, Path]:
    """Chỉ tra đúng config PLM và hai GPT-2 dùng để trích Zero-Shot, không quét cache."""
    files = {}
    for repo in (*V4_BACKBONES.values(), *ZeroShotFeatureExtractor.DEFAULT_LM_BY_LANG.values()):
        cached = try_to_load_from_cache(repo, "config.json")
        if Path(repo).is_dir():
            directory = Path(repo)
        elif isinstance(cached, str):
            directory = Path(cached).parent
        else:
            # PhoBERT có thể còn snapshot cục bộ dù refs/main không trỏ đến nó.
            snapshot = _find_local_hf_snapshot(repo) if repo in V4_BACKBONES.values() else None
            if not snapshot:
                raise FileNotFoundError(f"Thiếu config.json cục bộ của {repo}.")
            directory = Path(snapshot)

        files[f"{repo}/config.json"] = directory / "config.json"
        if repo in V4_BACKBONES.values():
            continue
        weights = "model.safetensors" if (directory / "model.safetensors").is_file() else "pytorch_model.bin"
        files[f"{repo}/{weights}"] = directory / weights
        vocab = ("tokenizer.json",) if (directory / "tokenizer.json").is_file() else ("vocab.json", "merges.txt")
        for name in vocab:
            files[f"{repo}/{name}"] = directory / name
        for name in ("tokenizer_config.json", "added_tokens.json", "special_tokens_map.json"):
            if (directory / name).is_file():
                files[f"{repo}/{name}"] = directory / name
    return files


def _v4_hashes(models_dir: Path) -> Dict[str, Dict[str, str]]:
    return {
        "artifact_sha256": {name: _sha256_file(path) for name, path in _candidate_files(models_dir).items()},
        "reference_sha256": {name: _sha256_file(path) for name, path in _reference_files().items()},
    }


def verify_v4_artifacts(models_dir: Path, report: Dict[str, Any]) -> None:
    """Đối chiếu tệp trước/sau kiểm định hoặc trước thăng hạng. Không đọc đường dẫn từ JSON."""
    for section, actual in _v4_hashes(Path(models_dir)).items():
        expected = report.get(section)
        if not isinstance(expected, dict) or not expected:
            raise ValueError(f"Báo cáo thiếu {section}.")
        changed = sorted(
            name for name in actual.keys() | expected.keys()
            if name not in actual or name not in expected or actual[name] != expected[name]
        )
        if changed:
            raise ValueError(f"SHA-256 không khớp ({section}): {', '.join(changed)}")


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
    if len(probs) == 0 or len(probs) != len(weights):
        raise ValueError("Sai số lượng xác suất theo đoạn.")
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
    y_arr = np.asarray(y_true)
    p_arr = np.asarray(y_prob, dtype=float)
    if y_arr.ndim != 1 or y_arr.shape != p_arr.shape or not np.isin(y_arr, [0, 1]).all():
        raise ValueError("Nhãn phân loại không hợp lệ hoặc thiếu dự đoán.")
    if not 0.0 < threshold < 1.0 or not np.all((0.0 <= p_arr) & (p_arr <= 1.0)):
        raise ValueError("Ngưỡng hoặc xác suất dự đoán không hợp lệ.")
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
        auc = float(roc_auc_score(y_arr, p_arr))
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
# 2. XÁC MINH ĐÚNG BỘ KIỂM ĐỊNH ĐÃ ĐÓNG BĂNG
# ==============================================================================


def _read_benchmark_csv(path: Path, key: str) -> pd.DataFrame:
    # Đọc đúng một lần, chuẩn hóa BOM và CRLF/LF để dùng được trên Windows lẫn Linux.
    raw = path.read_text(encoding="utf-8-sig")
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    if digest != BENCHMARK_SHA256[key]:
        raise ValueError(f"{path}: SHA-256 khác bộ kiểm định đã đóng băng ({key}).")
    return pd.read_csv(StringIO(raw), dtype=str, keep_default_na=False)


def load_base_dataset(csv_path: Path, lang: str, name: str) -> pd.DataFrame:
    """Chỉ nhận đủ tập Test gốc, đúng ngôn ngữ và phân bố nhãn."""
    df = _read_benchmark_csv(csv_path, name)
    expected_lang, n_human, n_ai = BASE_COUNTS[name]
    if lang != expected_lang or df["label"].value_counts().to_dict() != {"0": n_human, "1": n_ai}:
        raise ValueError(f"{csv_path}: cần {expected_lang} với {n_human} Human + {n_ai} AI.")
    text = df["text"].str.strip()
    if text.eq("").any() or text.duplicated().any():
        raise ValueError(f"{csv_path}: văn bản gốc rỗng hoặc trùng.")
    group = {"english_v2_test": "domain", "vietnamese_v3_test": "genre", "toefl_dataset": "prompt_question"}[name]
    return pd.DataFrame({
        "text": text,
        "label": df["label"].astype(int),
        "group": df[group].str.strip(),
        "source": df["source"],
        "language": lang,
    })


def parse_holdout_csv(
    csv_path: Path,
    base_df: pd.DataFrame,
    lang: str,
    family: str,
) -> Dict[str, Any]:
    """Ghép từng đầu ra với đúng mẫu gốc. Không lọc theo chất lượng của LLM."""
    df = _read_benchmark_csv(csv_path, f"{lang}_test_holdout_{family}")
    group = {"en": "domain", "vi": "genre"}[lang]
    required = {"row_idx", "orig_label", "orig_text", group, "source", "mode", "rewritten_text", "llm_model", "gen_ok"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"{csv_path}: thiếu các cột {sorted(missing)}.")
    if len(df) != len(base_df) or set(df["row_idx"]) != set(map(str, range(len(base_df)))):
        raise ValueError(f"{csv_path}: cần đúng một row_idx cho từng mẫu gốc ({len(base_df)} dòng).")
    base = base_df.iloc[df["row_idx"].astype(int)].reset_index(drop=True)
    is_s1 = base["label"].eq(1)
    expected = {
        "orig_label": base["label"].astype(str),
        "orig_text": base["text"],
        group: base["group"],
        "source": base["source"],
        "mode": np.where(is_s1, "paraphrase_ai", "rewrite_human"),
        "llm_model": UNSEEN_MODELS[family],
    }
    for col, values in expected.items():
        if not df[col].str.strip().eq(values).all():
            raise ValueError(f"{csv_path}: {col} không khớp với tập gốc hoặc họ LLM.")
    text = df["rewritten_text"].str.strip()
    if text.str.split().str.len().lt(5).any() or text.isin(base["text"]).any() or text.duplicated().any():
        raise ValueError(f"{csv_path}: đầu ra LLM trống, quá ngắn, trùng bản gốc hoặc lặp.")
    if not df["gen_ok"].isin(["True", "False"]).all():
        raise ValueError(f"{csv_path}: giá trị gen_ok không hợp lệ.")

    # gen_ok là cờ chất lượng khi sinh. Kể cả đầu ra không đạt bộ lọc vẫn thuộc
    # mẫu số đã khóa. Ghi nhận riêng các bản chỉ thay đổi khoảng trắng.
    gen_ok = df["gen_ok"].eq("True")
    unchanged = text.str.split().str.join(" ").eq(base["text"].str.split().str.join(" "))
    out = pd.DataFrame({
        "text": text,
        "label": 1,
        "group": base["group"],
        "source": np.where(is_s1, f"{family}_scenario_1", f"{family}_scenario_2"),
        "language": lang,
    })
    return {
        "path": str(csv_path),
        "total_raw_rows": len(df),
        "skipped_empty": 0,
        "generation_quality": {
            "gen_ok_count": int(gen_ok.sum()),
            "gen_failed_count": int((~gen_ok).sum()),
            "s1_gen_failed_count": int((is_s1 & ~gen_ok).sum()),
            "s2_gen_failed_count": int((~is_s1 & ~gen_ok).sum()),
            "whitespace_only_changes": int(unchanged.sum()),
            "all_rows_included": True,
        },
        "s1_df": out[is_s1].reset_index(drop=True),
        "s2_df": out[~is_s1].reset_index(drop=True),
    }


# ==============================================================================
# 3. NẠP & CHẠY TUẦN TỰ TỪNG MÔ HÌNH PLM (TIẾT KIỆM VRAM TUYỆT ĐỐI)
# ==============================================================================


def _load_tokenizer_safe(models_dir: Path, local_subdir: str, hf_name: str, mode: str):
    # Bản sao v3 chỉ có trọng số. v4 phải dùng đúng tokenizer đã đóng gói.
    local = models_dir / local_subdir
    if mode == "v4_candidate" or local.is_dir():
        return AutoTokenizer.from_pretrained(str(local), local_files_only=True)
    shared = OUTPUT_DIR / local_subdir
    if shared.is_dir():
        return AutoTokenizer.from_pretrained(str(shared), local_files_only=True)
    return AutoTokenizer.from_pretrained(hf_name, local_files_only=True)


def _load_standard_plm(
    model_type: str,
    ckpt_path: Path,
    device: torch.device,
    use_fp16: bool,
) -> nn.Module:
    """Nạp đúng kiến trúc dự án, kể cả XLM-R. Không bỏ qua khóa thiếu hay dư."""
    if not ckpt_path.is_file():
        raise FileNotFoundError(ckpt_path)
    model = build_model(model_type, init_pretrained=False)
    ckpt = torch.load(str(ckpt_path), map_location="cpu", weights_only=True)
    state_dict = ckpt.get("model_state_dict", ckpt.get("state_dict", ckpt))
    model.load_state_dict(state_dict, strict=True)
    del ckpt, state_dict
    model.eval()
    if use_fp16:
        model = model.half()
    return model.to(device)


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
    capture: Optional[Dict[str, Any]] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Chạy suy luận batch tối ưu cho 1 mô hình duy nhất trên toàn bộ danh sách văn bản.
    Trả về `(probs, scaled_logits)` shape `(len(texts),)`.
    """
    if batch_size <= 0:
        raise ValueError("batch_size phải dương.")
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
    raw = np.empty(n_chunks, dtype=np.float32) if capture is not None else None
    token_count = 0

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
            if raw is not None:
                raw[start:end] = logits.float().cpu().numpy().reshape(-1)
                token_count += int(encoded_cpu["attention_mask"].sum()) - 2 * len(batch_txt)
            scaled = (logits.float() / safe_temp).cpu().numpy().reshape(-1)
            if len(scaled) != len(batch_txt) or not np.isfinite(scaled).all():
                raise ValueError(f"{desc}: số logit sai hoặc logit có NaN/Inf tại batch {start}.")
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

    if capture is not None:
        from train_vi_features import ChunkLogits
        weights = np.asarray([w for _, _, row in doc_ranges for w in row], dtype=np.int64)
        offsets = np.asarray([0] + [end for _, end, _ in doc_ranges], dtype=np.int64)
        parts = ChunkLogits(raw if order is None else raw[np.argsort(order)], offsets, weights)
        parts.validate(n_docs)
        capture.update(parts=parts, token_count=token_count)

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


def extract_zeroshot_features_safe(
    texts: List[str],
    lang: str,
    device: torch.device,
    use_fp16: bool,
    batch_size: int,
) -> Tuple[np.ndarray, List[str], str]:
    """Giải phóng mô hình kể cả khi lỗi. Không thay đặc trưng bị lỗi bằng số 0."""
    t0 = time.time()
    with ZeroShotFeatureExtractor(lang=lang, device=device, use_fp16=use_fp16) as extractor:
        names = list(extractor.FEATURE_NAMES)
        rows = np.asarray(extractor.extract_batch(texts, batch_size=batch_size), dtype=np.float64)
    if rows.shape != (len(texts), len(names)) or not np.isfinite(rows).all():
        raise ValueError(f"ZeroShotFeatureExtractor({lang}): ma trận đặc trưng không hợp lệ {rows.shape}.")
    print(f"    [v] ZeroShotFeatureExtractor({lang}): shape={rows.shape} trong {time.time() - t0:.1f}s", flush=True)
    return rows, names, "ok"


def build_hybrid_feature_matrix(
    lang: str,
    plm_outputs: Dict[str, Tuple[np.ndarray, np.ndarray]],
    zs_matrix: Optional[np.ndarray],
    zs_names: Optional[List[str]],
    bundle_feature_names: Optional[List[str]],
    human_norm_stats: Optional[Dict[str, Any]] = None,
    en_zs_matrix: Optional[np.ndarray] = None,
    en_zs_names: Optional[List[str]] = None,
    lexical_transformer: Any = None,
    texts: Optional[List[str]] = None,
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

    if lexical_transformer is not None:
        from vi_lexical import LEXICAL_NAMES
        from vi_lexical_meta import append_lexical_features
        if lang != "vi" or texts is None or not bundle_feature_names:
            raise ValueError("Thiếu văn bản hoặc schema cho đặc trưng từ vựng VI.")
        core = bundle_feature_names[:-len(LEXICAL_NAMES)]
        if not core or any(key not in col_map for key in core):
            raise ValueError("Đặc trưng lõi VI không khớp.")
        base = np.column_stack([col_map[key] for key in core])
        if not np.isfinite(base).all():
            raise ValueError("Đặc trưng lõi VI chứa NaN/Inf.")
        return append_lexical_features(base, bundle_feature_names, texts, lexical_transformer), "matched_feature_names"

    if bundle_feature_names:
        cols: List[np.ndarray] = []
        missing_names: List[str] = []
        for fname in bundle_feature_names:
            if fname in col_map:
                cols.append(col_map[fname])
            else:
                missing_names.append(fname)

        if missing_names:
            return None, f"missing_features: {missing_names[:5]}"

        X = np.column_stack(cols)
        if not np.isfinite(X).all():
            raise ValueError(f"Đặc trưng {lang} chứa NaN/Inf.")
        return X, "matched_feature_names"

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


def _parse_bundle(path: Path, lang: str) -> Tuple[Any, Dict[str, Any]]:
    """Cổng v4 chỉ nhận bundle Hybrid có đủ metadata từ chính tập validation."""
    if not path.is_file():
        raise FileNotFoundError(path)
    obj = joblib.load(str(path))
    if not isinstance(obj, dict) or not str(obj.get("version", "")).startswith("v4"):
        raise ValueError(f"{path}: cần bundle Hybrid v4 cho {lang}.")
    pipe = obj.get("pipeline")
    names = obj.get("feature_names") or []
    required = {"en": {"p_bert", "p_roberta", "p_longformer"}, "vi": {"p_phobert", "p_xlmr"}}[lang]
    if (
        not callable(getattr(pipe, "predict_proba", None))
        or getattr(pipe, "n_features_in_", None) != len(names)
        or len(set(names)) != len(names)
        or not required.issubset(names)
        or not set(ZeroShotFeatureExtractor.FEATURE_NAMES).issubset(names)
        or not np.array_equal(getattr(pipe, "classes_", None), [0, 1])
    ):
        raise ValueError(f"{path}: pipeline hoặc đặc trưng Hybrid {lang} không khớp.")
    if not 0.0 < float(obj.get("optimal_threshold", 0.0)) < 1.0:
        raise ValueError(f"{path}: thiếu hoặc sai ngưỡng hiệu chuẩn.")
    return pipe, obj


def _load_pipeline(models_dir: Path, lang: str, mode: str) -> Tuple[Any, Dict[str, Any], Dict[str, float], Optional[str]]:
    """Kiểm tra từng tuyến trước khi nạp PLM, không lấy trọng số bên ngoài bộ đang chấm."""
    hybrid_path = models_dir / f"{lang}_hybrid_stacking_v4.joblib"
    is_v4 = mode == "v4_candidate"
    if mode not in {"v3_baseline", "v4_candidate"}:
        raise ValueError(f"Chế độ không hợp lệ: {mode}")
    if lang == "vi" and _ViTokenizer is None:
        raise RuntimeError("Cần PyVi để đánh giá PhoBERT.")

    if is_v4:
        pipe, meta = _parse_bundle(hybrid_path, lang)
        source = hybrid_path.name
        raw_temps = meta.get("temperatures") or meta.get(f"{lang}_temperatures") or {}
    else:
        if hybrid_path.exists():
            raise ValueError(f"Không dùng bundle {hybrid_path.name} cho v3_baseline.")
        meta = {"optimal_threshold": 0.5}
        if lang == "en":
            source = "stacking_meta_learner.joblib"
            pipe = joblib.load(str(models_dir / source))
            if getattr(pipe, "n_features_in_", None) != 3 or not np.array_equal(getattr(pipe, "classes_", None), [0, 1]):
                raise ValueError("Stacking EN v3 phải nhận đúng 3 xác suất PLM.")
            raw_temps = json.loads((models_dir / "en_temperature.json").read_text(encoding="utf-8"))["temperatures"]
        else:
            pipe, source = None, None
            temp = json.loads((models_dir / "phobert_temperature.json").read_text(encoding="utf-8"))
            raw_temps = {"phobert": temp["temperature"]}

    if lang == "en":
        required = {"bert": "bert", "roberta": "roberta", "longformer": "longformer"}
    else:
        required = {"phobert": "phobert"}
        if is_v4:
            required["xlmr"] = "xlmr_vi"
            if meta.get("has_phobert_v3_anchor") or any(
                "phobert_v3" in f or "v4_v3" in f for f in meta["feature_names"]
            ):
                required["phobert_v3"] = "phobert_v3_anchor"

    temps = {}
    for key, stem in required.items():
        checkpoint = models_dir / (f"{stem}.pt" if key == "phobert_v3" else f"{stem}_best.pt")
        if not checkpoint.is_file():
            raise FileNotFoundError(checkpoint)
        if is_v4 and key != "phobert_v3":
            tokenizer = models_dir / f"tokenizer_{stem}"
            if not tokenizer.is_dir():
                raise FileNotFoundError(tokenizer)
        temperature = float(raw_temps.get(key, 0.0))
        if not np.isfinite(temperature) or temperature < 0.2:
            raise ValueError(f"Thiếu hoặc sai temperature của {key}.")
        temps[key] = temperature
    return pipe, meta, temps, source


def _predict_binary(pipe: Any, matrix: np.ndarray) -> np.ndarray:
    probs = np.asarray(pipe.predict_proba(matrix), dtype=np.float64)
    if (
        probs.shape != (len(matrix), 2)
        or not np.all((0.0 <= probs) & (probs <= 1.0))
        or not np.allclose(probs.sum(axis=1), 1.0)
    ):
        raise ValueError("Stacking trả về xác suất không hợp lệ hoặc thiếu dòng.")
    return probs[:, 1]


def _predict_hybrid(
    lang: str,
    texts: List[str],
    plm_outputs: Dict[str, Tuple[np.ndarray, np.ndarray]],
    pipe: Any,
    meta: Dict[str, Any],
    device: torch.device,
    use_fp16: bool,
    batch_size: int,
    chunks=None,
    features=None,
) -> np.ndarray:
    names = meta["feature_names"]
    if features is None:
        zs, zs_names, status = extract_zeroshot_features_safe(texts, lang, device, use_fp16, batch_size)
    else:
        zs, zs_names = features
        status = "ok"
    if status != "ok":
        raise RuntimeError(f"Zero-Shot {lang}: {status}")
    if meta.get("version") == "v4_vi_blend":
        if lang != "vi" or not chunks or names != pipe.feature_names:
            raise ValueError("Thiếu logits thô hoặc sai cấu hình VI blend.")
        return _predict_binary(pipe, pipe.matrix(texts, chunks, zs, zs_names))
    en_zs, en_zs_names = None, None
    if lang == "vi" and (meta.get("use_cross_lm") or any(f.startswith(("x_", "en_")) for f in names)):
        en_zs, en_zs_names, status = extract_zeroshot_features_safe(texts, "en", device, use_fp16, batch_size)
        if status != "ok":
            raise RuntimeError(f"Zero-Shot chéo EN: {status}")
    matrix, alignment = build_hybrid_feature_matrix(
        lang=lang, plm_outputs=plm_outputs, zs_matrix=zs, zs_names=zs_names,
        bundle_feature_names=names, human_norm_stats=meta.get("human_norm_stats"),
        en_zs_matrix=en_zs, en_zs_names=en_zs_names,
        lexical_transformer=meta.get("lexical_transformer"), texts=texts,
    )
    if matrix is None or alignment != "matched_feature_names" or matrix.shape != (len(texts), pipe.n_features_in_):
        raise ValueError(f"Đặc trưng {lang} không khớp bundle: {alignment}.")
    return _predict_binary(pipe, matrix)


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
    """Chấm điểm tuần tự toàn bộ tuyến EN bằng đúng bundle của chế độ yêu cầu."""
    print(f"\n  [PHA EN] Chấm {len(unique_texts):,} văn bản Tiếng Anh độc nhất ({mode})", flush=True)
    is_v4 = mode == "v4_candidate"
    if is_v4 and skip_zeroshot:
        raise ValueError("Cổng v4 yêu cầu đặc trưng Zero-Shot.")
    pipe, meta, temps, source = _load_pipeline(models_dir, "en", mode)
    weights = meta.get("plm_only_weights")
    if not weights:
        weights = json.loads((models_dir / "ensemble_weights.json").read_text(encoding="utf-8"))["weights"]
    plm_specs = [
        ("bert", 512, batch_size),
        ("roberta", 512, batch_size),
        ("longformer", 1024, longformer_batch_size),
    ]
    outputs = {}
    for name, max_len, bs in plm_specs:
        tokenizer = _load_tokenizer_safe(models_dir, f"tokenizer_{name}", V4_BACKBONES[name], mode)
        model = _load_standard_plm(name, models_dir / f"{name}_best.pt", device, use_fp16)
        outputs[name] = run_single_model_on_texts(
            model=model, tokenizer=tokenizer, texts=unique_texts, device=device, use_fp16=use_fp16,
            max_length=max_len, batch_size=bs, temperature=temps[name],
            use_token_type_ids=name == "bert", use_global_attention=name == "longformer",
            chunk_words=680, overlap_words=80, max_chunks=12, desc=f"EN-{name.upper()}",
        )
        del model, tokenizer
        _release_cuda_memory()

    individual = {name: values[0] for name, values in outputs.items()}
    plm_matrix = np.column_stack(list(individual.values()))
    w = np.array([weights[name] for name in individual], dtype=np.float64)
    if not np.isfinite(w).all() or (w < 0).any() or w.sum() <= 0:
        raise ValueError("Trọng số EN không hợp lệ.")
    w /= w.sum()
    if is_v4:
        final_probs = _predict_hybrid("en", unique_texts, outputs, pipe, meta, device, use_fp16, batch_size)
        strategy = f"hybrid_stacking_v4 ({source}, matched_feature_names)"
    else:
        final_probs = _predict_binary(pipe, plm_matrix)
        strategy = f"stacking_v3 ({source})"
    threshold_used = float(meta["optimal_threshold"] if threshold_override is None else threshold_override)
    print(f"  [v] Chiến lược EN: {strategy} | Threshold={threshold_used:.4f}", flush=True)
    return {
        "final_probs": final_probs,
        "individual_probs": individual,
        "weighted_probs": plm_matrix @ w,
        "strategy": strategy,
        "threshold": threshold_used,
        "temperatures": temps,
        "weights": dict(zip(individual, w.tolist())),
        "loaded_models": list(outputs),
        "missing_artifacts": [],
        "zeroshot_status": "ok" if is_v4 else "not_requested",
        "bundle_source": source,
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
    """Chấm PhoBERT đơn cho v3, hoặc đúng các nhánh đã khai báo trong bundle VI v4."""
    print(f"\n  [PHA VI] Chấm {len(unique_texts):,} văn bản Tiếng Việt độc nhất ({mode})", flush=True)
    is_v4 = mode == "v4_candidate"
    if is_v4 and skip_zeroshot:
        raise ValueError("Cổng v4 yêu cầu đặc trưng Zero-Shot.")
    pipe, meta, temps, source = _load_pipeline(models_dir, "vi", mode)
    outputs = {}
    chunks = {}
    for name in ("phobert", "phobert_v3", "xlmr"):
        if name not in temps:
            continue
        is_xlmr = name == "xlmr"
        checkpoint = {"phobert": "phobert_best.pt", "phobert_v3": "phobert_v3_anchor.pt", "xlmr": "xlmr_vi_best.pt"}[name]
        backbone = "xlmr_vi" if is_xlmr else "phobert"
        tokenizer = _load_tokenizer_safe(models_dir, f"tokenizer_{backbone}", V4_BACKBONES[backbone], mode)
        model = _load_standard_plm("xlmr" if is_xlmr else "phobert", models_dir / checkpoint, device, use_fp16)
        capture = {} if meta.get("version") == "v4_vi_blend" else None
        outputs[name] = run_single_model_on_texts(
            model=model, tokenizer=tokenizer, texts=unique_texts, device=device, use_fp16=use_fp16,
            max_length=512 if is_xlmr else 256, batch_size=batch_size, temperature=temps[name],
            chunk_words=320 if is_xlmr else 175, overlap_words=45 if is_xlmr else 30,
            max_chunks=16 if is_xlmr else 24, segment_pyvi=not is_xlmr, desc=f"VI-{name}",
            capture=capture,
        )
        if capture is not None:
            chunks[name] = capture["parts"]
        del model, tokenizer
        _release_cuda_memory()

    if is_v4:
        final_probs = _predict_hybrid("vi", unique_texts, outputs, pipe, meta, device, use_fp16, min(batch_size, 8), chunks=chunks)
        strategy = f"dual_plm_hybrid_stacking_v4 ({source}, matched_feature_names)"
    else:
        final_probs = outputs["phobert"][0]
        strategy = "phobert_v3_single_plm"
    threshold_used = float(meta["optimal_threshold"] if threshold_override is None else threshold_override)
    print(f"  [v] Chiến lược VI: {strategy} | Threshold={threshold_used:.4f}", flush=True)
    return {
        "final_probs": final_probs,
        "individual_probs": {name: values[0] for name, values in outputs.items() if name != "phobert_v3"},
        "strategy": strategy,
        "threshold": threshold_used,
        "temperatures": temps,
        "has_xlmr": "xlmr" in outputs,
        "loaded_models": ["phobert_v3_anchor" if name == "phobert_v3" else name for name in outputs],
        "missing_artifacts": [],
        "zeroshot_status": "ok" if is_v4 else "not_requested",
        "bundle_source": source,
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


def _all_gates_passed(mode: str, gates: Dict[str, Dict[str, Any]], verified_hashes: Dict[str, str]) -> bool:
    required = {"en_base", "vi_base", "toefl_zero_shot"}
    required.update(
        f"{lang}_{family}_{scenario}" for family in UNSEEN_FAMILIES
        for lang in ("en", "vi") for scenario in ("s1_paraphrase", "s2_rewrite")
    )
    return (
        mode == "v4_candidate"
        and verified_hashes == BENCHMARK_SHA256
        and set(gates) == required
        and all(g["passed"] and g.get("status", "EVALUATED") == "EVALUATED" for g in gates.values())
    )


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
    if args.batch_size <= 0 or args.longformer_batch_size <= 0:
        parser.error("Kích thước batch phải dương.")
    if args.mode == "v4_candidate" and (
        args.skip_zeroshot or args.threshold_en is not None or args.threshold_vi is not None
    ):
        parser.error("Cổng v4 cần Zero-Shot và ngưỡng đã lưu trong bundle, không cho ghi đè khi nghiệm thu.")

    # Phân giải thư mục models_dir & output
    if args.models_dir:
        models_dir = Path(args.models_dir).resolve()
    elif args.mode == "v3_baseline":
        models_dir = OUTPUT_DIR / "backup_v3_stable"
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
    verified_hashes = {key: BENCHMARK_SHA256[key] for key in BASE_COUNTS}
    for fam in UNSEEN_FAMILIES:
        for lang, b_df in (("en", en_base_df), ("vi", vi_base_df)):
            fpath = holdout_dir / f"{lang}_test_holdout_{fam}.csv"
            if fpath.exists():
                parsed = parse_holdout_csv(fpath, b_df, lang=lang, family=fam)
                holdout_parsed[(fam, lang)] = parsed
                verified_hashes[fpath.stem] = BENCHMARK_SHA256[fpath.stem]
                print(
                    f"  [v] Holdout {lang.upper()} / {fam}: S1={len(parsed['s1_df']):,}, "
                    f"S2={len(parsed['s2_df']):,} "
                    f"(gen_ok=False: {parsed['generation_quality']['gen_failed_count']}, giữ đủ mọi dòng)",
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

    model_hashes = {}
    if args.mode == "v4_candidate":
        print("  [*] Tính SHA-256 cho bộ v4 và mô hình tham chiếu trước khi chấm.", flush=True)
        model_hashes = _v4_hashes(models_dir)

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
    en_prob_map = dict(zip(en_unique_texts, en_res["final_probs"], strict=True))
    en_indiv_maps = {m: dict(zip(en_unique_texts, arr, strict=True)) for m, arr in en_res["individual_probs"].items()}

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
    vi_prob_map = dict(zip(vi_unique_texts, vi_res["final_probs"], strict=True))
    vi_indiv_maps = {m: dict(zip(vi_unique_texts, arr, strict=True)) for m, arr in vi_res["individual_probs"].items()}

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

            s1_pass = bool(
                len(s1_df) == int(b_df_ref["label"].eq(1).sum())
                and s1_only["recall"] >= GATE_THRESHOLDS["unseen_s1_recall"]
            )
            s2_pass = bool(
                len(s2_df) == len(h_df_ref)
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
                "total_raw_rows": parsed["total_raw_rows"],
                "skipped_empty": parsed["skipped_empty"],
                "generation_quality": parsed["generation_quality"],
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

    all_gates_passed = _all_gates_passed(args.mode, gates, verified_hashes)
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
            # pandas chuyển None thành NaN trong cột số khi một nhóm không có mẫu Human.
            worst = unseen_err.head(12).astype(object)
            worst_domains = worst.where(worst.notna(), None).to_dict("records")

    report = {
        "mode": args.mode,
        "models_dir": str(models_dir),
        **model_hashes,
        "device": str(device),
        "use_fp16": use_fp16,
        "evaluation_time_sec": total_eval_sec,
        "all_gates_passed": all_gates_passed,
        "evaluated_gates_passed": evaluated_gates_passed,
        "missing_holdout_files": missing_holdout_files,
        "benchmark_sha256": verified_hashes,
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

    if args.mode == "v4_candidate":
        # Chặn công nhận báo cáo nếu tệp bị thay đổi trong lúc chấm.
        verify_v4_artifacts(models_dir, report)
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")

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
    return 0 if all_gates_passed or args.mode == "v3_baseline" else 1


if __name__ == "__main__":
    raise SystemExit(main())
