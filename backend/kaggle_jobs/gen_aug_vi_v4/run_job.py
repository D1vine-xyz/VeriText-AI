"""
Kaggle Tesla T4 Job: Sinh dữ liệu đối chứng Paired Counterfactual đa họ LLM cho Tiếng Việt (v4)
trên vietnamese_v3_train.csv (10.500) và vietnamese_v3_val.csv (2.250).

Tuân thủ tuyệt đối ml-unseen-gate.md:
  - Clone từ https://github.com/D1vine-xyz/VeriText-AI.git vào /tmp/VeriText-AI
  - CẤM tuyệt đối Data Leakage: assert 0 trùng SHA-256 với vietnamese_v3_test.csv
  - CẤM tuyệt đối Qwen/* hoặc Phi-* (chỉ dùng Google Gemma-2, Meta Llama-3.2 và kiểm chứng Falcon-3)
  - Kiểm tra chất lượng Tiếng Việt (>= 15 từ, mật độ dấu >= 0.025) và cân bằng chính xác 50/50 sample_weight
"""

import gc
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import pandas as pd
import torch


REPO_URL = "https://github.com/D1vine-xyz/VeriText-AI.git"
CLONE_DIR = "/tmp/VeriText-AI"
OUTPUT_DIR = Path("/kaggle/working")
SEED = 42
CHECKPOINT_EVERY = 200
MAX_RETRIES = 2

MODEL_SPECS: Dict[str, Dict[str, Any]] = {
    "gemma2": {"key": "gemma2", "model_name": "unsloth/gemma-2-2b-it", "batch_size": 24, "attn": "eager"},
    "llama32": {"key": "llama32", "model_name": "unsloth/Llama-3.2-3B-Instruct", "batch_size": 24, "attn": "sdpa"},
    "falcon3": {"key": "falcon3", "model_name": "tiiuae/Falcon3-3B-Instruct", "batch_size": 24, "attn": "sdpa"},
}

TRAIN_HUMAN_QUOTAS: Dict[str, int] = {
    "Sach_TriThuc": 420,
    "PhapLuat_ChinhThong": 350,
    "HocThuat_BachKhoa": 560,
    "GiaoDuc_HocThuat": 380,
    "CongNghe_KhoaHoc": 560,
    "BaoChi_TruyenThong": 480,
    "HocThuat_Web_Pre2020": 240,
    "VanTho_TruyenThong": 220,
    "DoiSong_Ngan": 160,
    "TruyenNgan": 130,
    "CNTT_KyThuat_ThucTe": 280,
    "VanHoc_KinhDien": 220,
    "Blog_TuThuat_Ngoi1": 200,
}

CYCLE_50_35_15 = [
    "gemma2", "llama32", "gemma2", "falcon3", "gemma2",
    "llama32", "gemma2", "llama32", "gemma2", "falcon3",
    "gemma2", "llama32", "gemma2", "llama32", "gemma2",
    "falcon3", "gemma2", "llama32", "gemma2", "llama32",
]

CYCLE_60_40 = ["gemma2", "llama32", "gemma2", "llama32", "gemma2"]

REWRITE_STYLES_VI: List[Tuple[str, str]] = [
    (
        "student_natural",
        "Hãy viết lại đoạn văn sau theo văn phong tự nhiên, gần gũi như sinh viên Việt Nam tự diễn đạt lại kiến thức bằng lời văn của mình, đổi mới toàn bộ cấu trúc câu.",
    ),
    (
        "academic_coherent",
        "Hãy biên tập và viết lại đoạn văn sau theo văn phong học thuật tiếng Việt mạch lạc, chặt chẽ, giữ chính xác thuật ngữ và thông tin chuyên môn nhưng sử dụng cách hành văn khác hẳn bản gốc.",
    ),
    (
        "genre_faithful_restructured",
        "Hãy giữ đúng sắc thái thể loại (báo chí, văn học, pháp luật hoặc kỹ thuật) và toàn bộ ý chính của đoạn văn sau, nhưng viết lại hoàn toàn bằng cấu trúc câu và từ ngữ mới tự nhiên.",
    ),
    (
        "concise_anti_cliche",
        "Hãy viết lại đoạn văn sau thật cô đọng, súc tích bằng tiếng Việt tự nhiên, tuyệt đối tránh các cụm từ sáo rỗng kiểu máy móc như 'Tóm lại', 'Trong bối cảnh hiện nay', 'Không thể phủ nhận rằng' hay 'Nhìn chung'.",
    ),
]

VI_DIACRITIC_CHARS = set(
    "àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩị"
    "òóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ"
    "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊ"
    "ÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ"
)

_PREAMBLE_RE = re.compile(
    r"^(?:"
    r"(?:chắc\s+chắn\s+rồi|vâng|dạ)[!,.\s]+|"
    r"dưới\s+đây\s+là\s+[^:\n]*:|"
    r"đây\s+là\s+(?:đoạn\s+văn|bản)\s+[^:\n]*:|"
    r"bản\s+viết\s+lại[^:\n]*:|"
    r"đoạn\s+văn\s+(?:đã\s+)?viết\s+lại[^:\n]*:|"
    r"(?:sure|certainly)[!,.\s]+|"
    r"(?:here\s+is|below\s+is)\s+[^:\n]*:"
    r")\s*",
    flags=re.IGNORECASE,
)


def sha256_norm(text: str) -> str:
    """Chuẩn hóa văn bản và băm SHA-256 để kiểm tra chống leakage Test."""
    return hashlib.sha256(str(text or "").strip().encode("utf-8")).hexdigest()


def assert_no_forbidden_models() -> None:
    """Bảo vệ quy tắc Leave-One-LLM-Family-Out: cấm tuyệt đối Qwen hoặc Phi."""
    for spec in MODEL_SPECS.values():
        low = spec["model_name"].lower()
        assert "qwen" not in low and "phi" not in low, f"VI PHẠM CẤM LEAKAGE: {spec['model_name']}"


def setup_environment() -> Path:
    """Kiểm tra quy tắc chống leakage, GPU, phiên bản transformers và clone VeriText-AI."""
    assert_no_forbidden_models()
    print("=" * 76, flush=True)
    print("  VERITEXT AI v4 — SINH DỮ LIỆU ĐỐI CHỨNG TIẾNG VIỆT (vietnamese_v4)", flush=True)
    print("=" * 76, flush=True)
    print(f"[*] PyTorch: {torch.__version__} | CUDA: {torch.cuda.is_available()}", flush=True)
    if torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        print(f"[*] GPU: {props.name} ({props.total_memory / (1024 ** 3):.2f} GB)", flush=True)

    try:
        import transformers
        ver_parts = tuple(int(x) for x in transformers.__version__.split(".")[:2])
        print(f"[*] Transformers hiện có: {transformers.__version__}", flush=True)
        if ver_parts < (4, 44):
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "-q", "-U", "transformers", "accelerate"],
                check=True,
            )
    except Exception:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "-U", "transformers", "accelerate"],
            check=True,
        )

    if os.path.exists(CLONE_DIR):
        shutil.rmtree(CLONE_DIR, ignore_errors=True)
    print(f"[*] Đang clone {REPO_URL} -> {CLONE_DIR}...", flush=True)
    subprocess.run(["git", "clone", "--depth", "1", REPO_URL, CLONE_DIR], check=True)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    backend_dir = Path(CLONE_DIR) / "backend"
    for fn in ("vietnamese_v3_train.csv", "vietnamese_v3_val.csv", "vietnamese_v3_test.csv"):
        assert (backend_dir / "data" / fn).exists(), f"Thiếu dữ liệu {fn}"
    return backend_dir


def clean_llm_output(text: str) -> str:
    """Làm sạch markdown code fence, preamble dẫn nhập và dấu ngoặc kép bao ngoài."""
    s = (text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    for _ in range(2):
        prev = s
        s = _PREAMBLE_RE.sub("", s).strip()
        if s == prev:
            break
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("“") and s.endswith("”")):
        s = s[1:-1].strip()
    return s


def vi_diacritic_ratio(text: str) -> float:
    """Tính tỷ lệ ký tự có dấu tiếng Việt trên tổng độ dài văn bản."""
    s = (text or "").strip()
    if not s:
        return 0.0
    return sum(1 for ch in s if ch in VI_DIACRITIC_CHARS) / len(s)


def is_valid_vi_generation(cleaned: str, orig_text: str, min_diacritic: float = 0.025) -> Tuple[bool, str]:
    """Kiểm tra chất lượng tiếng Việt (>= 15 từ, không rò CJK, mật độ dấu >= ngưỡng)."""
    words = cleaned.split()
    if len(words) < 15:
        return False, f"too_short({len(words)})"
    if sum(1 for ch in cleaned if "\u4e00" <= ch <= "\u9fff") > 3:
        return False, "cjk_leak"
    ratio = vi_diacritic_ratio(cleaned)
    if ratio < min_diacritic:
        return False, f"low_vi_diacritics({ratio:.4f})"
    clipped_orig = " ".join((orig_text or "").split()[:220]).strip().lower()
    if cleaned.strip().lower() == clipped_orig:
        return False, "verbatim_copy"
    return True, "ok"


def select_by_genre_quotas(df: pd.DataFrame, label_val: int, quotas: Dict[str, int], seed: int) -> pd.DataFrame:
    """Chọn mẫu cố định phủ đủ 13 thể loại Human theo quota chỉ định."""
    sub = df[df["label"] == label_val].copy()
    parts: List[pd.DataFrame] = []
    for i, (gen, quota) in enumerate(quotas.items()):
        gen_df = sub[sub["genre"] == gen]
        if len(gen_df) < quota:
            raise ValueError(f"Genre {gen} (label={label_val}) chỉ có {len(gen_df)} < {quota}")
        parts.append(gen_df.sample(n=quota, random_state=seed + i))
    return pd.concat(parts, axis=0)


def select_stratified(df: pd.DataFrame, label_val: int, target_n: int, seed: int) -> pd.DataFrame:
    """Lấy mẫu phân tầng chính xác target_n dòng theo phân bố genre (largest-remainder)."""
    sub = df[df["label"] == label_val].copy()
    counts = sub["genre"].value_counts()
    total = int(counts.sum())
    exact = {gen: (cnt / total) * target_n for gen, cnt in counts.items()}
    alloc = {gen: int(val) for gen, val in exact.items()}
    rem = target_n - sum(alloc.values())
    for gen in sorted(exact.keys(), key=lambda g: exact[g] - alloc[g], reverse=True):
        if rem <= 0:
            break
        if alloc[gen] < counts[gen]:
            alloc[gen] += 1
            rem -= 1
    parts = [
        sub[sub["genre"] == gen].sample(n=n_take, random_state=seed + i)
        for i, (gen, n_take) in enumerate(alloc.items())
        if n_take > 0
    ]
    out = pd.concat(parts, axis=0)
    assert len(out) == target_n, f"Stratified sample lệch kích thước: {len(out)} != {target_n}"
    return out


def assign_families_by_cycle(df: pd.DataFrame, cycle: List[str], seed: int) -> pd.DataFrame:
    """Phân bổ mẫu phân tầng theo genre cho các họ LLM theo chu kỳ tỷ trọng."""
    df_shuf = df.sample(frac=1.0, random_state=seed).copy()
    df_shuf = df_shuf.sort_values("genre", kind="mergesort")
    n_cyc = len(cycle)
    df_shuf["llm_key"] = [cycle[i % n_cyc] for i in range(len(df_shuf))]
    df_shuf["style_idx"] = [i % len(REWRITE_STYLES_VI) for i in range(len(df_shuf))]
    return df_shuf


def build_vi_prompt(text: str, mode: str, style_idx: int, retry_attempt: int = 0) -> Tuple[str, str]:
    """Tạo (system_prompt, user_prompt) đa phong cách Tiếng Việt."""
    clipped = " ".join((text or "").split()[:220])
    word_target = max(35, len(clipped.split()))

    sys_p = (
        "Bạn là biên tập viên tiếng Việt chuyên nghiệp. "
        "Chỉ xuất ra đúng MỘT đoạn văn tiếng Việt có dấu hoàn chỉnh đã viết lại, "
        "không kèm lời mở đầu, giải thích, gạch đầu dòng hay dấu ngoặc kép."
    )
    if retry_attempt >= 1:
        sys_p += (
            " BẮT BUỘC sử dụng 100% tiếng Việt có dấu chuẩn xác (tuyệt đối không chuyển sang tiếng Anh hay chữ Hán) "
            "và độ dài tối thiểu 40 từ."
        )

    if mode == "paraphrase_ai":
        usr_p = (
            f"Hãy diễn đạt lại hoàn toàn đoạn văn tiếng Việt sau để câu chữ tự nhiên, mạch lạc như người Việt tự viết, "
            f"thay đổi cấu trúc câu, giữ nguyên ý chính và độ dài khoảng {word_target} từ:\n\n{clipped}"
        )
    else:
        _, style_desc = REWRITE_STYLES_VI[style_idx % len(REWRITE_STYLES_VI)]
        usr_p = (
            f"{style_desc} Giữ nguyên ý chính, thông tin cốt lõi và độ dài khoảng {word_target} từ. "
            f"Đoạn văn gốc:\n\n{clipped}"
        )

    if retry_attempt >= 2:
        usr_p = (
            f"Viết lại đoạn văn sau thành một đoạn văn tiếng Việt có dấu hoàn chỉnh (~{word_target} từ) "
            f"với cách đặt câu hoàn toàn mới. Chỉ xuất ra đoạn văn đã viết lại:\n\n{clipped}"
        )
    return sys_p, usr_p


def format_chat_prompt(tok: Any, sys_p: str, usr_p: str, model_name: str) -> str:
    """Gộp system vào đầu user nếu là Gemma-2 (do Gemma-2 không hỗ trợ role system)."""
    if "gemma" not in model_name.lower():
        try:
            msgs = [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}]
            return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        except Exception:
            pass
    merged = [{"role": "user", "content": f"{sys_p}\n\n{usr_p}"}]
    return tok.apply_chat_template(merged, tokenize=False, add_generation_prompt=True)


def run_batch_with_oom_backoff(
    model: Any,
    tok: Any,
    prompts: List[str],
    device: str,
    max_new_tokens: int,
    temperature: float,
    repetition_penalty: float,
    batch_size: int,
) -> Tuple[List[str], int]:
    """Sinh văn bản theo batch trên GPU với OOM backoff và greedy fallback."""
    outputs: List[str] = []
    cur_bs = batch_size
    idx = 0

    while idx < len(prompts):
        sub_prompts = prompts[idx : idx + cur_bs]
        try:
            enc = tok(
                sub_prompts,
                return_tensors="pt",
                padding=True,
                truncation=True,
                max_length=1024,
            ).to(device)
            prompt_len = enc["input_ids"].shape[1]
            with torch.inference_mode():
                gen_ids = model.generate(
                    **enc,
                    max_new_tokens=max_new_tokens,
                    do_sample=True,
                    temperature=temperature,
                    top_p=0.90,
                    repetition_penalty=repetition_penalty,
                    pad_token_id=tok.pad_token_id,
                    use_cache=True,
                )
            for b_i in range(len(sub_prompts)):
                outputs.append(tok.decode(gen_ids[b_i, prompt_len:], skip_special_tokens=True))
            idx += len(sub_prompts)
        except RuntimeError as err:
            err_str = str(err).lower()
            is_oom = "out of memory" in err_str or isinstance(err, torch.cuda.OutOfMemoryError)
            if is_oom and cur_bs > 1:
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                new_bs = max(1, cur_bs // 2)
                print(f"    [!] CUDA OOM tại batch_size={cur_bs} -> hạ xuống {new_bs}", flush=True)
                cur_bs = new_bs
                continue
            if "probability tensor contains" in err_str or "inf" in err_str or "nan" in err_str:
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                print("    [!] Sampling inf/nan -> fallback greedy decoding cho chunk hiện tại", flush=True)
                enc = tok(sub_prompts, return_tensors="pt", padding=True, truncation=True, max_length=1024).to(device)
                prompt_len = enc["input_ids"].shape[1]
                with torch.inference_mode():
                    gen_ids = model.generate(
                        **enc,
                        max_new_tokens=max_new_tokens,
                        do_sample=False,
                        repetition_penalty=repetition_penalty,
                        pad_token_id=tok.pad_token_id,
                        use_cache=True,
                    )
                for b_i in range(len(sub_prompts)):
                    outputs.append(tok.decode(gen_ids[b_i, prompt_len:], skip_special_tokens=True))
                idx += len(sub_prompts)
                continue
            raise
    return outputs, cur_bs


def load_hf_causal_lm(spec: Dict[str, Any], device: str, dtype: torch.dtype) -> Tuple[Any, Any]:
    """Nạp model & tokenizer với left-padding."""
    from transformers import AutoModelForCausalLM, AutoTokenizer

    model_name = spec["model_name"]
    attn_pref = spec.get("attn", "sdpa")
    tok = AutoTokenizer.from_pretrained(model_name)
    tok.padding_side = "left"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    try:
        model = AutoModelForCausalLM.from_pretrained(
            model_name,
            torch_dtype=dtype,
            attn_implementation=attn_pref,
            low_cpu_mem_usage=True,
        ).to(device)
    except Exception:
        model = AutoModelForCausalLM.from_pretrained(
            model_name,
            torch_dtype=dtype,
            low_cpu_mem_usage=True,
        ).to(device)
    model.eval()
    return model, tok


def unload_model(model: Any, tok: Any, tag: str) -> None:
    """Giải phóng sạch GPU VRAM giữa các model."""
    del model
    del tok
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    print(f"[v] Đã giải phóng GPU VRAM sau [{tag}]", flush=True)


def probe_falcon3_vietnamese(
    train_df: pd.DataFrame,
    device: str,
    dtype: torch.dtype,
) -> Tuple[bool, Dict[str, Any], Any, Any]:
    """
    Kiểm tra nhanh 2 câu Tiếng Việt trên tiiuae/Falcon3-3B-Instruct.
    Nếu mật độ dấu tiếng Việt >= 0.03 (và hợp lệ cả 2 câu) thì dùng cho 15%;
    nếu không đạt, giải phóng Falcon3 và phân bổ 60% Gemma-2 + 40% Llama-3.2.
    """
    spec = MODEL_SPECS["falcon3"]
    print("\n[*] Đang kiểm tra năng lực Tiếng Việt của Falcon3-3B-Instruct trên 2 câu mẫu...", flush=True)
    samples = []
    for gen_name in ("BaoChi_TruyenThong", "CNTT_KyThuat_ThucTe"):
        sub = train_df[(train_df["label"] == 0) & (train_df["genre"] == gen_name)]
        samples.append(str(sub.iloc[0]["text"]))

    model = None
    tok = None
    try:
        model, tok = load_hf_causal_lm(spec, device, dtype)
        prompts = []
        for idx, txt in enumerate(samples):
            sys_p, usr_p = build_vi_prompt(txt, mode="rewrite_human", style_idx=idx, retry_attempt=0)
            prompts.append(format_chat_prompt(tok, sys_p, usr_p, spec["model_name"]))

        raw_outs, _ = run_batch_with_oom_backoff(model, tok, prompts, device, 320, 0.70, 1.08, 2)
        cleaned_outs = [clean_llm_output(o) for o in raw_outs]
        ratios = [vi_diacritic_ratio(c) for c in cleaned_outs]
        valid_flags = [is_valid_vi_generation(c, s, min_diacritic=0.03)[0] for c, s in zip(cleaned_outs, samples)]
        avg_ratio = sum(ratios) / len(ratios)
        passed = all(valid_flags) and min(ratios) >= 0.03

        probe_info = {
            "passed": bool(passed),
            "ratios": [round(r, 4) for r in ratios],
            "avg_ratio": round(avg_ratio, 4),
            "valid_flags": valid_flags,
            "previews": [c[:140] for c in cleaned_outs],
        }
        print(f"    [Falcon3 Probe] passed={passed} | ratios={probe_info['ratios']} | avg={avg_ratio:.4f}", flush=True)
        for p_i, prev in enumerate(probe_info["previews"]):
            print(f"      Câu {p_i+1}: {prev!r}", flush=True)

        if passed:
            return True, probe_info, model, tok

        unload_model(model, tok, "falcon3_probe_rejected")
        return False, probe_info, None, None
    except Exception as exc:
        print(f"[!] Falcon3 probe lỗi: {exc} -> Chuyển sang Gemma2 (60%) + Llama3.2 (40%)", flush=True)
        if model is not None or tok is not None:
            unload_model(model, tok, "falcon3_probe_error")
        return False, {"passed": False, "error": str(exc)}, None, None


def run_tasks_with_loaded_model(
    spec: Dict[str, Any],
    model: Any,
    tok: Any,
    tasks: List[Dict[str, Any]],
    device: str,
    ckpt_path: Path,
) -> List[Dict[str, Any]]:
    """Sinh toàn bộ nhiệm vụ VI được gán cho model đang nạp sẵn trên GPU."""
    fam_key = spec["key"]
    model_name = spec["model_name"]
    cur_bs = int(spec["batch_size"])
    print(f"\n[*] Chạy sinh Tiếng Việt cho [{fam_key}] ({model_name}): {len(tasks)} mẫu...", flush=True)
    t_fam = time.time()

    sorted_indices = sorted(range(len(tasks)), key=lambda i: len(tasks[i]["orig_text"]))
    processed = 0
    last_ckpt = 0

    start = 0
    while start < len(tasks):
        batch_idx = sorted_indices[start : start + cur_bs]
        prompts = []
        for t_i in batch_idx:
            it = tasks[t_i]
            sys_p, usr_p = build_vi_prompt(it["orig_text"], it["mode"], it["style_idx"], retry_attempt=0)
            prompts.append(format_chat_prompt(tok, sys_p, usr_p, model_name))

        raw_outs, cur_bs = run_batch_with_oom_backoff(model, tok, prompts, device, 380, 0.72, 1.08, cur_bs)
        for t_i, raw_out in zip(batch_idx, raw_outs):
            cleaned = clean_llm_output(raw_out)
            ok, _ = is_valid_vi_generation(cleaned, tasks[t_i]["orig_text"])
            tasks[t_i]["generated_text"] = cleaned
            tasks[t_i]["gen_ok"] = ok

        start += len(batch_idx)
        processed += len(batch_idx)
        if processed - last_ckpt >= CHECKPOINT_EVERY or processed == len(tasks):
            ok_cnt = sum(1 for t in tasks if t.get("gen_ok"))
            pd.DataFrame(tasks).to_csv(ckpt_path, index=False, encoding="utf-8-sig")
            last_ckpt = processed
            print(f"    [{fam_key}] {processed}/{len(tasks)} | gen_ok={ok_cnt} | bs={cur_bs} | {time.time() - t_fam:.1f}s", flush=True)

    for attempt in range(1, MAX_RETRIES + 1):
        failed = [i for i, t in enumerate(tasks) if not t.get("gen_ok")]
        if not failed:
            break
        print(f"    [{fam_key} Retry #{attempt}] {len(failed)} mẫu lỗi...", flush=True)
        for start in range(0, len(failed), cur_bs):
            batch_idx = failed[start : start + cur_bs]
            prompts = []
            for t_i in batch_idx:
                it = tasks[t_i]
                sys_p, usr_p = build_vi_prompt(it["orig_text"], it["mode"], it["style_idx"], retry_attempt=attempt)
                prompts.append(format_chat_prompt(tok, sys_p, usr_p, model_name))

            raw_outs, cur_bs = run_batch_with_oom_backoff(
                model, tok, prompts, device, 460, 0.65 if attempt == 1 else 0.55, 1.12, cur_bs
            )
            for t_i, raw_out in zip(batch_idx, raw_outs):
                cleaned = clean_llm_output(raw_out)
                ok, _ = is_valid_vi_generation(cleaned, tasks[t_i]["orig_text"])
                if ok or len(cleaned.split()) > len(tasks[t_i].get("generated_text", "").split()):
                    tasks[t_i]["generated_text"] = cleaned
                tasks[t_i]["gen_ok"] = ok
        pd.DataFrame(tasks).to_csv(ckpt_path, index=False, encoding="utf-8-sig")

    print(f"[v] Hoàn tất [{fam_key}] trong {time.time() - t_fam:.1f}s", flush=True)
    return tasks


def main() -> None:
    t0 = time.time()
    backend_dir = setup_environment()

    train_df = pd.read_csv(backend_dir / "data" / "vietnamese_v3_train.csv")
    val_df = pd.read_csv(backend_dir / "data" / "vietnamese_v3_val.csv")
    test_df = pd.read_csv(backend_dir / "data" / "vietnamese_v3_test.csv")
    test_hashes: Set[str] = {sha256_norm(t) for t in test_df["text"]}
    print(f"[*] Tập Test VI SHA-256 index: {len(test_hashes)} hashes", flush=True)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32

    # 1. Kiểm tra checkpoint có sẵn trong /kaggle/input/** để tái sử dụng (tiết kiệm GPU)
    def _find_precomputed_ckpt(fam: str) -> Any:
        input_root = Path("/kaggle/input")
        if input_root.exists():
            matches = list(input_root.rglob(f"ckpt_aug_vi_{fam}.csv"))
            if matches:
                return matches[0]
        return None

    pre_falcon = _find_precomputed_ckpt("falcon3")
    pre_llama = _find_precomputed_ckpt("llama32")
    falcon_model = None
    falcon_tok = None

    if pre_falcon is not None:
        print(f"[*] Phát hiện checkpoint Falcon3 có sẵn: {pre_falcon} -> Bỏ qua probe & sinh lại!", flush=True)
        falcon_ok = True
        probe_info = {"passed": True, "reused_ckpt": str(pre_falcon)}
        active_cycle = CYCLE_50_35_15
        run_order = ["falcon3", "llama32", "gemma2"]
        allocation_desc = {"gemma2": "50%", "llama32": "35%", "falcon3": "15%"}
    else:
        falcon_ok, probe_info, falcon_model, falcon_tok = probe_falcon3_vietnamese(train_df, device, dtype)
        if falcon_ok:
            active_cycle = CYCLE_50_35_15
            run_order = ["falcon3", "llama32", "gemma2"]
            allocation_desc = {"gemma2": "50%", "llama32": "35%", "falcon3": "15%"}
        else:
            active_cycle = CYCLE_60_40
            run_order = ["llama32", "gemma2"]
            allocation_desc = {"gemma2": "60%", "llama32": "40%", "falcon3": "0% (fallback)"}
    print(f"[*] Phân bổ tỷ trọng LLM VI: {allocation_desc}", flush=True)

    # 2. Chọn mẫu Train & Val phủ đủ 13 thể loại Human + 9 nhóm AI
    train_h_sel = assign_families_by_cycle(select_by_genre_quotas(train_df, 0, TRAIN_HUMAN_QUOTAS, SEED), active_cycle, SEED)
    train_a_sel = assign_families_by_cycle(select_stratified(train_df, 1, 400, SEED + 100), active_cycle, SEED + 101)
    val_h_sel = assign_families_by_cycle(select_stratified(val_df, 0, 800, SEED + 200), active_cycle, SEED + 201)
    val_a_sel = assign_families_by_cycle(select_stratified(val_df, 1, 150, SEED + 300), active_cycle, SEED + 301)

    paired_train_human_indices: Set[int] = set(int(idx) for idx in train_h_sel.index)

    def _to_tasks(df_part: pd.DataFrame, split: str, mode: str, aug_type: str) -> List[Dict[str, Any]]:
        res: List[Dict[str, Any]] = []
        for orig_idx, row in df_part.iterrows():
            res.append({
                "split": split,
                "orig_row_idx": int(orig_idx),
                "mode": mode,
                "aug_type": aug_type,
                "genre": str(row["genre"]),
                "orig_source": str(row["source"]),
                "orig_text": str(row["text"]),
                "llm_key": str(row["llm_key"]),
                "style_idx": int(row["style_idx"]),
                "generated_text": "",
                "gen_ok": False,
            })
        return res

    all_tasks = (
        _to_tasks(train_h_sel, "train", "rewrite_human", "paired_human_rewrite")
        + _to_tasks(train_a_sel, "train", "paraphrase_ai", "paraphrase_ai")
        + _to_tasks(val_h_sel, "val", "rewrite_human", "paired_human_rewrite")
        + _to_tasks(val_a_sel, "val", "paraphrase_ai", "paraphrase_ai")
    )
    print(f"[*] Tổng nhiệm vụ sinh Counterfactual VI: {len(all_tasks)} (4.600 Train + 950 Val)", flush=True)

    completed_tasks: List[Dict[str, Any]] = []
    ckpt_files: List[Path] = []
    pre_map = {"falcon3": pre_falcon, "llama32": pre_llama, "gemma2": _find_precomputed_ckpt("gemma2")}
    for fam_key in run_order:
        spec = MODEL_SPECS[fam_key]
        fam_tasks = [t for t in all_tasks if t["llm_key"] == fam_key]
        if not fam_tasks:
            continue
        ckpt_path = OUTPUT_DIR / f"ckpt_aug_vi_{fam_key}.csv"
        ckpt_files.append(ckpt_path)

        pre_csv = pre_map.get(fam_key)
        if pre_csv is not None and Path(pre_csv).exists():
            pre_df = pd.read_csv(pre_csv)
            if len(pre_df) == len(fam_tasks) and "generated_text" in pre_df.columns and "gen_ok" in pre_df.columns:
                reused_recs = pre_df.to_dict("records")
                for rec in reused_recs:
                    rec["gen_ok"] = str(rec.get("gen_ok", "")).strip().lower() in ("true", "1")
                    rec["orig_row_idx"] = int(rec["orig_row_idx"])
                    rec["style_idx"] = int(rec["style_idx"])
                    rec["generated_text"] = "" if pd.isna(rec.get("generated_text")) else str(rec.get("generated_text"))
                ok_reused = sum(1 for r in reused_recs if r["gen_ok"])
                print(f"[v] Tái sử dụng 100% checkpoint [{fam_key}] từ {pre_csv}: {ok_reused}/{len(reused_recs)} mẫu hợp lệ!", flush=True)
                completed_tasks.extend(reused_recs)
                continue

        model = None
        tok = None
        if fam_key == "falcon3" and falcon_model is not None and falcon_tok is not None:
            model, tok = falcon_model, falcon_tok
            falcon_model = None
            falcon_tok = None
        else:
            model, tok = load_hf_causal_lm(spec, device, dtype)

        try:
            completed_tasks.extend(run_tasks_with_loaded_model(spec, model, tok, fam_tasks, device, ckpt_path))
        finally:
            model = None
            tok = None
            falcon_model = None
            falcon_tok = None
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.ipc_collect()
                print(
                    f"[v] Đã giải phóng SẠCH GPU VRAM sau [{fam_key}] "
                    f"(allocated={torch.cuda.memory_allocated(0) / (1024**2):.1f} MB)",
                    flush=True,
                )

    # 3. Tổng hợp dữ liệu mới, loại bỏ lỗi hoặc trùng SHA-256 với Test/nội bộ
    successful_paired_train_indices: Set[int] = set()
    train_seen_hashes: Set[str] = {sha256_norm(t) for t in train_df["text"]}
    val_seen_hashes: Set[str] = {sha256_norm(t) for t in val_df["text"]}
    leaked_filtered = 0

    aug_train_rows: List[Dict[str, Any]] = []
    aug_val_rows: List[Dict[str, Any]] = []

    for task in completed_tasks:
        if not task.get("gen_ok"):
            continue
        gen_text = str(task["generated_text"]).strip()
        h = sha256_norm(gen_text)
        if h in test_hashes:
            leaked_filtered += 1
            continue
        style_name = REWRITE_STYLES_VI[task["style_idx"] % len(REWRITE_STYLES_VI)][0] if task["aug_type"] == "paired_human_rewrite" else "paraphrase"
        src_str = f"cf_{task['llm_key']}_{style_name}|{task['orig_source']}"
        row_obj = {
            "text": gen_text,
            "label": 1,
            "genre": task["genre"],
            "source": src_str,
            "word_count": len(gen_text.split()),
            "sample_weight": 1.15 if task["aug_type"] == "paired_human_rewrite" else 0.90,
            "aug_type": task["aug_type"],
        }
        if task["split"] == "train":
            if h in train_seen_hashes:
                continue
            train_seen_hashes.add(h)
            aug_train_rows.append(row_obj)
            if task["aug_type"] == "paired_human_rewrite":
                successful_paired_train_indices.add(int(task["orig_row_idx"]))
        else:
            if h in val_seen_hashes or h in train_seen_hashes:
                continue
            val_seen_hashes.add(h)
            row_obj["sample_weight"] = 1.0
            aug_val_rows.append(row_obj)

    # 4. Gán sample_weight cho Train gốc và chuẩn hóa chính xác 50/50 Human vs AI
    orig_train_rows: List[Dict[str, Any]] = []
    for idx, row in train_df.iterrows():
        lbl = int(row["label"])
        if lbl == 0:
            is_paired = int(idx) in successful_paired_train_indices
            w = 1.60 if is_paired else 1.00
            a_type = "original_paired_human" if is_paired else "original"
        else:
            w = 0.60
            a_type = "original"
        orig_train_rows.append({
            "text": str(row["text"]),
            "label": lbl,
            "genre": str(row["genre"]),
            "source": str(row["source"]),
            "word_count": int(row["word_count"]) if pd.notna(row.get("word_count")) else len(str(row["text"]).split()),
            "sample_weight": w,
            "aug_type": a_type,
        })

    train_v4_df = pd.DataFrame(orig_train_rows + aug_train_rows)
    sum_w_human = float(train_v4_df.loc[train_v4_df["label"] == 0, "sample_weight"].sum())
    sum_w_ai_raw = float(train_v4_df.loc[train_v4_df["label"] == 1, "sample_weight"].sum())
    ai_scale = sum_w_human / sum_w_ai_raw
    train_v4_df.loc[train_v4_df["label"] == 1, "sample_weight"] = (
        train_v4_df.loc[train_v4_df["label"] == 1, "sample_weight"] * ai_scale
    )

    sum_w_ai_norm = float(train_v4_df.loc[train_v4_df["label"] == 1, "sample_weight"].sum())
    assert abs(sum_w_human - sum_w_ai_norm) < 1e-4, f"Mất cân bằng trọng số: H={sum_w_human} vs AI={sum_w_ai_norm}"

    # 5. Chuẩn bị Val mở rộng (2.250 Val gốc + 800 Counterfactual Val)
    orig_val_rows: List[Dict[str, Any]] = []
    for _, row in val_df.iterrows():
        orig_val_rows.append({
            "text": str(row["text"]),
            "label": int(row["label"]),
            "genre": str(row["genre"]),
            "source": str(row["source"]),
            "word_count": int(row["word_count"]) if pd.notna(row.get("word_count")) else len(str(row["text"]).split()),
            "sample_weight": 1.0,
            "aug_type": "original",
        })
    val_v4_df = pd.DataFrame(orig_val_rows + aug_val_rows)

    # 6. Kiểm tra Leakage SHA-256 tuyệt đối lần cuối trước khi xuất file
    cols = ["text", "label", "genre", "source", "word_count", "sample_weight", "aug_type"]
    train_v4_df = train_v4_df[cols].sample(frac=1.0, random_state=SEED).reset_index(drop=True)
    val_v4_df = val_v4_df[cols].reset_index(drop=True)

    train_hashes_final = {sha256_norm(t) for t in train_v4_df["text"]}
    val_hashes_final = {sha256_norm(t) for t in val_v4_df["text"]}
    assert len(train_hashes_final & test_hashes) == 0, "PHÁT HIỆN LEAKAGE TRAIN ∩ TEST!"
    assert len(val_hashes_final & test_hashes) == 0, "PHÁT HIỆN LEAKAGE VAL ∩ TEST!"

    train_out_path = OUTPUT_DIR / "vietnamese_v4_train.csv"
    val_out_path = OUTPUT_DIR / "vietnamese_v4_val_ext.csv"
    train_v4_df.to_csv(train_out_path, index=False, encoding="utf-8-sig")
    val_v4_df.to_csv(val_out_path, index=False, encoding="utf-8-sig")

    for ckpt in ckpt_files:
        if ckpt.exists():
            ckpt.unlink()

    elapsed_sec = round(time.time() - t0, 1)
    by_family_stats = {}
    for k, s in MODEL_SPECS.items():
        sub_t = [t for t in completed_tasks if t["llm_key"] == k]
        by_family_stats[k] = {
            "model_name": s["model_name"],
            "assigned": len(sub_t),
            "gen_ok": sum(1 for t in sub_t if t.get("gen_ok")),
        }

    summary = {
        "elapsed_sec": elapsed_sec,
        "falcon3_probe": probe_info,
        "allocation": allocation_desc,
        "leaked_filtered": leaked_filtered,
        "sha256_overlap_train_test": 0,
        "sha256_overlap_val_test": 0,
        "train_v4": {
            "total_rows": int(len(train_v4_df)),
            "human_rows": int((train_v4_df["label"] == 0).sum()),
            "ai_rows": int((train_v4_df["label"] == 1).sum()),
            "paired_target": len(paired_train_human_indices),
            "paired_gen_ok": len(successful_paired_train_indices),
            "aug_paraphrase_ok": int((train_v4_df["aug_type"] == "paraphrase_ai").sum()),
            "sum_weight_human": round(sum_w_human, 4),
            "sum_weight_ai": round(sum_w_ai_norm, 4),
            "ai_weight_scale": round(ai_scale, 6),
        },
        "val_v4_ext": {
            "total_rows": int(len(val_v4_df)),
            "original_rows": len(orig_val_rows),
            "counterfactual_rows": len(aug_val_rows),
        },
        "by_llm_family": by_family_stats,
    }
    (OUTPUT_DIR / "aug_vi_v4_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n" + "=" * 76, flush=True)
    print(f"[v] HOÀN TẤT SINH DỮ LIỆU VI v4 TRONG {elapsed_sec}s!", flush=True)
    print(f"    vietnamese_v4_train.csv  : {len(train_v4_df)} dòng | sum_w H={sum_w_human:.2f} == AI={sum_w_ai_norm:.2f}", flush=True)
    print(f"    vietnamese_v4_val_ext.csv: {len(val_v4_df)} dòng", flush=True)
    print("    SHA-256 overlap Test     : 0 (Sạch 100%)", flush=True)
    print("=" * 76, flush=True)


if __name__ == "__main__":
    main()
