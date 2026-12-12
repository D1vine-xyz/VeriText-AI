"""
Kaggle Tesla T4 Job: Sinh dữ liệu đối chứng Paired Counterfactual đa họ LLM cho Tiếng Anh (v3)
trên english_v2_train.csv (9.600) và english_v2_val.csv (1.200).

Tuân thủ tuyệt đối ml-unseen-gate.md:
  - Clone từ https://github.com/D1vine-xyz/VeriText-AI.git vào /tmp/VeriText-AI
  - CẤM tuyệt đối Data Leakage: dùng SHA-256 của english_v2_test.csv kiểm tra assert 0 trùng lặp
  - CẤM tuyệt đối Qwen/* hoặc Phi-* (chỉ dùng Google Gemma-2, Meta Llama-3.2, TII Falcon-3)
  - Cân bằng chính xác 50/50 tổng trọng số sample_weight giữa Human (label=0) và AI (label=1)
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

import numpy as np
import pandas as pd
import torch


REPO_URL = "https://github.com/D1vine-xyz/VeriText-AI.git"
CLONE_DIR = "/tmp/VeriText-AI"
OUTPUT_DIR = Path("/kaggle/working")
SEED = 42
CHECKPOINT_EVERY = 200
MAX_RETRIES = 2

LLM_FAMILIES: List[Dict[str, Any]] = [
    {"key": "gemma2", "model_name": "unsloth/gemma-2-2b-it", "batch_size": 24, "attn": "eager"},
    {"key": "llama32", "model_name": "unsloth/Llama-3.2-3B-Instruct", "batch_size": 24, "attn": "sdpa"},
    {"key": "falcon3", "model_name": "tiiuae/Falcon3-3B-Instruct", "batch_size": 24, "attn": "sdpa"},
]

TRAIN_HUMAN_QUOTAS: Dict[str, int] = {
    "Academic_WikiCSAI": 360,
    "Academic_OpenQA": 280,
    "Pro_Medicine": 200,
    "Pro_Finance": 200,
    "Casual_ELI5": 400,
    "Student_Essay": 500,
    "News_gossipcop": 460,
}

VAL_HUMAN_QUOTAS: Dict[str, int] = {
    "Academic_WikiCSAI": 45,
    "Academic_OpenQA": 35,
    "Pro_Medicine": 25,
    "Pro_Finance": 25,
    "Casual_ELI5": 50,
    "Student_Essay": 140,
    "News_gossipcop": 130,
}

REWRITE_STYLES: List[Tuple[str, str]] = [
    (
        "neutral_rewrite",
        "Write a neutral, clear rewrite in the same domain register, keeping all facts and technical meaning accurate while completely changing sentence structures.",
    ),
    (
        "natural_human_edit",
        "Edit and rewrite this passage in a natural, authentic human-style flow with smooth transitions and conversational clarity, avoiding robotic phrasing.",
    ),
    (
        "domain_faithful_concise",
        "Produce a domain-faithful, concise rewrite that preserves specialized terminology and core arguments while rebuilding every sentence from scratch.",
    ),
    (
        "varied_rhythm_anti_cliche",
        "Rewrite with varied sentence rhythm (mixing concise and complex sentences) and strictly avoid generic AI clichés such as 'Furthermore', 'In conclusion', 'It is worth noting', or 'delve into'.",
    ),
]

_PREAMBLE_RE = re.compile(
    r"^(?:"
    r"(?:sure|certainly|of\s+course)[!,.\s]+|"
    r"(?:here\s+is|below\s+is)\s+(?:the\s+|a\s+)?(?:rewritten|paraphrased|edited)\s+(?:text|version|passage)[^:\n]*:|"
    r"rewritten\s+(?:text|version|passage)[^:\n]*:|"
    r"paraphrased\s+(?:text|version|passage)[^:\n]*:"
    r")\s*",
    flags=re.IGNORECASE,
)


def sha256_norm(text: str) -> str:
    """Chuẩn hóa khoảng trắng đầu/cuối và băm SHA-256 để kiểm tra chống rò rỉ Test."""
    return hashlib.sha256(str(text or "").strip().encode("utf-8")).hexdigest()


def assert_no_forbidden_models() -> None:
    """Bảo vệ quy tắc Leave-One-LLM-Family-Out: cấm tuyệt đối Qwen hoặc Phi."""
    for spec in LLM_FAMILIES:
        low = spec["model_name"].lower()
        assert "qwen" not in low and "phi" not in low, f"VI PHẠM CẤM LEAKAGE: {spec['model_name']}"


def setup_environment() -> Path:
    """Kiểm tra quy tắc chống leakage, GPU, phiên bản transformers và clone VeriText-AI."""
    assert_no_forbidden_models()
    print("=" * 76, flush=True)
    print("  VERITEXT AI v4 — SINH DỮ LIỆU ĐỐI CHỨNG TIẾNG ANH (english_v3)", flush=True)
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
    for fn in ("english_v2_train.csv", "english_v2_val.csv", "english_v2_test.csv"):
        assert (backend_dir / "data" / fn).exists(), f"Thiếu dữ liệu {fn}"
    return backend_dir


def clean_llm_output(text: str) -> str:
    """Loại bỏ markdown code fence, preamble và dấu ngoặc kép bao ngoài."""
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


def is_valid_en_generation(cleaned: str, orig_text: str) -> Tuple[bool, str]:
    """Kiểm tra văn bản EN sinh ra (>= 15 từ, không rò CJK, không copy nguyên văn)."""
    words = cleaned.split()
    if len(words) < 15:
        return False, f"too_short({len(words)})"
    if sum(1 for ch in cleaned if "\u4e00" <= ch <= "\u9fff") > 3:
        return False, "cjk_leak"
    clipped_orig = " ".join((orig_text or "").split()[:220]).strip().lower()
    if cleaned.strip().lower() == clipped_orig:
        return False, "verbatim_copy"
    return True, "ok"


def select_by_domain_quotas(df: pd.DataFrame, label_val: int, quotas: Dict[str, int], seed: int) -> pd.DataFrame:
    """Chọn mẫu cố định theo quota từng miền domain."""
    sub = df[df["label"] == label_val].copy()
    parts: List[pd.DataFrame] = []
    for i, (dom, quota) in enumerate(quotas.items()):
        dom_df = sub[sub["domain"] == dom]
        if len(dom_df) < quota:
            raise ValueError(f"Domain {dom} (label={label_val}) chỉ có {len(dom_df)} < {quota}")
        parts.append(dom_df.sample(n=quota, random_state=seed + i))
    return pd.concat(parts, axis=0)


def select_stratified(df: pd.DataFrame, label_val: int, target_n: int, seed: int) -> pd.DataFrame:
    """Lấy mẫu phân tầng chính xác target_n dòng theo phân bố domain (largest-remainder)."""
    sub = df[df["label"] == label_val].copy()
    counts = sub["domain"].value_counts()
    total = int(counts.sum())
    exact = {dom: (cnt / total) * target_n for dom, cnt in counts.items()}
    alloc = {dom: int(val) for dom, val in exact.items()}
    rem = target_n - sum(alloc.values())
    for dom in sorted(exact.keys(), key=lambda d: exact[d] - alloc[d], reverse=True):
        if rem <= 0:
            break
        if alloc[dom] < counts[dom]:
            alloc[dom] += 1
            rem -= 1
    parts = [
        sub[sub["domain"] == dom].sample(n=n_take, random_state=seed + i)
        for i, (dom, n_take) in enumerate(alloc.items())
        if n_take > 0
    ]
    out = pd.concat(parts, axis=0)
    assert len(out) == target_n, f"Stratified sample lệch kích thước: {len(out)} != {target_n}"
    return out


def assign_families_stratified(df: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Chia đều mẫu cho 3 họ LLM một cách phân tầng theo domain (round-robin sau khi shuffle)."""
    df_shuf = df.sample(frac=1.0, random_state=seed).copy()
    df_shuf = df_shuf.sort_values("domain", kind="mergesort")
    n_fams = len(LLM_FAMILIES)
    fam_keys = [LLM_FAMILIES[i % n_fams]["key"] for i in range(len(df_shuf))]
    df_shuf["llm_key"] = fam_keys
    df_shuf["style_idx"] = [i % len(REWRITE_STYLES) for i in range(len(df_shuf))]
    return df_shuf


def build_en_prompt(text: str, mode: str, style_idx: int, retry_attempt: int = 0) -> Tuple[str, str]:
    """Tạo (system_prompt, user_prompt) đa phong cách cho paired counterfactual và paraphrase."""
    clipped = " ".join((text or "").split()[:220])
    word_target = max(35, len(clipped.split()))
    sys_p = (
        "You are an expert English writer and editor. Output ONLY the single rewritten English passage "
        "with zero preamble, no commentary, no markdown bullets, and no quotation marks."
    )
    if retry_attempt >= 1:
        sys_p += " Ensure your output is complete English prose of at least 40 words."

    if mode == "paraphrase_ai":
        usr_p = (
            f"Completely paraphrase the following English passage so it reads fluidly and naturally without formulaic AI patterns. "
            f"Restructure sentences, preserve every factual detail, and keep approximately {word_target} words:\n\n{clipped}"
        )
    else:
        _, style_desc = REWRITE_STYLES[style_idx % len(REWRITE_STYLES)]
        usr_p = (
            f"{style_desc} Keep the exact topic, facts, and approximate length (~{word_target} words). "
            f"Original passage:\n\n{clipped}"
        )

    if retry_attempt >= 2:
        usr_p = (
            f"Rewrite the English text below into a single coherent English paragraph (~{word_target} words) "
            f"with fresh sentence structure and wording. Output ONLY the rewritten text:\n\n{clipped}"
        )
    return sys_p, usr_p


def format_chat_prompt(tok: Any, sys_p: str, usr_p: str, model_name: str) -> str:
    """Gộp system vào đầu user khi model là Gemma-2 (hoặc fallback khi template không hỗ trợ system)."""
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
    """Sinh theo batch trên GPU với OOM backoff và fallback greedy nếu gặp sampling inf/nan."""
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


def generate_for_family(
    spec: Dict[str, Any],
    tasks: List[Dict[str, Any]],
    device: str,
    dtype: torch.dtype,
    ckpt_path: Path,
) -> List[Dict[str, Any]]:
    """Nạp 1 họ LLM, sinh toàn bộ nhiệm vụ được phân bổ, retry lỗi và giải phóng sạch VRAM."""
    from transformers import AutoModelForCausalLM, AutoTokenizer

    model_name = spec["model_name"]
    fam_key = spec["key"]
    cur_bs = int(spec["batch_size"])
    attn_pref = spec.get("attn", "sdpa")

    print("\n" + "-" * 76, flush=True)
    print(f"[*] Nạp LLM family [{fam_key}]: {model_name} ({len(tasks)} mẫu)...", flush=True)
    t_fam = time.time()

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
    if torch.cuda.is_available():
        print(f"[v] VRAM sau khi nạp {fam_key}: {torch.cuda.memory_allocated(0) / (1024 ** 2):.1f} MB", flush=True)

    # Sanity check 1 câu đầu tiên trước vòng lặp lớn (KHÔNG ghi đè cur_bs!)
    probe_sys, probe_usr = build_en_prompt(tasks[0]["orig_text"], tasks[0]["mode"], tasks[0]["style_idx"], 0)
    probe_prompt = format_chat_prompt(tok, probe_sys, probe_usr, model_name)
    probe_outs, _ = run_batch_with_oom_backoff(model, tok, [probe_prompt], device, 180, 0.72, 1.08, 1)
    print(f"    [Sanity {fam_key}] bs_start={cur_bs} | {clean_llm_output(probe_outs[0])[:140]!r}", flush=True)

    sorted_indices = sorted(range(len(tasks)), key=lambda i: len(tasks[i]["orig_text"]))
    processed = 0
    last_ckpt = 0

    try:
        start = 0
        while start < len(tasks):
            batch_idx = sorted_indices[start : start + cur_bs]
            prompts = []
            for t_i in batch_idx:
                it = tasks[t_i]
                sys_p, usr_p = build_en_prompt(it["orig_text"], it["mode"], it["style_idx"], retry_attempt=0)
                prompts.append(format_chat_prompt(tok, sys_p, usr_p, model_name))

            raw_outs, cur_bs = run_batch_with_oom_backoff(model, tok, prompts, device, 340, 0.74, 1.08, cur_bs)
            for t_i, raw_out in zip(batch_idx, raw_outs):
                cleaned = clean_llm_output(raw_out)
                ok, _ = is_valid_en_generation(cleaned, tasks[t_i]["orig_text"])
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
                    sys_p, usr_p = build_en_prompt(it["orig_text"], it["mode"], it["style_idx"], retry_attempt=attempt)
                    prompts.append(format_chat_prompt(tok, sys_p, usr_p, model_name))
                raw_outs, cur_bs = run_batch_with_oom_backoff(
                    model, tok, prompts, device, 420, 0.65 if attempt == 1 else 0.55, 1.12, cur_bs
                )
                for t_i, raw_out in zip(batch_idx, raw_outs):
                    cleaned = clean_llm_output(raw_out)
                    ok, _ = is_valid_en_generation(cleaned, tasks[t_i]["orig_text"])
                    if ok or len(cleaned.split()) > len(tasks[t_i].get("generated_text", "").split()):
                        tasks[t_i]["generated_text"] = cleaned
                    tasks[t_i]["gen_ok"] = ok
            pd.DataFrame(tasks).to_csv(ckpt_path, index=False, encoding="utf-8-sig")
    finally:
        del model
        del tok
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        print(f"[v] Đã giải phóng GPU sau [{fam_key}] ({time.time() - t_fam:.1f}s)", flush=True)

    return tasks


def main() -> None:
    t0 = time.time()
    backend_dir = setup_environment()

    train_df = pd.read_csv(backend_dir / "data" / "english_v2_train.csv")
    val_df = pd.read_csv(backend_dir / "data" / "english_v2_val.csv")
    test_df = pd.read_csv(backend_dir / "data" / "english_v2_test.csv")
    test_hashes: Set[str] = {sha256_norm(t) for t in test_df["text"]}
    print(f"[*] Tập Test SHA-256 index: {len(test_hashes)} hashes (dùng kiểm định chống leakage)", flush=True)

    # 1. Chọn mẫu Train & Val phân tầng và phân bổ cho 3 họ LLM
    train_h_sel = assign_families_stratified(select_by_domain_quotas(train_df, 0, TRAIN_HUMAN_QUOTAS, SEED), SEED)
    train_a_sel = assign_families_stratified(select_stratified(train_df, 1, 600, SEED + 100), SEED + 101)
    val_h_sel = assign_families_stratified(select_by_domain_quotas(val_df, 0, VAL_HUMAN_QUOTAS, SEED + 200), SEED + 201)
    val_a_sel = assign_families_stratified(select_stratified(val_df, 1, 150, SEED + 300), SEED + 301)

    paired_train_human_indices: Set[int] = set(int(idx) for idx in train_h_sel.index)

    def _to_tasks(df_part: pd.DataFrame, split: str, mode: str, aug_type: str) -> List[Dict[str, Any]]:
        res: List[Dict[str, Any]] = []
        for orig_idx, row in df_part.iterrows():
            res.append({
                "split": split,
                "orig_row_idx": int(orig_idx),
                "mode": mode,
                "aug_type": aug_type,
                "domain": str(row["domain"]),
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
    print(f"[*] Tổng nhiệm vụ sinh Counterfactual EN: {len(all_tasks)} (3.000 Train + 600 Val)", flush=True)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32

    completed_tasks: List[Dict[str, Any]] = []
    ckpt_files: List[Path] = []
    for spec in LLM_FAMILIES:
        fam_tasks = [t for t in all_tasks if t["llm_key"] == spec["key"]]
        ckpt_path = OUTPUT_DIR / f"ckpt_aug_en_{spec['key']}.csv"
        ckpt_files.append(ckpt_path)
        completed_tasks.extend(generate_for_family(spec, fam_tasks, device, dtype, ckpt_path))

    # 2. Tổng hợp dữ liệu mới, loại bỏ mẫu lỗi hoặc trùng SHA-256 với Test/nội bộ
    fam_model_map = {s["key"]: s["model_name"] for s in LLM_FAMILIES}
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
        style_name = REWRITE_STYLES[task["style_idx"] % len(REWRITE_STYLES)][0] if task["aug_type"] == "paired_human_rewrite" else "paraphrase"
        src_str = f"cf_{task['llm_key']}_{style_name}|{task['orig_source']}"
        row_obj = {
            "text": gen_text,
            "label": 1,
            "domain": task["domain"],
            "source": src_str,
            "word_count": len(gen_text.split()),
            "sample_weight": 1.00 if task["aug_type"] == "paired_human_rewrite" else 0.80,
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

    # 3. Gán sample_weight cho Train gốc và cân bằng chính xác 50/50 Human vs AI
    orig_train_rows: List[Dict[str, Any]] = []
    for idx, row in train_df.iterrows():
        lbl = int(row["label"])
        if lbl == 0:
            is_paired = int(idx) in successful_paired_train_indices
            w = 1.50 if is_paired else 1.00
            a_type = "original_paired_human" if is_paired else "original"
        else:
            w = 0.65
            a_type = "original"
        orig_train_rows.append({
            "text": str(row["text"]),
            "label": lbl,
            "domain": str(row["domain"]),
            "source": str(row["source"]),
            "word_count": int(row["word_count"]) if pd.notna(row.get("word_count")) else len(str(row["text"]).split()),
            "sample_weight": w,
            "aug_type": a_type,
        })

    train_v3_df = pd.DataFrame(orig_train_rows + aug_train_rows)
    sum_w_human = float(train_v3_df.loc[train_v3_df["label"] == 0, "sample_weight"].sum())
    sum_w_ai_raw = float(train_v3_df.loc[train_v3_df["label"] == 1, "sample_weight"].sum())
    ai_scale = sum_w_human / sum_w_ai_raw
    train_v3_df.loc[train_v3_df["label"] == 1, "sample_weight"] = (
        train_v3_df.loc[train_v3_df["label"] == 1, "sample_weight"] * ai_scale
    )

    sum_w_ai_norm = float(train_v3_df.loc[train_v3_df["label"] == 1, "sample_weight"].sum())
    assert abs(sum_w_human - sum_w_ai_norm) < 1e-4, f"Mất cân bằng trọng số: H={sum_w_human} vs AI={sum_w_ai_norm}"

    # 4. Chuẩn bị Val mở rộng (1.200 Val gốc + Counterfactual Val)
    orig_val_rows: List[Dict[str, Any]] = []
    for _, row in val_df.iterrows():
        orig_val_rows.append({
            "text": str(row["text"]),
            "label": int(row["label"]),
            "domain": str(row["domain"]),
            "source": str(row["source"]),
            "word_count": int(row["word_count"]) if pd.notna(row.get("word_count")) else len(str(row["text"]).split()),
            "sample_weight": 1.0,
            "aug_type": "original",
        })
    val_v3_df = pd.DataFrame(orig_val_rows + aug_val_rows)

    # 5. Kiểm tra Leakage SHA-256 tuyệt đối lần cuối trước khi ghi file
    cols = ["text", "label", "domain", "source", "word_count", "sample_weight", "aug_type"]
    train_v3_df = train_v3_df[cols].sample(frac=1.0, random_state=SEED).reset_index(drop=True)
    val_v3_df = val_v3_df[cols].reset_index(drop=True)

    train_hashes_final = {sha256_norm(t) for t in train_v3_df["text"]}
    val_hashes_final = {sha256_norm(t) for t in val_v3_df["text"]}
    assert len(train_hashes_final & test_hashes) == 0, "PHÁT HIỆN LEAKAGE TRAIN ∩ TEST!"
    assert len(val_hashes_final & test_hashes) == 0, "PHÁT HIỆN LEAKAGE VAL ∩ TEST!"

    train_out_path = OUTPUT_DIR / "english_v3_train.csv"
    val_out_path = OUTPUT_DIR / "english_v3_val_ext.csv"
    train_v3_df.to_csv(train_out_path, index=False, encoding="utf-8-sig")
    val_v3_df.to_csv(val_out_path, index=False, encoding="utf-8-sig")

    for ckpt in ckpt_files:
        if ckpt.exists():
            ckpt.unlink()

    elapsed_sec = round(time.time() - t0, 1)
    by_family_stats = {}
    for s in LLM_FAMILIES:
        sub_t = [t for t in completed_tasks if t["llm_key"] == s["key"]]
        by_family_stats[s["key"]] = {
            "model_name": s["model_name"],
            "assigned": len(sub_t),
            "gen_ok": sum(1 for t in sub_t if t.get("gen_ok")),
        }

    summary = {
        "elapsed_sec": elapsed_sec,
        "models_used": fam_model_map,
        "leaked_filtered": leaked_filtered,
        "sha256_overlap_train_test": 0,
        "sha256_overlap_val_test": 0,
        "train_v3": {
            "total_rows": int(len(train_v3_df)),
            "human_rows": int((train_v3_df["label"] == 0).sum()),
            "ai_rows": int((train_v3_df["label"] == 1).sum()),
            "paired_target": len(paired_train_human_indices),
            "paired_gen_ok": len(successful_paired_train_indices),
            "aug_paraphrase_ok": int((train_v3_df["aug_type"] == "paraphrase_ai").sum()),
            "sum_weight_human": round(sum_w_human, 4),
            "sum_weight_ai": round(sum_w_ai_norm, 4),
            "ai_weight_scale": round(ai_scale, 6),
        },
        "val_v3_ext": {
            "total_rows": int(len(val_v3_df)),
            "original_rows": len(orig_val_rows),
            "counterfactual_rows": len(aug_val_rows),
        },
        "by_llm_family": by_family_stats,
    }
    (OUTPUT_DIR / "aug_en_v3_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n" + "=" * 76, flush=True)
    print(f"[v] HOÀN TẤT SINH DỮ LIỆU EN v3 TRONG {elapsed_sec}s!", flush=True)
    print(f"    english_v3_train.csv  : {len(train_v3_df)} dòng | sum_w H={sum_w_human:.2f} == AI={sum_w_ai_norm:.2f}", flush=True)
    print(f"    english_v3_val_ext.csv: {len(val_v3_df)} dòng", flush=True)
    print("    SHA-256 overlap Test  : 0 (Sạch 100%)", flush=True)
    print("=" * 76, flush=True)


if __name__ == "__main__":
    main()
