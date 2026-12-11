"""
Kaggle Tesla T4 Job: Sinh tập kiểm định Unseen Hold-Out #2 bằng microsoft/Phi-3.5-mini-instruct
trên TOÀN BỘ 100% english_v2_test.csv (1.200 mẫu) và vietnamese_v3_test.csv (2.250 mẫu).

Tuân thủ tuyệt đối ml-unseen-gate.md:
  - Clone từ https://github.com/D1vine-xyz/VeriText-AI.git vào /tmp/VeriText-AI
  - Native transformers (trust_remote_code=False), FP16, attn_implementation="sdpa" fallback "eager",
    use_cache=True, left-padding, batch_size=12 (tự hạ xuống 6 -> 3 -> 1 nếu OOM)
  - Sanity check 2 mẫu (1 EN + 1 VI) đầu tiên trước vòng lặp chính
  - Lưu checkpoint định kỳ mỗi 200 mẫu vào /kaggle/working/
"""

import gc
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd
import torch


REPO_URL = "https://github.com/D1vine-xyz/VeriText-AI.git"
CLONE_DIR = "/tmp/VeriText-AI"
OUTPUT_DIR = Path("/kaggle/working")
MODEL_NAME = "microsoft/Phi-3.5-mini-instruct"
INITIAL_BATCH_SIZE = 12
CHECKPOINT_EVERY = 200
MAX_RETRIES = 2

VI_DIACRITIC_CHARS = set(
    "àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩị"
    "òóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ"
    "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊ"
    "ÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ"
)

_PREAMBLE_RE = re.compile(
    r"^(?:"
    r"(?:sure|certainly|of\s+course)[!,.\s]+|"
    r"(?:here\s+is|below\s+is)\s+(?:the\s+|a\s+)?(?:rewritten|paraphrased)\s+(?:text|version|passage)[^:\n]*:|"
    r"rewritten\s+(?:text|version|passage)[^:\n]*:|"
    r"paraphrased\s+(?:text|version|passage)[^:\n]*:|"
    r"(?:chắc\s+chắn\s+rồi|vâng)[!,.\s]+|"
    r"dưới\s+đây\s+là\s+[^:\n]*:|"
    r"đây\s+là\s+(?:đoạn\s+văn|bản)\s+[^:\n]*:|"
    r"bản\s+viết\s+lại[^:\n]*:|"
    r"đoạn\s+văn\s+(?:đã\s+)?viết\s+lại[^:\n]*:"
    r")\s*",
    flags=re.IGNORECASE,
)


def setup_environment() -> Path:
    """Kiểm tra GPU, đảm bảo transformers hỗ trợ native Phi-3.5 và clone repo VeriText-AI."""
    print("=" * 76, flush=True)
    print(f"  VERITEXT AI v4 — UNSEEN HOLD-OUT #2 ({MODEL_NAME})", flush=True)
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
            print("[*] Đang nâng cấp transformers + accelerate để dùng native Phi-3.5...", flush=True)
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
    assert (backend_dir / "data" / "english_v2_test.csv").exists(), "Thiếu english_v2_test.csv"
    assert (backend_dir / "data" / "vietnamese_v3_test.csv").exists(), "Thiếu vietnamese_v3_test.csv"
    return backend_dir


def clean_llm_output(text: str) -> str:
    """Làm sạch code fence, preamble dẫn nhập và dấu ngoặc kép bao ngoài."""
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
    """Tính tỷ lệ ký tự mang dấu tiếng Việt trên tổng độ dài văn bản."""
    s = (text or "").strip()
    if not s:
        return 0.0
    return sum(1 for ch in s if ch in VI_DIACRITIC_CHARS) / len(s)


def cjk_char_count(text: str) -> int:
    """Đếm số ký tự chữ Hán để phát hiện rò rỉ ngôn ngữ."""
    return sum(1 for ch in (text or "") if "\u4e00" <= ch <= "\u9fff")


def is_valid_generation(cleaned: str, orig_text: str, lang: str) -> Tuple[bool, str]:
    """Kiểm tra chất lượng văn bản sinh ra (>= 15 từ, không rò CJK, VI đủ dấu)."""
    words = cleaned.split()
    if len(words) < 15:
        return False, f"too_short({len(words)})"
    if cjk_char_count(cleaned) > 3:
        return False, "cjk_leak"
    if lang == "vi":
        ratio = vi_diacritic_ratio(cleaned)
        if ratio < 0.025:
            return False, f"low_vi_diacritics({ratio:.4f})"
    clipped_orig = " ".join((orig_text or "").split()[:220]).strip().lower()
    if cleaned.strip().lower() == clipped_orig:
        return False, "verbatim_copy"
    return True, "ok"


def build_rewrite_prompt(text: str, lang: str, mode: str, retry_attempt: int = 0) -> Tuple[str, str]:
    """Tạo (system_prompt, user_prompt) giữ đúng văn phong tự nhiên của evaluate_unseen_llm.py."""
    clipped = " ".join((text or "").split()[:220])
    word_target = max(30, len(clipped.split()))

    if lang == "vi":
        sys_p = (
            "Bạn là biên tập viên tiếng Việt giàu kinh nghiệm. "
            "Chỉ xuất ra đúng đoạn văn đã viết lại bằng tiếng Việt có dấu chuẩn xác, "
            "không kèm lời mở đầu, giải thích hay dấu ngoặc kép."
        )
        if retry_attempt >= 1:
            sys_p += (
                " BẮT BUỘC viết hoàn toàn bằng tiếng Việt tự nhiên (tuyệt đối không viết bằng tiếng Anh) "
                "và giữ độ dài tối thiểu 40 từ."
            )
        if mode == "paraphrase_ai":
            usr_p = (
                f"Hãy diễn đạt lại hoàn toàn đoạn văn sau theo văn phong tự nhiên như sinh viên Việt Nam tự viết, "
                f"thay đổi cấu trúc câu, tránh các cụm từ sáo rỗng kiểu máy móc, giữ nguyên ý chính và độ dài khoảng {word_target} từ:\n\n"
                f"{clipped}"
            )
        else:
            usr_p = (
                f"Hãy đọc đoạn văn gốc sau và viết lại hoàn toàn thành một đoạn văn tiếng Việt mạch lạc, tự nhiên "
                f"bằng cách hành văn riêng của bạn, giữ đúng nội dung chính và độ dài khoảng {word_target} từ:\n\n"
                f"{clipped}"
            )
        if retry_attempt >= 2:
            usr_p = (
                f"Viết lại đoạn văn tiếng Việt dưới đây thành một đoạn văn mới hoàn chỉnh bằng tiếng Việt có dấu "
                f"(khoảng {word_target} từ, giữ nguyên ý chính, không giải thích thêm):\n\n{clipped}"
            )
        return sys_p, usr_p

    sys_p = (
        "You are an experienced editor. Output ONLY the single rewritten English passage "
        "with no preamble, explanation, bullet list, or quotation marks."
    )
    if retry_attempt >= 1:
        sys_p += " Output strictly in fluent English prose of at least 40 words."
    if mode == "paraphrase_ai":
        usr_p = (
            f"Completely paraphrase the following English passage so it sounds natural and human-written. "
            f"Vary sentence rhythm, avoid generic AI clichés, preserve the core meaning, and keep around {word_target} words:\n\n"
            f"{clipped}"
        )
    else:
        usr_p = (
            f"Rewrite the following English passage completely in your own clear, fluent wording while keeping the same facts, "
            f"topic, and approximate length (~{word_target} words):\n\n"
            f"{clipped}"
        )
    if retry_attempt >= 2:
        usr_p = (
            f"Rewrite the passage below into a complete, fluent English paragraph of roughly {word_target} words "
            f"using different sentence structures and wording. Output ONLY the rewritten paragraph:\n\n{clipped}"
        )
    return sys_p, usr_p


def format_chat_prompt(tok: Any, sys_p: str, usr_p: str) -> str:
    """Format chat prompt bằng chat_template của Phi-3.5 (fallback gộp system nếu template không hỗ trợ)."""
    try:
        msgs = [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}]
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    except Exception:
        merged_msgs = [{"role": "user", "content": f"{sys_p}\n\n{usr_p}"}]
        return tok.apply_chat_template(merged_msgs, tokenize=False, add_generation_prompt=True)


def load_phi35_native(device: str, dtype: torch.dtype, prefer_attn: str = "sdpa") -> Tuple[Any, Any, str]:
    """Nạp microsoft/Phi-3.5-mini-instruct bằng native transformers (trust_remote_code=False)."""
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(MODEL_NAME, trust_remote_code=False)
    tok.padding_side = "left"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    attn_order = [prefer_attn, "eager"] if prefer_attn != "eager" else ["eager"]
    last_err = None
    for attn_impl in attn_order:
        try:
            print(f"[*] Thử nạp {MODEL_NAME} (trust_remote_code=False, attn={attn_impl}, {dtype})...", flush=True)
            model = AutoModelForCausalLM.from_pretrained(
                MODEL_NAME,
                torch_dtype=dtype,
                trust_remote_code=False,
                attn_implementation=attn_impl,
                low_cpu_mem_usage=True,
            ).to(device)
            model.eval()
            if torch.cuda.is_available():
                vram_mb = torch.cuda.memory_allocated(0) / (1024 ** 2)
                print(f"[v] Đã nạp Phi-3.5 với attn={attn_impl} (VRAM: {vram_mb:.1f} MB)", flush=True)
            return model, tok, attn_impl
        except Exception as exc:
            last_err = exc
            print(f"[!] Nạp với attn={attn_impl} thất bại: {exc}", flush=True)
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    raise RuntimeError(f"Không thể nạp {MODEL_NAME}: {last_err}")


def run_sanity_check(
    model: Any,
    tok: Any,
    en_df: pd.DataFrame,
    vi_df: pd.DataFrame,
    device: str,
    dtype: torch.dtype,
    attn_impl: str,
) -> Tuple[Any, Any, bool, str]:
    """Chạy sanity check 2 mẫu đầu tiên (1 EN + 1 VI) để xác nhận sinh tốt và kiểm tra use_cache."""
    print("\n[*] SANITY CHECK: Đang chạy thử 2 mẫu đầu tiên (1 EN + 1 VI)...", flush=True)
    en_row = en_df.iloc[0]
    vi_row = vi_df.iloc[0]
    en_mode = "paraphrase_ai" if int(en_row["label"]) == 1 else "rewrite_human"
    vi_mode = "paraphrase_ai" if int(vi_row["label"]) == 1 else "rewrite_human"

    p_en = format_chat_prompt(tok, *build_rewrite_prompt(str(en_row["text"]), "en", en_mode, 0))
    p_vi = format_chat_prompt(tok, *build_rewrite_prompt(str(vi_row["text"]), "vi", vi_mode, 0))

    use_cache_flag = True
    try:
        enc = tok([p_en, p_vi], return_tensors="pt", padding=True, truncation=True, max_length=1024).to(device)
        prompt_len = enc["input_ids"].shape[1]
        with torch.inference_mode():
            gen_ids = model.generate(
                **enc,
                max_new_tokens=220,
                do_sample=True,
                temperature=0.72,
                top_p=0.90,
                repetition_penalty=1.08,
                pad_token_id=tok.pad_token_id,
                use_cache=True,
            )
    except Exception as exc:
        print(f"[!] Sanity check gặp lỗi với attn={attn_impl}, use_cache=True: {exc}", flush=True)
        if attn_impl != "eager":
            del model, tok
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            model, tok, attn_impl = load_phi35_native(device, dtype, prefer_attn="eager")
        use_cache_flag = False
        enc = tok([p_en, p_vi], return_tensors="pt", padding=True, truncation=True, max_length=1024).to(device)
        prompt_len = enc["input_ids"].shape[1]
        with torch.inference_mode():
            gen_ids = model.generate(
                **enc,
                max_new_tokens=220,
                do_sample=True,
                temperature=0.72,
                top_p=0.90,
                repetition_penalty=1.08,
                pad_token_id=tok.pad_token_id,
                use_cache=False,
            )

    out_en = clean_llm_output(tok.decode(gen_ids[0, prompt_len:], skip_special_tokens=True))
    out_vi = clean_llm_output(tok.decode(gen_ids[1, prompt_len:], skip_special_tokens=True))
    print(f"    [Sanity EN] words={len(out_en.split())} | preview={out_en[:160]!r}", flush=True)
    print(
        f"    [Sanity VI] words={len(out_vi.split())} | diacritic={vi_diacritic_ratio(out_vi):.4f} | preview={out_vi[:160]!r}",
        flush=True,
    )
    return model, tok, use_cache_flag, attn_impl


def run_batch_with_oom_backoff(
    model: Any,
    tok: Any,
    prompts: List[str],
    device: str,
    max_new_tokens: int,
    temperature: float,
    repetition_penalty: float,
    batch_size: int,
    use_cache_flag: bool,
) -> Tuple[List[str], int]:
    """Sinh văn bản theo batch, tự động hạ batch_size (12 -> 6 -> 3 -> 1) nếu gặp CUDA OOM."""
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
                    use_cache=use_cache_flag,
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
                        use_cache=use_cache_flag,
                    )
                for b_i in range(len(sub_prompts)):
                    outputs.append(tok.decode(gen_ids[b_i, prompt_len:], skip_special_tokens=True))
                idx += len(sub_prompts)
                continue
            raise
    return outputs, cur_bs


def process_split(
    model: Any,
    tok: Any,
    df: pd.DataFrame,
    lang: str,
    group_col: str,
    device: str,
    batch_size: int,
    use_cache_flag: bool,
    ckpt_path: Path,
) -> Tuple[pd.DataFrame, int]:
    """Xử lý toàn bộ 100% tập test với length-sorted batching, checkpoint 200 mẫu và tối đa 2 lần retry."""
    n_total = len(df)
    records: List[Dict[str, Any]] = [None] * n_total  # type: ignore

    for row_idx, row in df.iterrows():
        orig_label = int(row["label"])
        mode = "paraphrase_ai" if orig_label == 1 else "rewrite_human"
        records[row_idx] = {
            "row_idx": int(row_idx),
            "orig_label": orig_label,
            group_col: str(row.get(group_col, "")),
            "source": str(row.get("source", "")),
            "mode": mode,
            "orig_text": str(row["text"]),
            "rewritten_text": "",
            "llm_model": MODEL_NAME,
            "gen_ok": False,
        }

    sorted_indices = sorted(range(n_total), key=lambda i: len(records[i]["orig_text"]))
    max_new_tokens = 420 if lang == "vi" else 360
    cur_bs = batch_size
    processed = 0
    last_ckpt = 0

    print(f"\n[*] Bắt đầu sinh {lang.upper()} ({n_total} mẫu, batch_size={cur_bs})...", flush=True)
    t_start = time.time()

    for start in range(0, n_total, cur_bs):
        batch_indices = sorted_indices[start : start + cur_bs]
        prompts = []
        for r_idx in batch_indices:
            rec = records[r_idx]
            sys_p, usr_p = build_rewrite_prompt(rec["orig_text"], lang=lang, mode=rec["mode"], retry_attempt=0)
            prompts.append(format_chat_prompt(tok, sys_p, usr_p))

        raw_outs, cur_bs = run_batch_with_oom_backoff(
            model=model,
            tok=tok,
            prompts=prompts,
            device=device,
            max_new_tokens=max_new_tokens,
            temperature=0.72,
            repetition_penalty=1.08,
            batch_size=cur_bs,
            use_cache_flag=use_cache_flag,
        )
        for r_idx, raw_out in zip(batch_indices, raw_outs):
            cleaned = clean_llm_output(raw_out)
            ok, _ = is_valid_generation(cleaned, records[r_idx]["orig_text"], lang)
            records[r_idx]["rewritten_text"] = cleaned
            records[r_idx]["gen_ok"] = ok

        processed += len(batch_indices)
        if processed - last_ckpt >= CHECKPOINT_EVERY or processed == n_total:
            ok_cnt = sum(1 for r in records if r["gen_ok"])
            pd.DataFrame(records).to_csv(ckpt_path, index=False, encoding="utf-8-sig")
            last_ckpt = processed
            elapsed = time.time() - t_start
            print(
                f"    [{lang.upper()} Pass 0] {processed}/{n_total} | gen_ok={ok_cnt} | "
                f"bs={cur_bs} | {elapsed:.1f}s -> Đã lưu checkpoint {ckpt_path.name}",
                flush=True,
            )

    for attempt in range(1, MAX_RETRIES + 1):
        failed_indices = [i for i, r in enumerate(records) if not r["gen_ok"]]
        if not failed_indices:
            break
        print(f"    [{lang.upper()} Retry #{attempt}] Đang chạy lại {len(failed_indices)} mẫu lỗi...", flush=True)
        temp_val = 0.65 if attempt == 1 else 0.55
        rep_pen = 1.12 if attempt == 1 else 1.15
        retry_tokens = max_new_tokens + 60
        for start in range(0, len(failed_indices), cur_bs):
            batch_indices = failed_indices[start : start + cur_bs]
            prompts = []
            for r_idx in batch_indices:
                rec = records[r_idx]
                sys_p, usr_p = build_rewrite_prompt(rec["orig_text"], lang=lang, mode=rec["mode"], retry_attempt=attempt)
                prompts.append(format_chat_prompt(tok, sys_p, usr_p))

            raw_outs, cur_bs = run_batch_with_oom_backoff(
                model=model,
                tok=tok,
                prompts=prompts,
                device=device,
                max_new_tokens=retry_tokens,
                temperature=temp_val,
                repetition_penalty=rep_pen,
                batch_size=cur_bs,
                use_cache_flag=use_cache_flag,
            )
            for r_idx, raw_out in zip(batch_indices, raw_outs):
                cleaned = clean_llm_output(raw_out)
                ok, _ = is_valid_generation(cleaned, records[r_idx]["orig_text"], lang)
                if ok or len(cleaned.split()) > len(records[r_idx]["rewritten_text"].split()):
                    records[r_idx]["rewritten_text"] = cleaned
                records[r_idx]["gen_ok"] = ok

        pd.DataFrame(records).to_csv(ckpt_path, index=False, encoding="utf-8-sig")
        ok_cnt = sum(1 for r in records if r["gen_ok"])
        print(f"    [{lang.upper()} Sau Retry #{attempt}] gen_ok={ok_cnt}/{n_total}", flush=True)

    cols = ["row_idx", "orig_label", group_col, "source", "mode", "orig_text", "rewritten_text", "llm_model", "gen_ok"]
    out_df = pd.DataFrame(records)[cols].sort_values("row_idx").reset_index(drop=True)
    return out_df, cur_bs


def main() -> None:
    t0 = time.time()
    backend_dir = setup_environment()

    en_df = pd.read_csv(backend_dir / "data" / "english_v2_test.csv")
    vi_df = pd.read_csv(backend_dir / "data" / "vietnamese_v3_test.csv")
    print(f"[*] Đã nạp full Test sets: EN={len(en_df)}, VI={len(vi_df)}", flush=True)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32

    model, tok, attn_impl = load_phi35_native(device=device, dtype=dtype, prefer_attn="sdpa")
    en_ckpt = OUTPUT_DIR / "ckpt_en_test_holdout_phi35.csv"
    vi_ckpt = OUTPUT_DIR / "ckpt_vi_test_holdout_phi35.csv"

    try:
        model, tok, use_cache_flag, attn_impl = run_sanity_check(
            model=model,
            tok=tok,
            en_df=en_df,
            vi_df=vi_df,
            device=device,
            dtype=dtype,
            attn_impl=attn_impl,
        )
        en_out, next_bs = process_split(
            model=model,
            tok=tok,
            df=en_df,
            lang="en",
            group_col="domain",
            device=device,
            batch_size=INITIAL_BATCH_SIZE,
            use_cache_flag=use_cache_flag,
            ckpt_path=en_ckpt,
        )
        vi_out, _ = process_split(
            model=model,
            tok=tok,
            df=vi_df,
            lang="vi",
            group_col="genre",
            device=device,
            batch_size=next_bs,
            use_cache_flag=use_cache_flag,
            ckpt_path=vi_ckpt,
        )
    finally:
        del model
        del tok
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    en_final = OUTPUT_DIR / "en_test_holdout_phi35.csv"
    vi_final = OUTPUT_DIR / "vi_test_holdout_phi35.csv"
    en_out.to_csv(en_final, index=False, encoding="utf-8-sig")
    vi_out.to_csv(vi_final, index=False, encoding="utf-8-sig")

    assert len(en_out) == len(en_df), f"Thiếu dòng EN: {len(en_out)} != {len(en_df)}"
    assert len(vi_out) == len(vi_df), f"Thiếu dòng VI: {len(vi_out)} != {len(vi_df)}"

    for ckpt in (en_ckpt, vi_ckpt):
        if ckpt.exists():
            ckpt.unlink()

    elapsed_sec = round(time.time() - t0, 1)
    summary = {
        "llm_model": MODEL_NAME,
        "attn_implementation": attn_impl,
        "use_cache": use_cache_flag,
        "elapsed_sec": elapsed_sec,
        "english": {
            "total_rows": int(len(en_out)),
            "gen_ok_count": int(en_out["gen_ok"].sum()),
            "gen_ok_rate": round(float(en_out["gen_ok"].mean()), 4),
            "paraphrase_ai_ok": int(en_out[(en_out["mode"] == "paraphrase_ai") & (en_out["gen_ok"])].shape[0]),
            "rewrite_human_ok": int(en_out[(en_out["mode"] == "rewrite_human") & (en_out["gen_ok"])].shape[0]),
            "output_file": str(en_final),
        },
        "vietnamese": {
            "total_rows": int(len(vi_out)),
            "gen_ok_count": int(vi_out["gen_ok"].sum()),
            "gen_ok_rate": round(float(vi_out["gen_ok"].mean()), 4),
            "paraphrase_ai_ok": int(vi_out[(vi_out["mode"] == "paraphrase_ai") & (vi_out["gen_ok"])].shape[0]),
            "rewrite_human_ok": int(vi_out[(vi_out["mode"] == "rewrite_human") & (vi_out["gen_ok"])].shape[0]),
            "output_file": str(vi_final),
        },
        "overall": {
            "total_rows": int(len(en_out) + len(vi_out)),
            "gen_ok_count": int(en_out["gen_ok"].sum() + vi_out["gen_ok"].sum()),
            "gen_ok_rate": round(float((en_out["gen_ok"].sum() + vi_out["gen_ok"].sum()) / (len(en_out) + len(vi_out))), 4),
        },
    }
    summary_path = OUTPUT_DIR / "holdout_summary_phi35.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + "=" * 76, flush=True)
    print(f"[v] HOÀN TẤT {MODEL_NAME} TRONG {elapsed_sec}s!", flush=True)
    print(f"    EN: {summary['english']['gen_ok_count']}/{summary['english']['total_rows']} ({summary['english']['gen_ok_rate']*100:.2f}%)", flush=True)
    print(f"    VI: {summary['vietnamese']['gen_ok_count']}/{summary['vietnamese']['total_rows']} ({summary['vietnamese']['gen_ok_rate']*100:.2f}%)", flush=True)
    print("=" * 76, flush=True)


if __name__ == "__main__":
    main()
