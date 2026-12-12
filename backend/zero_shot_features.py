"""
Module Trích Xuất Đặc Trưng Bất Biến Theo Họ LLM (Model-Agnostic Zero-Shot Statistical + XAI Forensic Features)
Phục vụ Chiến dịch Nâng Cấp VeriText AI v4 — Hỗ trợ Song ngữ Anh (EN) & Việt (VI).

Cơ sở khoa học:
1. Analytical Fast-DetectGPT Local Probability Curvature (Bao et al., ICLR 2024):
   - Tính độ cong xác suất điều kiện cục bộ trong DUY NHẤT 1 lượt forward pass FP16 (< 20ms/văn bản),
     không cần sinh hàng trăm mẫu nhiễu (perturbation sampling) tốn kém.
   - Sử dụng Causal LM tham chiếu gọn nhẹ (~250 MB VRAM FP16):
       + Tuyến Tiếng Anh ('en'): `gpt2` (124M tham số)
       + Tuyến Tiếng Việt ('vi'): `NlpHUST/gpt2-vietnamese` (124M tham số)
   - 14 đặc trưng thống kê bất biến theo họ LLM:
       `curvature`, `token_z_mean`, `ll_mean`, `ll_std`, `ll_q10`, `ll_q05`,
       `surprisal_spike_ratio`, `rank_mean`, `log_rank_mean`, `log_rank_q90`,
       `entropy_mean`, `entropy_std`, `top10_ratio`, `top100_ratio`.
2. Đặc trưng Pháp y Ngôn ngữ học (Linguistic XAI từ `text_forensics.py`):
   - 5 đặc trưng cấu trúc & nhịp điệu câu không phụ thuộc họ LLM:
       `burstiness_score`, `mattr_score`, `avg_sentence_len`,
       `punct_density`, `word_len_std`.

Tổng hợp: 19 đặc trưng cố định (`ZeroShotFeatureExtractor.FEATURE_NAMES`), kèm nhóm 5 đặc trưng
khoảng cách dị thường thuần phân phối Human (`HUMAN_NORM_FEATURE_NAMES`, 0% Data Leakage),
an toàn tuyệt đối với văn bản rỗng / cực ngắn (không sinh NaN/Inf) và tối ưu VRAM trên RTX 3050 4 GB & Kaggle Tesla T4.
"""

from contextlib import nullcontext
import gc
import math
import os
import sys
import threading
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Union

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Đảm bảo import được text_forensics dù gọi từ thư mục gốc hay backend/
_CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if _CURRENT_DIR not in sys.path:
    sys.path.insert(0, _CURRENT_DIR)

import numpy as np
import torch
import torch.nn.functional as F
from transformers import AutoModelForCausalLM, AutoTokenizer

import text_forensics as tfx


# ==============================================================================
# 1. HẰNG SỐ ĐỊNH NGHĨA ĐẶC TRƯNG & MÔ HÌNH THAM CHIẾU
# ==============================================================================

DEFAULT_LM_BY_LANG: Dict[str, str] = {
    "en": "gpt2",
    "vi": "NlpHUST/gpt2-vietnamese",
}

LM_FEATURE_NAMES: List[str] = [
    "curvature",
    "token_z_mean",
    "ll_mean",
    "ll_std",
    "ll_q10",
    "ll_q05",
    "ll_tail_gap",
    "surprisal_spike_ratio",
    "rank_mean",
    "log_rank_mean",
    "log_rank_q90",
    "entropy_mean",
    "entropy_std",
    "top10_ratio",
    "top100_ratio",
    "tokens_per_word",
]

XAI_FEATURE_NAMES: List[str] = [
    "burstiness_score",
    "mattr_score",
    "avg_sentence_len",
    "punct_density",
    "word_len_std",
]

FEATURE_NAMES: List[str] = LM_FEATURE_NAMES + XAI_FEATURE_NAMES


def _safe_float(value: Union[float, int, np.floating, torch.Tensor], default: float = 0.0) -> float:
    """Chuyển đổi giá trị về float Python sạch, thay thế NaN/Inf bằng default."""
    try:
        if isinstance(value, torch.Tensor):
            val = float(value.detach().item())
        else:
            val = float(value)
        if not math.isfinite(val):
            return default
        return val
    except Exception:
        return default


def _zero_lm_feature_dict() -> Dict[str, float]:
    """Trả về từ điển đặc trưng LM toàn 0.0 cho văn bản rỗng hoặc quá ngắn (< 2 token)."""
    return {name: 0.0 for name in LM_FEATURE_NAMES}


# ==============================================================================
# 2. CÔNG THỨC ANALYTICAL FAST-DETECTGPT (1 FORWARD PASS, FLOAT32 ỔN ĐỊNH)
# ==============================================================================

@torch.no_grad()
def compute_lm_stats_from_logits(
    logits: torch.Tensor,
    input_ids: torch.Tensor,
    attention_mask: Optional[torch.Tensor] = None,
) -> List[Dict[str, float]]:
    """
    Tính 11 đặc trưng thống kê Analytical Fast-DetectGPT từ tensor logits của Causal LM.
    - Nhận 2D logits `(L, V)` + 1D input_ids `(L,)` HOẶC 3D logits `(B, L, V)` + 2D input_ids `(B, L)`.
    - Thực hiện từng mẫu trong batch ở float32 để:
        (1) Đảm bảo độ chính xác số học tuyệt đối (tránh tràn FP16 khi tính phương sai).
        (2) Giữ đỉnh VRAM < 120 MB thay vì bung `(B, L, V)` float32 (rất an toàn cho RTX 3050 4 GB).
        (3) Loại bỏ hoàn toàn padding token qua `attention_mask`, kết quả batch khớp 100% single-sample.
    """
    if logits.ndim == 2:
        logits_3d = logits.unsqueeze(0)
        ids_2d = input_ids.unsqueeze(0) if input_ids.ndim == 1 else input_ids
        mask_2d = (
            attention_mask.unsqueeze(0)
            if (attention_mask is not None and attention_mask.ndim == 1)
            else attention_mask
        )
    elif logits.ndim == 3:
        logits_3d = logits
        ids_2d = input_ids
        mask_2d = attention_mask
    else:
        raise ValueError(f"Expected logits with 2 or 3 dims, got shape {tuple(logits.shape)}")

    batch_size, seq_len, _ = logits_3d.shape
    results: List[Dict[str, float]] = []

    if seq_len < 2:
        return [_zero_lm_feature_dict() for _ in range(batch_size)]

    for i in range(batch_size):
        if mask_2d is not None:
            # Cả token nguồn t và token đích t+1 phải đều là token thực (không phải padding)
            valid_mask = (mask_2d[i, 1:] > 0) & (mask_2d[i, :-1] > 0)
        else:
            valid_mask = torch.ones(seq_len - 1, dtype=torch.bool, device=logits_3d.device)

        valid_indices = torch.nonzero(valid_mask, as_tuple=False).squeeze(-1)
        n_valid = int(valid_indices.numel())
        if n_valid == 0:
            results.append(_zero_lm_feature_dict())
            continue

        # Cắt đúng các vị trí hợp lệ và nâng lên float32 để tính toán ổn định
        shift_logits = logits_3d[i, :-1, :].index_select(0, valid_indices).float()  # (N, V)
        labels = ids_2d[i, 1:].index_select(0, valid_indices).long()                # (N,)

        if not torch.isfinite(shift_logits).all():
            shift_logits = torch.nan_to_num(shift_logits, nan=0.0, posinf=50.0, neginf=-50.0)

        # Log-probabilities & probabilities điều kiện p(. | x_<t)
        log_probs = F.log_softmax(shift_logits, dim=-1)                             # (N, V)
        probs = torch.exp(log_probs)                                                # (N, V)

        # Log-likelihood thực tế của từng token mục tiêu x_t
        token_ll = log_probs.gather(-1, labels.unsqueeze(-1)).squeeze(-1)           # (N,)

        # Kỳ vọng điều kiện mu_tilde = E[log p(x|x_<t)] = -Entropy_t
        mu_tilde = (probs * log_probs).sum(dim=-1)                                  # (N,)

        # Phương sai điều kiện var_tilde = E[(log p(x|x_<t) - mu_tilde)^2]
        diff = log_probs - mu_tilde.unsqueeze(-1)
        var_tilde = (probs * diff.pow(2)).sum(dim=-1).clamp(min=0.0)                # (N,)

        # Analytical Fast-DetectGPT Curvature (Bao et al., ICLR 2024) & Length-Invariant Token Z-Mean
        ll_mean_t = token_ll.mean()
        ll_std_t = token_ll.std(unbiased=False) if n_valid > 1 else torch.zeros((), device=token_ll.device)
        ll_median_t = torch.quantile(token_ll, 0.50)
        ll_q10_t = torch.quantile(token_ll, 0.10)
        ll_q05_t = torch.quantile(token_ll, 0.05)
        ll_tail_gap_t = ll_q05_t - ll_median_t
        surprisal_spike_ratio_t = (token_ll < -8.0).float().mean()

        curvature_t = (ll_mean_t - mu_tilde.mean()) / torch.sqrt(var_tilde.mean() / float(n_valid) + 1e-6)
        token_z_mean_t = ((token_ll - mu_tilde) / torch.sqrt(var_tilde + 1e-6)).mean()

        # Thứ hạng 0-indexed (0 = token có xác suất cao nhất -> rank < 10 là Top-10, rank < 100 là Top-100)
        ranks = (log_probs > token_ll.unsqueeze(-1)).sum(dim=-1).float()            # (N,)
        log_ranks = torch.log1p(ranks)
        rank_mean_t = ranks.mean()
        log_rank_mean_t = log_ranks.mean()
        log_rank_q90_t = torch.quantile(log_ranks, 0.90)
        top10_ratio_t = (ranks < 10.0).float().mean()
        top100_ratio_t = (ranks < 100.0).float().mean()

        # Entropy phân bố điều kiện từng vị trí token
        entropies = -mu_tilde
        entropy_mean_t = entropies.mean()
        entropy_std_t = entropies.std(unbiased=False) if n_valid > 1 else torch.zeros((), device=entropies.device)

        results.append({
            "curvature": _safe_float(curvature_t),
            "token_z_mean": _safe_float(token_z_mean_t),
            "ll_mean": _safe_float(ll_mean_t),
            "ll_std": _safe_float(ll_std_t),
            "ll_q10": _safe_float(ll_q10_t),
            "ll_q05": _safe_float(ll_q05_t),
            "ll_tail_gap": _safe_float(ll_tail_gap_t),
            "surprisal_spike_ratio": _safe_float(surprisal_spike_ratio_t),
            "rank_mean": _safe_float(rank_mean_t),
            "log_rank_mean": _safe_float(log_rank_mean_t),
            "log_rank_q90": _safe_float(log_rank_q90_t),
            "entropy_mean": _safe_float(entropy_mean_t),
            "entropy_std": _safe_float(entropy_std_t),
            "top10_ratio": _safe_float(top10_ratio_t),
            "top100_ratio": _safe_float(top100_ratio_t),
            "tokens_per_word": 0.0,
        })

        # Giải phóng ngay tensor trung gian kích thước (N, V)
        del shift_logits, log_probs, probs, diff, token_ll, mu_tilde, var_tilde, ranks, log_ranks, entropies

    return results


# ==============================================================================
# 3. TRÍCH XUẤT 5 ĐẶC TRƯNG XAI PHÁP Y NGÔN NGỮ (AN TOÀN TUYỆT ĐỐI)
# ==============================================================================

def extract_xai_features(text: str, lang: str = "en") -> Dict[str, float]:
    """
    Trích xuất 5 đặc trưng pháp y ngôn ngữ học từ `text_forensics.py`:
      - `burstiness_score` : Độ biến thiên nhịp điệu câu (0 - 100)
      - `mattr_score`      : Moving-Average Type-Token Ratio (0.0 - 1.0)
      - `avg_sentence_len` : Độ dài trung bình câu (số từ/câu)
      - `punct_density`    : Mật độ dấu câu Unicode trên tổng số ký tự
      - `word_len_std`     : Độ lệch chuẩn độ dài từ (ký tự/từ)

    An toàn tuyệt đối với văn bản rỗng, 1 ký tự hoặc chỉ chứa số/dấu câu (không bao giờ NaN/Inf/crash).
    """
    clean = str(text or "").strip()
    if not clean:
        return {name: 0.0 for name in XAI_FEATURE_NAMES}

    norm_lang = "vi" if str(lang or "en").strip().lower().startswith("vi") else "en"

    burstiness = 0.0
    mattr = 0.0
    avg_sent_len = 0.0
    try:
        xai = tfx.analyze_linguistic_xai(clean, language=norm_lang)
        burstiness = _safe_float(xai.get("burstiness_score", 0.0))
        mattr = _safe_float(xai.get("lexical_diversity", 0.0)) / 100.0
        sent_stats = xai.get("sentence_stats") or {}
        avg_sent_len = _safe_float(sent_stats.get("avg_length", 0.0))
    except Exception:
        pass

    try:
        punct_count = sum(1 for ch in clean if unicodedata.category(ch).startswith("P"))
        punct_density = _safe_float(punct_count / max(len(clean), 1))
    except Exception:
        punct_density = 0.0

    try:
        word_tokens = tfx._WORD_TOKEN_RE.findall(clean)
        if len(word_tokens) >= 2:
            word_len_std = _safe_float(np.std([len(w) for w in word_tokens]))
        else:
            word_len_std = 0.0
    except Exception:
        word_len_std = 0.0

    return {
        "burstiness_score": burstiness,
        "mattr_score": mattr,
        "avg_sentence_len": avg_sent_len,
        "punct_density": punct_density,
        "word_len_std": word_len_std,
    }


# ==============================================================================
# 4. CLASS CHÍNH: ZERO-SHOT + XAI FEATURE EXTRACTOR
# ==============================================================================

class ZeroShotFeatureExtractor:
    """
    Bộ trích xuất đặc trưng thống kê Zero-Shot (Analytical Fast-DetectGPT) kết hợp XAI
    bất biến theo họ LLM, dùng chung cho tuyến EN (`gpt2`) và VI (`NlpHUST/gpt2-vietnamese`).
    """

    LM_FEATURE_NAMES: List[str] = list(LM_FEATURE_NAMES)
    XAI_FEATURE_NAMES: List[str] = list(XAI_FEATURE_NAMES)
    FEATURE_NAMES: List[str] = list(FEATURE_NAMES)
    NUM_FEATURES: int = len(FEATURE_NAMES)
    DEFAULT_LM_BY_LANG: Dict[str, str] = dict(DEFAULT_LM_BY_LANG)

    def __init__(
        self,
        lang: str = "en",
        device: Optional[Union[str, torch.device]] = None,
        use_fp16: bool = True,
        max_length: int = 512,
        model_name: Optional[str] = None,
        load_model: bool = True,
    ):
        norm_lang = str(lang or "en").strip().lower()
        if norm_lang not in self.DEFAULT_LM_BY_LANG:
            raise ValueError(
                f"Ngôn ngữ '{lang}' không được hỗ trợ. Chọn trong: {list(self.DEFAULT_LM_BY_LANG.keys())}"
            )
        self.lang = norm_lang
        self.model_name = model_name or self.DEFAULT_LM_BY_LANG[self.lang]

        if device is None:
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        elif isinstance(device, str):
            self.device = torch.device(device)
        else:
            self.device = device

        self.use_fp16 = bool(use_fp16) and (self.device.type == "cuda")
        self.max_length = max(16, int(max_length))
        self.tokenizer = None
        self.model = None
        self._lock = threading.Lock()

        if load_model:
            self._load_lm()

    def _load_lm(self) -> None:
        """Nạp Causal LM & Tokenizer ưu tiên cache cục bộ (`local_files_only=True`) trước khi tải HF Hub."""
        try:
            tokenizer = AutoTokenizer.from_pretrained(self.model_name, local_files_only=True)
        except Exception:
            tokenizer = AutoTokenizer.from_pretrained(self.model_name)

        if tokenizer.pad_token is None:
            if tokenizer.eos_token is not None:
                tokenizer.pad_token = tokenizer.eos_token
            elif tokenizer.unk_token is not None:
                tokenizer.pad_token = tokenizer.unk_token
            elif tokenizer.bos_token is not None:
                tokenizer.pad_token = tokenizer.bos_token
            else:
                # Tránh add_special_tokens() làm resize_token_embeddings ngẫu nhiên trên NlpHUST/gpt2-vietnamese
                # Mọi vị trí pad đều bị loại hoàn toàn qua attention_mask == 0 trước khi tính thống kê LM.
                tokenizer.pad_token_id = 0
        tokenizer.padding_side = "right"

        try:
            model = AutoModelForCausalLM.from_pretrained(self.model_name, local_files_only=True)
        except Exception:
            model = AutoModelForCausalLM.from_pretrained(self.model_name)

        if len(tokenizer) > model.get_input_embeddings().weight.shape[0]:
            model.resize_token_embeddings(len(tokenizer), mean_resizing=False)

        model.eval()
        # Nạp trên CPU -> chuyển FP16 -> đẩy lên GPU để tối thiểu hóa đỉnh VRAM
        if self.use_fp16:
            model = model.half()
        model = model.to(self.device)

        max_pos = getattr(model.config, "n_positions", None) or getattr(
            model.config, "max_position_embeddings", 1024
        )
        self.max_length = min(self.max_length, int(max_pos))
        self.tokenizer = tokenizer
        self.model = model

    def _dict_to_vector(self, feat_dict: Dict[str, float]) -> np.ndarray:
        vec = np.array([_safe_float(feat_dict.get(k, 0.0)) for k in self.FEATURE_NAMES], dtype=np.float32)
        return np.nan_to_num(vec, nan=0.0, posinf=0.0, neginf=0.0).astype(np.float32, copy=False)

    def _extract_lm_chunk(self, texts: List[str]) -> List[Dict[str, float]]:
        """Chạy 1 lượt forward pass FP16 trên 1 mini-batch văn bản và trả về danh sách dict LM stats."""
        if self.model is None or self.tokenizer is None:
            raise RuntimeError("Mô hình Causal LM chưa được nạp hoặc đã gọi unload().")

        n = len(texts)
        lm_dicts: List[Optional[Dict[str, float]]] = [None] * n
        non_empty_indices = [idx for idx, t in enumerate(texts) if t]

        if not non_empty_indices:
            return [_zero_lm_feature_dict() for _ in range(n)]

        non_empty_texts = [texts[idx] for idx in non_empty_indices]
        encoded = self.tokenizer(
            non_empty_texts,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=self.max_length,
            add_special_tokens=False,
        )

        input_ids_cpu = encoded["input_ids"]
        attn_mask_cpu = encoded["attention_mask"]

        if input_ids_cpu.ndim != 2 or input_ids_cpu.shape[1] < 2:
            for idx in range(n):
                lm_dicts[idx] = _zero_lm_feature_dict()
            return lm_dicts  # type: ignore[return-value]

        autocast_ctx = (
            (lambda: torch.amp.autocast("cuda", enabled=True))
            if self.use_fp16
            else nullcontext
        )

        with self._lock:
            with torch.inference_mode():
                input_ids = input_ids_cpu.to(self.device, non_blocking=(self.device.type == "cuda"))
                attention_mask = attn_mask_cpu.to(self.device, non_blocking=(self.device.type == "cuda"))
                with autocast_ctx():
                    outputs = self.model(
                        input_ids=input_ids,
                        attention_mask=attention_mask,
                        use_cache=False,
                    )
                    logits = outputs.logits

                chunk_stats = compute_lm_stats_from_logits(
                    logits=logits,
                    input_ids=input_ids,
                    attention_mask=attention_mask,
                )
                del input_ids, attention_mask, outputs, logits

        for pos, orig_idx in enumerate(non_empty_indices):
            d_stat = chunk_stats[pos]
            n_tok = int(attn_mask_cpu[pos].sum().item())
            # Tính tỉ lệ BPE fertility (tokens / words) trên đúng đoạn đã cắt theo max_length
            n_words = max(1, len(non_empty_texts[pos].split()))
            # Nếu văn bản bị truncate tại max_length, chuẩn hóa theo số từ thực tế đã được mã hóa
            if n_tok >= self.max_length:
                decoded_len_words = max(1, len(self.tokenizer.decode(input_ids_cpu[pos][:n_tok], skip_special_tokens=True).split()))
                d_stat["tokens_per_word"] = _safe_float(n_tok / decoded_len_words)
            else:
                d_stat["tokens_per_word"] = _safe_float(n_tok / n_words)
            lm_dicts[orig_idx] = d_stat

        for idx in range(n):
            if lm_dicts[idx] is None:
                lm_dicts[idx] = _zero_lm_feature_dict()

        return lm_dicts  # type: ignore[return-value]

    def extract_dict(self, text: str) -> Dict[str, float]:
        """Trích xuất đầy đủ từ điển đặc trưng (Zero-Shot LM + XAI) cho 1 văn bản."""
        clean = str(text or "").strip()
        lm_stats = self._extract_lm_chunk([clean])[0] if clean else _zero_lm_feature_dict()
        xai_stats = extract_xai_features(clean, lang=self.lang)
        merged = {}
        merged.update(lm_stats)
        merged.update(xai_stats)
        return merged

    def extract_one(self, text: str) -> np.ndarray:
        """Trích xuất vector đặc trưng cố định shape `(len(FEATURE_NAMES),)` cho 1 văn bản."""
        return self._dict_to_vector(self.extract_dict(text))

    def extract_batch(self, texts: Sequence[str], batch_size: int = 8) -> np.ndarray:
        """
        Trích xuất ma trận đặc trưng shape `(N, len(FEATURE_NAMES))` cho danh sách văn bản.
        Tự động gom cụm độ dài (length sorting) để giảm padding thừa rồi khôi phục đúng thứ tự gốc.
        """
        n_texts = len(texts)
        if n_texts == 0:
            return np.zeros((0, self.NUM_FEATURES), dtype=np.float32)

        safe_bs = max(1, int(batch_size))
        cleaned = [str(t).strip() if t is not None else "" for t in texts]

        # Sắp xếp theo độ dài chuỗi khi số mẫu > batch_size để tối ưu tốc độ & VRAM
        if n_texts > safe_bs:
            order = sorted(range(n_texts), key=lambda idx: len(cleaned[idx]))
            ordered_texts = [cleaned[idx] for idx in order]
        else:
            order = None
            ordered_texts = cleaned

        ordered_matrix = np.zeros((n_texts, self.NUM_FEATURES), dtype=np.float32)

        for start in range(0, n_texts, safe_bs):
            end = min(start + safe_bs, n_texts)
            chunk = ordered_texts[start:end]
            lm_list = self._extract_lm_chunk(chunk)
            for offset, (txt, lm_d) in enumerate(zip(chunk, lm_list)):
                xai_d = extract_xai_features(txt, lang=self.lang)
                merged = {}
                merged.update(lm_d)
                merged.update(xai_d)
                ordered_matrix[start + offset] = self._dict_to_vector(merged)

        if order is not None:
            restored = np.empty_like(ordered_matrix)
            for pos, orig_idx in enumerate(order):
                restored[orig_idx] = ordered_matrix[pos]
            return restored

        return ordered_matrix

    def unload(self) -> None:
        """Giải phóng sạch mô hình Causal LM và bộ nhớ CUDA VRAM."""
        if self.model is not None:
            try:
                self.model.to("cpu")
            except Exception:
                pass
            del self.model
            self.model = None
        if self.tokenizer is not None:
            del self.tokenizer
            self.tokenizer = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            try:
                torch.cuda.ipc_collect()
            except Exception:
                pass

    def __enter__(self) -> "ZeroShotFeatureExtractor":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.unload()


# ==============================================================================
# 5. ĐẶC TRƯNG KHOẢNG CÁCH DỊ THƯỜNG SO VỚI PHÂN PHỐI HUMAN (UNSUPERVISED 0-LEAK)
# ==============================================================================

HUMAN_NORM_FEATURE_NAMES: List[str] = [
    "zs_human_mahalanobis",
    "zs_ll_abs_z",
    "zs_low_ll_tail_z",
    "zs_high_rank_tail_z",
    "zs_spike_tail_z",
    "zs_bpe_fertility_z",
]


def fit_human_normality_stats(
    zs_human_matrix: np.ndarray,
    zs_names: List[str],
) -> Dict[str, Any]:
    """
    Học phân phối chuẩn hóa THUẦN TÚY TỪ VĂN BẢN NGƯỜI THẬT (label==0 trong Validation).
    Tuyệt đối không dùng dữ liệu AI hay Hold-Out LLM -> 0% Data Leakage.
    """
    arr = np.asarray(zs_human_matrix, dtype=np.float64)
    lm_cols = [i for i, n in enumerate(zs_names) if n in LM_FEATURE_NAMES]
    if not lm_cols:
        lm_cols = list(range(min(len(LM_FEATURE_NAMES), arr.shape[1])))
    sub = np.nan_to_num(arr[:, lm_cols], nan=0.0, posinf=0.0, neginf=0.0)
    mu = np.mean(sub, axis=0)
    sd = np.std(sub, axis=0) + 1e-5
    z = (sub - mu) / sd
    cov = np.cov(z, rowvar=False) if z.shape[0] > len(lm_cols) + 5 else np.eye(len(lm_cols))
    cov_reg = cov + 0.20 * np.eye(len(lm_cols))
    inv_cov = np.linalg.pinv(cov_reg)
    return {
        "lm_col_names": [zs_names[i] for i in lm_cols],
        "mu": mu.tolist(),
        "sd": sd.tolist(),
        "inv_cov": inv_cov.tolist(),
    }


def compute_human_normality_features(
    zs_matrix: np.ndarray,
    zs_names: List[str],
    stats: Dict[str, Any],
) -> np.ndarray:
    """
    Tính 5 đặc trưng khoảng cách dị thường 2 phía so với phân phối Người thật:
    - Bắt đối xứng cả AI quá mượt (ll_mean quá cao) lẫn AI dịch chuyển phân phối / ngoại lai (ll_q05 quá thấp, spike cao).
    """
    arr = np.asarray(zs_matrix, dtype=np.float64)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    name_to_idx = {n: i for i, n in enumerate(zs_names)}
    lm_names = list(stats["lm_col_names"])
    cols = [arr[:, name_to_idx[n]] if n in name_to_idx else np.zeros(arr.shape[0]) for n in lm_names]
    sub = np.nan_to_num(np.column_stack(cols), nan=0.0, posinf=0.0, neginf=0.0)

    mu = np.asarray(stats["mu"], dtype=np.float64)
    sd = np.asarray(stats["sd"], dtype=np.float64)
    inv_cov = np.asarray(stats["inv_cov"], dtype=np.float64)

    z = np.clip((sub - mu) / sd, -15.0, 15.0)
    # Regularized Mahalanobis distance
    maha_sq = np.einsum("ij,jk,ik->i", z, inv_cov, z)
    maha = np.sqrt(np.maximum(maha_sq, 0.0) / max(len(lm_names), 1))

    def _col_z(col_name: str) -> np.ndarray:
        if col_name in lm_names:
            return z[:, lm_names.index(col_name)]
        return np.zeros(arr.shape[0], dtype=np.float64)

    ll_abs = np.abs(_col_z("ll_mean"))
    low_ll_tail = np.maximum(0.0, -_col_z("ll_q05")) if "ll_q05" in lm_names else np.maximum(0.0, -_col_z("ll_q10"))
    high_rank_tail = np.maximum(0.0, _col_z("log_rank_q90")) if "log_rank_q90" in lm_names else np.maximum(0.0, _col_z("log_rank_mean"))
    spike_tail = np.maximum(0.0, _col_z("surprisal_spike_ratio")) if "surprisal_spike_ratio" in lm_names else np.maximum(0.0, _col_z("entropy_mean"))
    bpe_fert = np.maximum(0.0, _col_z("tokens_per_word")) if "tokens_per_word" in lm_names else np.zeros(arr.shape[0], dtype=np.float64)

    out = np.column_stack([maha, ll_abs, low_ll_tail, high_rank_tail, spike_tail, bpe_fert])
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)


# ==============================================================================
# 6. ĐẶC TRƯNG ĐỐI CHIẾU ĐA NGÔN NGỮ (CROSS-LM BINOCULARS CONTRAST — 0 MB EXTRA VRAM)
# ==============================================================================

EN_CROSS_LM_FEATURE_NAMES: List[str] = [f"en_{name}" for name in LM_FEATURE_NAMES]

CROSS_LM_CONTRAST_NAMES: List[str] = [
    "x_ll_diff",
    "x_ll_ratio",
    "x_bpe_ratio",
    "x_ent_diff",
    "x_curv_diff",
]

CROSS_LM_ALL_FEATURE_NAMES: List[str] = EN_CROSS_LM_FEATURE_NAMES + CROSS_LM_CONTRAST_NAMES


def compute_cross_lm_features(
    vi_zs_matrix: np.ndarray,
    vi_zs_names: List[str],
    en_zs_matrix: np.ndarray,
    en_zs_names: List[str],
) -> np.ndarray:
    """
    Tính 21 đặc trưng đối chiếu đa ngôn ngữ (16 LM từ `gpt2` EN + 5 độ lệch Cross-LM
    giữa `NlpHUST/gpt2-vietnamese` và `gpt2` EN) cho văn bản Tiếng Việt.
    - Chi phí VRAM bổ sung trong production = 0 MB (tái sử dụng `gpt2` đã nạp cho tuyến EN).
    - Bắt nhạy các LLM đa ngôn ngữ / hướng Anh hóa (calque, lệch BPE, lệch perplexity EN vs VI).
    """
    vi_arr = np.asarray(vi_zs_matrix, dtype=np.float64)
    en_arr = np.asarray(en_zs_matrix, dtype=np.float64)
    if vi_arr.ndim == 1:
        vi_arr = vi_arr.reshape(1, -1)
    if en_arr.ndim == 1:
        en_arr = en_arr.reshape(1, -1)
    n_rows = vi_arr.shape[0]
    if en_arr.shape[0] != n_rows:
        raise ValueError(f"Lệch số dòng giữa VI ZS ({n_rows}) và EN ZS ({en_arr.shape[0]}).")

    vi_idx = {name: i for i, name in enumerate(vi_zs_names)}
    en_idx = {name: i for i, name in enumerate(en_zs_names)}

    def _get(arr: np.ndarray, idx_map: Dict[str, int], col: str, default: float = 0.0) -> np.ndarray:
        if col in idx_map:
            return arr[:, idx_map[col]]
        return np.full(n_rows, default, dtype=np.float64)

    en_lm_block = np.column_stack([_get(en_arr, en_idx, name) for name in LM_FEATURE_NAMES])

    vi_ll = _get(vi_arr, vi_idx, "ll_mean")
    en_ll = _get(en_arr, en_idx, "ll_mean")
    vi_tpw = _get(vi_arr, vi_idx, "tokens_per_word", 1.0)
    en_tpw = _get(en_arr, en_idx, "tokens_per_word", 1.0)
    vi_ent = _get(vi_arr, vi_idx, "entropy_mean")
    en_ent = _get(en_arr, en_idx, "entropy_mean")
    vi_curv = _get(vi_arr, vi_idx, "curvature")
    en_curv = _get(en_arr, en_idx, "curvature")

    x_ll_diff = vi_ll - en_ll
    x_ll_ratio = np.clip(vi_ll / np.where(np.abs(en_ll) < 1e-4, -1e-4, en_ll), -10.0, 10.0)
    x_bpe_ratio = np.clip(en_tpw / np.maximum(vi_tpw, 0.2), 0.0, 20.0)
    x_ent_diff = vi_ent - en_ent
    x_curv_diff = vi_curv - en_curv

    contrast_block = np.column_stack([x_ll_diff, x_ll_ratio, x_bpe_ratio, x_ent_diff, x_curv_diff])
    out = np.hstack([en_lm_block, contrast_block])
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)
