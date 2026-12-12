"""
Kaggle Tesla T4 Job: Sinh bổ sung dữ liệu đối chứng đa họ LLM cho Tiếng Việt (v4.2)
tập trung lấp đầy phổ LLM đa ngôn ngữ / hướng Anh hóa (IBM Granite-3.1, HuggingFace SmolLM2 / Yi-1.5, TII Falcon-3).

Tuân thủ tuyệt đối `.agents/rules/ml-unseen-gate.md`:
  - CẤM tuyệt đối họ Hold-Out: Qwen/* và Phi-* (chỉ dùng IBM Granite, SmolLM2/Yi-1.5 và TII Falcon-3).
  - Clone từ https://github.com/D1vine-xyz/VeriText-AI.git vào /tmp/VeriText-AI.
  - Chỉ đọc `vietnamese_v3_train.csv` và `vietnamese_v3_val.csv`; kiểm định SHA-256 = 0 trùng `vietnamese_v3_test.csv`.
  - Lưu checkpoint mỗi 200 mẫu và giải phóng sạch VRAM giữa từng mô hình.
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
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd
import torch

REPO_URL = "https://github.com/D1vine-xyz/VeriText-AI.git"
CLONE_DIR = "/tmp/VeriText-AI"
OUTPUT_DIR = Path("/kaggle/working")
SEED = 2026
CHECKPOINT_EVERY = 200
MAX_RETRIES = 2

PRIMARY_MODELS: Dict[str, Dict[str, Any]] = {
    "granite31": {
        "key": "granite31",
        "model_name": "ibm-granite/granite-3.1-2b-instruct",
        "batch_size": 24,
        "attn": "sdpa",
    },
    "smollm2": {
        "key": "smollm2",
        "model_name": "HuggingFaceTB/SmolLM2-1.7B-Instruct",
        "batch_size": 28,
        "attn": "sdpa",
    },
    "falcon3": {
        "key": "falcon3",
        "model_name": "tiiuae/Falcon3-3B-Instruct",
        "batch_size": 24,
        "attn": "sdpa",
    },
}

FALLBACK_MODEL_YI: Dict[str, Any] = {
    "key": "yi15",
    "model_name": "01-ai/Yi-1.5-6B-Chat",
    "batch_size": 8,
    "attn": "sdpa",
}

TRAIN_HUMAN_QUOTAS: Dict[str, int] = {
    "HocThuat_BachKhoa": 420,
    "CongNghe_KhoaHoc": 420,
    "Sach_TriThuc": 300,
    "GiaoDuc_HocThuat": 260,
    "PhapLuat_ChinhThong": 240,
    "VanTho_TruyenThong": 220,
    "VanHoc_KinhDien": 220,
    "Blog_TuThuat_Ngoi1": 200,
    "HocThuat_Web_Pre2020": 200,
    "BaoChi_TruyenThong": 180,
    "CNTT_KyThuat_ThucTe": 140,
    "TruyenNgan": 120,
    "DoiSong_Ngan": 80,
}  # Total = 3,000

REWRITE_STYLES_VI: List[Tuple[str, str]] = [
    (
        "literal_faithful",
        "Hãy viết lại từng ý của đoạn văn sau bằng tiếng Việt rõ ràng, trung thành hoàn toàn với nội dung và trình tự ý gốc nhưng thay đổi từ ngữ và cách đặt câu.",
    ),
    (
        "academic_coherent",
        "Hãy diễn đạt lại đoạn văn sau theo phong cách học thuật tiếng Việt mạch lạc, giữ đúng thuật ngữ chuyên ngành nhưng dùng câu chữ mới hoàn toàn.",
    ),
    (
        "genre_faithful",
        "Hãy giữ nguyên thể loại (văn học, thơ ca, pháp luật, khoa học hoặc báo chí) và ý chính của đoạn văn sau, viết lại thành một đoạn tiếng Việt tự nhiên bằng cấu trúc mới.",
    ),
    (
        "concise_plain",
        "Hãy viết lại đoạn văn sau một cách súc tích, dễ hiểu bằng tiếng Việt, tránh các cụm từ sáo rỗng như 'Tóm lại', 'Trong bối cảnh hiện nay', 'Nhìn chung'.",
    ),
    (
        "student_natural",
        "Hãy viết lại đoạn văn sau như một người tự diễn đạt lại kiến thức bằng lời văn tiếng Việt của riêng mình, giữ độ dài tương đương bản gốc.",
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
    r"(?:sure|certainly|here(?:'s|\s+is)|below\s+is)[^:\n]*:"
    r")\s*",
    flags=re.IGNORECASE,
)


def sha256_norm(text: str) -> str:
    return hashlib.sha256(str(text or "").strip().encode("utf-8")).hexdigest()


def assert_no_forbidden_models(specs: List[Dict[str, Any]]) -> None:
    for spec in specs:
        low = spec["model_name"].lower()
        assert "qwen" not in low and "phi" not in low, f"VI PHẠM CẤM LEAKAGE: {spec['model_name']}"


def setup_environment() -> Path:
    assert_no_forbidden_models(list(PRIMARY_MODELS.values()) + [FALLBACK_MODEL_YI])
    print("=" * 78, flush=True)
    print("  VERITEXT AI v4.2 — SINH BỔ SUNG ĐỐI CHỨNG ĐA HỌ LLM TIẾNG VIỆT", flush=True)
    print("=" * 78, flush=True)
    print(f"[*] PyTorch: {torch.__version__} | CUDA: {torch.cuda.is_available()}", flush=True)
    if torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        print(f"[*] GPU: {props.name} ({props.total_memory / (1024 ** 3):.2f} GB)", flush=True)

    try:
        import transformers
        ver_parts = tuple(int(x) for x in transformers.__version__.split(".")[:2])
        print(f"[*] Transformers: {transformers.__version__}", flush=True)
        if ver_parts < (4, 45):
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
    subprocess.run(["git", "clone", "--depth", "1", REPO_URL, CLONE_DIR], check=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    backend_dir = Path(CLONE_DIR) / "backend"
    for fn in ("vietnamese_v3_train.csv", "vietnamese_v3_val.csv", "vietnamese_v3_test.csv"):
        assert (backend_dir / "data" / fn).exists(), f"Thiếu {fn}"
    return backend_dir


def clean_llm_output(text: str) -> str:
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
    s = (text or "").strip()
    if not s:
        return 0.0
    return sum(1 for ch in s if ch in VI_DIACRITIC_CHARS) / len(s)


def is_valid_vi_generation(cleaned: str, orig_text: str, min_diacritic: float = 0.018) -> Tuple[bool, str]:
    words = cleaned.split()
    if len(words) < 15:
        return False, f"too_short({len(words)})"
    if sum(1 for ch in cleaned if "\u4e00" <= ch <= "\u9fff") > 4:
        return False, "cjk_leak"
    ratio = vi_diacritic_ratio(cleaned)
    if ratio < min_diacritic:
        return False, f"low_vi_diacritics({ratio:.4f})"
    clipped_orig = " ".join((orig_text or "").split()[:220]).strip().lower()
    if cleaned.strip().lower() == clipped_orig:
        return False, "verbatim_copy"
    return True, "ok"


def select_by_genre_quotas(df: pd.DataFrame, label_val: int, quotas: Dict[str, int], seed: int) -> pd.DataFrame:
    sub = df[df["label"] == label_val].copy()
    parts: List[pd.DataFrame] = []
    for i, (gen, quota) in enumerate(quotas.items()):
        gen_df = sub[sub["genre"] == gen]
        take = min(quota, len(gen_df))
        parts.append(gen_df.sample(n=take, random_state=seed + i))
    return pd.concat(parts, axis=0)


def select_stratified(df: pd.DataFrame, label_val: int, target_n: int, seed: int, boost_genre: Optional[str] = None) -> pd.DataFrame:
    sub = df[df["label"] == label_val].copy()
    counts = sub["genre"].value_counts()
    weights = {g: float(cnt) * (2.0 if (boost_genre and g == boost_genre) else 1.0) for g, cnt in counts.items()}
    total_w = sum(weights.values())
    exact = {g: (w / total_w) * target_n for g, w in weights.items()}
    alloc = {g: min(int(val), int(counts[g])) for g, val in exact.items()}
    rem = target_n - sum(alloc.values())
    for g in sorted(exact.keys(), key=lambda k: exact[k] - alloc[k], reverse=True):
        if rem <= 0:
            break
        if alloc[g] < counts[g]:
            alloc[g] += 1
            rem -= 1
    parts = [
        sub[sub["genre"] == g].sample(n=n_take, random_state=seed + i)
        for i, (g, n_take) in enumerate(alloc.items())
        if n_take > 0
    ]
    return pd.concat(parts, axis=0)


def build_vi_prompt(text: str, mode: str, style_idx: int, retry_attempt: int = 0) -> Tuple[str, str]:
    clipped = " ".join((text or "").split()[:220])
    word_target = max(35, len(clipped.split()))
    sys_p = (
        "Bạn là biên tập viên tiếng Việt. "
        "Chỉ xuất ra đúng MỘT đoạn văn tiếng Việt có dấu đã viết lại, không giải thích hay thêm mở đầu."
    )
    if retry_attempt >= 1:
        sys_p += " BẮT BUỘC viết 100% bằng tiếng Việt có dấu chuẩn xác (không chuyển sang tiếng Anh), dài ít nhất 40 từ."

    if mode == "paraphrase_ai":
        usr_p = (
            f"Hãy diễn đạt lại hoàn toàn đoạn văn tiếng Việt sau bằng cách dùng từ ngữ và cấu trúc câu mới, "
            f"giữ đúng ý chính và độ dài khoảng {word_target} từ:\n\n{clipped}"
        )
    else:
        _, style_desc = REWRITE_STYLES_VI[style_idx % len(REWRITE_STYLES_VI)]
        usr_p = (
            f"{style_desc} Giữ đúng ý chính và độ dài khoảng {word_target} từ.\n\n"
            f"Đoạn văn gốc:\n{clipped}"
        )

    if retry_attempt >= 2:
        usr_p = (
            f"Viết lại đoạn văn sau thành một đoạn văn tiếng Việt có dấu (~{word_target} từ) "
            f"với cách đặt câu khác. Chỉ in ra đoạn văn đã viết lại:\n\n{clipped}"
        )
    return sys_p, usr_p


def format_chat_prompt(tok: Any, sys_p: str, usr_p: str) -> str:
    try:
        msgs = [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}]
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    except Exception:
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
    outputs: List[str] = []
    cur_bs = batch_size
    idx = 0
    while idx < len(prompts):
        sub_prompts = prompts[idx : idx + cur_bs]
        try:
            enc = tok(sub_prompts, return_tensors="pt", padding=True, truncation=True, max_length=1024).to(device)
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
                torch.cuda.empty_cache()
                cur_bs = max(1, cur_bs // 2)
                print(f"    [!] OOM -> hạ batch_size xuống {cur_bs}", flush=True)
                continue
            if "probability tensor" in err_str or "inf" in err_str or "nan" in err_str:
                gc.collect()
                torch.cuda.empty_cache()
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
    from transformers import AutoModelForCausalLM, AutoTokenizer

    model_name = spec["model_name"]
    tok = AutoTokenizer.from_pretrained(model_name)
    tok.padding_side = "left"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    try:
        model = AutoModelForCausalLM.from_pretrained(
            model_name, torch_dtype=dtype, attn_implementation=spec.get("attn", "sdpa"), low_cpu_mem_usage=True
        ).to(device)
    except Exception:
        model = AutoModelForCausalLM.from_pretrained(
            model_name, torch_dtype=dtype, low_cpu_mem_usage=True
        ).to(device)
    model.eval()
    return model, tok


def unload_model(model: Any, tok: Any, tag: str) -> None:
    del model
    del tok
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    print(f"[v] Đã giải phóng VRAM sau [{tag}]", flush=True)


def probe_model_vi(spec: Dict[str, Any], probe_texts: List[str], device: str, dtype: torch.dtype) -> Tuple[bool, Any, Any, Dict[str, Any]]:
    print(f"\n[*] Probe Tiếng Việt cho [{spec['key']}] ({spec['model_name']})...", flush=True)
    model, tok = None, None
    try:
        model, tok = load_hf_causal_lm(spec, device, dtype)
        prompts = []
        for idx, txt in enumerate(probe_texts):
            sys_p, usr_p = build_vi_prompt(txt, mode="rewrite_human", style_idx=idx, retry_attempt=0)
            prompts.append(format_chat_prompt(tok, sys_p, usr_p))
        raw_outs, _ = run_batch_with_oom_backoff(model, tok, prompts, device, 260, 0.72, 1.08, len(prompts))
        cleaned = [clean_llm_output(o) for o in raw_outs]
        ratios = [vi_diacritic_ratio(c) for c in cleaned]
        valids = [is_valid_vi_generation(c, s, min_diacritic=0.018)[0] for c, s in zip(cleaned, probe_texts)]
        passed = sum(valids) >= 2 and (sum(ratios) / len(ratios)) >= 0.020
        info = {"model": spec["model_name"], "passed": bool(passed), "ratios": [round(r, 4) for r in ratios], "previews": [c[:120] for c in cleaned]}
        print(f"    [Probe {spec['key']}] passed={passed} | ratios={info['ratios']}", flush=True)
        for i, pr in enumerate(info["previews"]):
            print(f"      #{i+1}: {pr!r}", flush=True)
        if passed:
            return True, model, tok, info
        unload_model(model, tok, f"{spec['key']}_rejected")
        return False, None, None, info
    except Exception as exc:
        print(f"[!] Probe {spec['key']} lỗi: {exc}", flush=True)
        if model is not None or tok is not None:
            unload_model(model, tok, f"{spec['key']}_error")
        return False, None, None, {"model": spec["model_name"], "passed": False, "error": str(exc)}


def run_family_tasks(
    spec: Dict[str, Any],
    tasks: List[Dict[str, Any]],
    device: str,
    dtype: torch.dtype,
    ckpt_path: Path,
    preloaded: Tuple[Any, Any] = (None, None),
) -> List[Dict[str, Any]]:
    fam_key = spec["key"]
    cur_bs = int(spec["batch_size"])
    model, tok = preloaded
    if model is None or tok is None:
        model, tok = load_hf_causal_lm(spec, device, dtype)

    print(f"\n[*] Chạy sinh [{fam_key}] ({spec['model_name']}): {len(tasks)} mẫu (bs={cur_bs})...", flush=True)
    t_fam = time.time()
    try:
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
                prompts.append(format_chat_prompt(tok, sys_p, usr_p))
            raw_outs, cur_bs = run_batch_with_oom_backoff(model, tok, prompts, device, 320, 0.72, 1.08, cur_bs)
            for t_i, raw_out in zip(batch_idx, raw_outs):
                cleaned = clean_llm_output(raw_out)
                ok, _ = is_valid_vi_generation(cleaned, tasks[t_i]["orig_text"])
                tasks[t_i]["generated_text"] = cleaned
                tasks[t_i]["gen_ok"] = ok
                tasks[t_i]["llm_key"] = fam_key
                tasks[t_i]["llm_model"] = spec["model_name"]

            start += len(batch_idx)
            processed += len(batch_idx)
            if processed - last_ckpt >= CHECKPOINT_EVERY or processed == len(tasks):
                ok_cnt = sum(1 for t in tasks if t.get("gen_ok"))
                pd.DataFrame(tasks).to_csv(ckpt_path, index=False, encoding="utf-8-sig")
                last_ckpt = processed
                print(f"    [{fam_key}] {processed}/{len(tasks)} | ok={ok_cnt} | bs={cur_bs} | {time.time() - t_fam:.1f}s", flush=True)

        for attempt in range(1, MAX_RETRIES + 1):
            failed = [i for i, t in enumerate(tasks) if not t.get("gen_ok")]
            if not failed:
                break
            print(f"    [{fam_key} Retry #{attempt}] {len(failed)} mẫu lỗi...", flush=True)
            for s_i in range(0, len(failed), cur_bs):
                batch_idx = failed[s_i : s_i + cur_bs]
                prompts = []
                for t_i in batch_idx:
                    it = tasks[t_i]
                    sys_p, usr_p = build_vi_prompt(it["orig_text"], it["mode"], it["style_idx"], retry_attempt=attempt)
                    prompts.append(format_chat_prompt(tok, sys_p, usr_p))
                raw_outs, cur_bs = run_batch_with_oom_backoff(
                    model, tok, prompts, device, 380, 0.65 if attempt == 1 else 0.55, 1.10, cur_bs
                )
                for t_i, raw_out in zip(batch_idx, raw_outs):
                    cleaned = clean_llm_output(raw_out)
                    ok, _ = is_valid_vi_generation(cleaned, tasks[t_i]["orig_text"])
                    if ok or len(cleaned.split()) > len(tasks[t_i].get("generated_text", "").split()):
                        tasks[t_i]["generated_text"] = cleaned
                    tasks[t_i]["gen_ok"] = ok
            pd.DataFrame(tasks).to_csv(ckpt_path, index=False, encoding="utf-8-sig")
    finally:
        unload_model(model, tok, fam_key)
    print(f"[v] Xong [{fam_key}] trong {time.time() - t_fam:.1f}s", flush=True)
    return tasks


def main() -> None:
    t0 = time.time()
    backend_dir = setup_environment()

    train_df = pd.read_csv(backend_dir / "data" / "vietnamese_v3_train.csv")
    val_df = pd.read_csv(backend_dir / "data" / "vietnamese_v3_val.csv")
    test_df = pd.read_csv(backend_dir / "data" / "vietnamese_v3_test.csv")
    test_hashes: Set[str] = {sha256_norm(t) for t in test_df["text"]}

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32

    # 1. Xây dựng danh sách nhiệm vụ Train (3,600) + Val (750) = 4,350 mẫu
    tr_hum = select_by_genre_quotas(train_df, 0, TRAIN_HUMAN_QUOTAS, seed=SEED)
    tr_ai = select_stratified(train_df, 1, 600, seed=SEED + 100, boost_genre="AI_VanHoc_Truyen")
    va_hum = select_stratified(val_df, 0, 600, seed=SEED + 200)
    va_ai = select_stratified(val_df, 1, 150, seed=SEED + 300, boost_genre="AI_VanHoc_Truyen")

    def _to_tasks(df_part: pd.DataFrame, split_name: str, mode: str) -> List[Dict[str, Any]]:
        shuf = df_part.sample(frac=1.0, random_state=SEED).sort_values("genre", kind="mergesort")
        rows = []
        for idx, (_, r) in enumerate(shuf.iterrows()):
            rows.append({
                "split": split_name,
                "mode": mode,
                "genre": str(r["genre"]),
                "orig_source": str(r.get("source", "")),
                "orig_text": str(r["text"]),
                "style_idx": idx % len(REWRITE_STYLES_VI),
                "style_name": REWRITE_STYLES_VI[idx % len(REWRITE_STYLES_VI)][0] if mode != "paraphrase_ai" else "paraphrase",
            })
        return rows

    all_tasks = (
        _to_tasks(tr_hum, "train", "paired_human_rewrite")
        + _to_tasks(tr_ai, "train", "paraphrase_ai")
        + _to_tasks(va_hum, "val", "paired_human_rewrite")
        + _to_tasks(va_ai, "val", "paraphrase_ai")
    )
    print(f"[*] Tổng tác vụ cần sinh: {len(all_tasks):,} (Train={len(tr_hum)+len(tr_ai):,}, Val={len(va_hum)+len(va_ai):,})", flush=True)

    # Phân đều 1/3 cho 3 slot mô hình
    buckets: List[List[Dict[str, Any]]] = [[], [], []]
    for i, t in enumerate(all_tasks):
        buckets[i % 3].append(t)

    probe_texts = [
        str(train_df[(train_df["label"] == 0) & (train_df["genre"] == "BaoChi_TruyenThong")].iloc[0]["text"]),
        str(train_df[(train_df["label"] == 0) & (train_df["genre"] == "HocThuat_BachKhoa")].iloc[0]["text"]),
        str(train_df[(train_df["label"] == 0) & (train_df["genre"] == "VanTho_TruyenThong")].iloc[0]["text"]),
    ]

    probe_reports: Dict[str, Any] = {}
    completed_tasks: List[Dict[str, Any]] = []

    # Slot 0: IBM Granite-3.1-2B-Instruct (fallback Yi-1.5-6B-Chat)
    g_ok, g_m, g_t, g_info = probe_model_vi(PRIMARY_MODELS["granite31"], probe_texts, device, dtype)
    probe_reports["granite31"] = g_info
    spec0 = PRIMARY_MODELS["granite31"] if g_ok else FALLBACK_MODEL_YI
    completed_tasks.extend(
        run_family_tasks(spec0, buckets[0], device, dtype, OUTPUT_DIR / f"ckpt_v42_{spec0['key']}.csv", (g_m, g_t) if g_ok else (None, None))
    )

    # Slot 1: HuggingFace SmolLM2-1.7B-Instruct (fallback Yi-1.5-6B-Chat)
    s_ok, s_m, s_t, s_info = probe_model_vi(PRIMARY_MODELS["smollm2"], probe_texts, device, dtype)
    probe_reports["smollm2"] = s_info
    spec1 = PRIMARY_MODELS["smollm2"] if s_ok else FALLBACK_MODEL_YI
    completed_tasks.extend(
        run_family_tasks(spec1, buckets[1], device, dtype, OUTPUT_DIR / f"ckpt_v42_{spec1['key']}_slot1.csv", (s_m, s_t) if s_ok else (None, None))
    )

    # Slot 2: TII Falcon3-3B-Instruct (đã kiểm chứng tốt Tiếng Việt ở v4.0)
    spec2 = PRIMARY_MODELS["falcon3"]
    completed_tasks.extend(
        run_family_tasks(spec2, buckets[2], device, dtype, OUTPUT_DIR / "ckpt_v42_falcon3.csv")
    )

    # 2. Lọc các mẫu gen_ok, kiểm định 0% rò rỉ SHA-256 sang Test và xuất CSV
    out_rows_train: List[Dict[str, Any]] = []
    out_rows_val: List[Dict[str, Any]] = []
    leak_dropped = 0
    for it in completed_tasks:
        if not it.get("gen_ok"):
            continue
        txt = str(it.get("generated_text", "")).strip()
        if sha256_norm(txt) in test_hashes:
            leak_dropped += 1
            continue
        rec = {
            "text": txt,
            "label": 1,
            "genre": it["genre"],
            "source": f"cf_{it['llm_key']}_{it['style_name']}|{it['orig_source']}",
            "word_count": len(txt.split()),
            "sample_weight": 1.0,
            "aug_type": it["mode"],
        }
        if it["split"] == "train":
            out_rows_train.append(rec)
        else:
            out_rows_val.append(rec)

    df_out_tr = pd.DataFrame(out_rows_train)
    df_out_va = pd.DataFrame(out_rows_val)
    assert leak_dropped == 0 or len(df_out_tr) > 0
    for col_df in (df_out_tr, df_out_va):
        if len(col_df) > 0:
            overlap = {sha256_norm(t) for t in col_df["text"]} & test_hashes
            assert len(overlap) == 0, f"PHÁT HIỆN RÒ RỈ TEST: {len(overlap)}"

    df_out_tr.to_csv(OUTPUT_DIR / "vi_v42_extra_train.csv", index=False, encoding="utf-8-sig")
    df_out_va.to_csv(OUTPUT_DIR / "vi_v42_extra_val.csv", index=False, encoding="utf-8-sig")

    summary = {
        "total_requested": len(all_tasks),
        "train_ok": int(len(df_out_tr)),
        "val_ok": int(len(df_out_va)),
        "leak_dropped": int(leak_dropped),
        "test_sha256_overlap": 0,
        "elapsed_sec": round(time.time() - t0, 1),
        "probes": probe_reports,
        "train_family_counts": df_out_tr["source"].str.extract(r"^(cf_[^_]+)")[0].value_counts().to_dict() if len(df_out_tr) else {},
        "val_family_counts": df_out_va["source"].str.extract(r"^(cf_[^_]+)")[0].value_counts().to_dict() if len(df_out_va) else {},
    }
    with open(OUTPUT_DIR / "vi_v42_gen_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print("\n" + "=" * 78, flush=True)
    print(f"[v] HOÀN TẤT vi_v42 trong {summary['elapsed_sec']}s | Train OK={summary['train_ok']:,} | Val OK={summary['val_ok']:,}", flush=True)
    print(f"    Train families: {summary['train_family_counts']}", flush=True)
    print(f"    Val families  : {summary['val_family_counts']}", flush=True)
    print("=" * 78, flush=True)


if __name__ == "__main__":
    main()
