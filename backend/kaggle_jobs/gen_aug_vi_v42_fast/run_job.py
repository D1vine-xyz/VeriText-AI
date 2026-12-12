"""
Kaggle Tesla T4 Fast Job (~35–40 phút): Sinh bổ sung 4.350 mẫu đối chứng đa họ LLM Tiếng Việt (v4.2-fast)
chỉ dùng các mô hình 1B–3B tốc độ cao (KHÔNG fallback 6B chậm, CẤM tuyệt đối Qwen/* & Phi-*):
  1. tiiuae/Falcon3-3B-Instruct (TII UAE, 3B FP16, bs=24)
  2. unsloth/Llama-3.2-1B-Instruct (Meta small English-centric 1B FP16, bs=32)
  3. ibm-granite/granite-3.1-2b-instruct (IBM 2B FP16, bs=24; fallback nhanh tiiuae/Falcon3-1B-Instruct)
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
SEED = 2027
CHECKPOINT_EVERY = 250
MAX_RETRIES = 1

MODEL_SLOTS: List[Dict[str, Any]] = [
    {"key": "falcon3", "model_name": "tiiuae/Falcon3-3B-Instruct", "batch_size": 24, "attn": "sdpa"},
    {"key": "llama1b", "model_name": "unsloth/Llama-3.2-1B-Instruct", "batch_size": 32, "attn": "sdpa"},
    {"key": "granite31", "model_name": "ibm-granite/granite-3.1-2b-instruct", "batch_size": 24, "attn": "sdpa"},
]
FAST_FALLBACK: Dict[str, Any] = {
    "key": "falcon1b",
    "model_name": "tiiuae/Falcon3-1B-Instruct",
    "batch_size": 32,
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
}

REWRITE_STYLES_VI: List[Tuple[str, str]] = [
    ("literal_faithful", "Hãy viết lại từng ý của đoạn văn sau bằng tiếng Việt rõ ràng, trung thành với nội dung gốc nhưng dùng từ ngữ và cấu trúc câu mới."),
    ("academic_coherent", "Hãy diễn đạt lại đoạn văn sau theo văn phong học thuật tiếng Việt mạch lạc, giữ đúng thuật ngữ chuyên môn nhưng đặt câu khác hoàn toàn."),
    ("genre_faithful", "Hãy giữ nguyên thể loại (văn học, thơ ca, pháp luật, khoa học hoặc báo chí) và ý chính của đoạn văn sau, viết lại bằng câu chữ tiếng Việt mới."),
    ("concise_plain", "Hãy viết lại đoạn văn sau thật súc tích bằng tiếng Việt, tránh các cụm từ sáo rỗng như 'Tóm lại', 'Trong bối cảnh hiện nay', 'Nhìn chung'."),
    ("student_natural", "Hãy viết lại đoạn văn sau bằng lời văn tiếng Việt của riêng bạn, giữ nguyên ý chính và độ dài tương đương bản gốc."),
]

VI_DIACRITIC_CHARS = set(
    "àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ"
    "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ"
)

_PREAMBLE_RE = re.compile(
    r"^(?:(?:chắc\s+chắn\s+rồi|vâng|dạ)[!,.\s]+|dưới\s+đây\s+là\s+[^:\n]*:|đây\s+là\s+(?:đoạn\s+văn|bản)\s+[^:\n]*:|bản\s+viết\s+lại[^:\n]*:|đoạn\s+văn\s+(?:đã\s+)?viết\s+lại[^:\n]*:|(?:sure|certainly|here(?:'s|\s+is)|below\s+is)[^:\n]*:)\s*",
    flags=re.IGNORECASE,
)


def sha256_norm(text: str) -> str:
    return hashlib.sha256(str(text or "").strip().encode("utf-8")).hexdigest()


def assert_no_forbidden_models(specs: List[Dict[str, Any]]) -> None:
    for spec in specs:
        low = spec["model_name"].lower()
        assert "qwen" not in low and "phi" not in low, f"VI PHẠM CẤM LEAKAGE: {spec['model_name']}"


def setup_environment() -> Path:
    assert_no_forbidden_models(MODEL_SLOTS + [FAST_FALLBACK])
    print("=" * 78, flush=True)
    print("  VERITEXT AI v4.2-FAST — SINH ĐỐI CHỨNG ĐA HỌ LLM TIẾNG VIỆT (~35-40 PHÚT)", flush=True)
    print("=" * 78, flush=True)
    print(f"[*] PyTorch: {torch.__version__} | CUDA: {torch.cuda.is_available()}", flush=True)
    if torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        print(f"[*] GPU: {props.name} ({props.total_memory / (1024 ** 3):.2f} GB)", flush=True)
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
    return sum(1 for ch in s if ch in VI_DIACRITIC_CHARS) / max(len(s), 1)


def is_valid_vi_generation(cleaned: str, orig_text: str, min_diacritic: float = 0.015) -> Tuple[bool, str]:
    words = cleaned.split()
    if len(words) < 15:
        return False, "short"
    if sum(1 for ch in cleaned if "\u4e00" <= ch <= "\u9fff") > 5:
        return False, "cjk"
    if vi_diacritic_ratio(cleaned) < min_diacritic:
        return False, "low_vi"
    clipped_orig = " ".join((orig_text or "").split()[:200]).strip().lower()
    if cleaned.strip().lower() == clipped_orig:
        return False, "verbatim"
    return True, "ok"


def select_by_genre_quotas(df: pd.DataFrame, label_val: int, quotas: Dict[str, int], seed: int) -> pd.DataFrame:
    sub = df[df["label"] == label_val].copy()
    parts = [sub[sub["genre"] == g].sample(n=min(q, len(sub[sub["genre"] == g])), random_state=seed + i) for i, (g, q) in enumerate(quotas.items())]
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
    return pd.concat([sub[sub["genre"] == g].sample(n=n_take, random_state=seed + i) for i, (g, n_take) in enumerate(alloc.items()) if n_take > 0], axis=0)


def build_vi_prompt(text: str, mode: str, style_idx: int, retry_attempt: int = 0) -> Tuple[str, str]:
    clipped = " ".join((text or "").split()[:190])
    word_target = max(35, len(clipped.split()))
    sys_p = "Bạn là biên tập viên tiếng Việt. Chỉ xuất ra đúng MỘT đoạn văn tiếng Việt có dấu đã viết lại, không thêm lời dẫn."
    if retry_attempt >= 1:
        sys_p += " BẮT BUỘC dùng tiếng Việt có dấu, dài tối thiểu 35 từ."
    if mode == "paraphrase_ai":
        usr_p = f"Hãy diễn đạt lại đoạn văn tiếng Việt sau bằng câu chữ và cấu trúc hoàn toàn mới (~{word_target} từ):\n\n{clipped}"
    else:
        _, style_desc = REWRITE_STYLES_VI[style_idx % len(REWRITE_STYLES_VI)]
        usr_p = f"{style_desc} Độ dài khoảng {word_target} từ.\n\nĐoạn văn gốc:\n{clipped}"
    return sys_p, usr_p


def format_chat_prompt(tok: Any, sys_p: str, usr_p: str) -> str:
    try:
        return tok.apply_chat_template([{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}], tokenize=False, add_generation_prompt=True)
    except Exception:
        return tok.apply_chat_template([{"role": "user", "content": f"{sys_p}\n\n{usr_p}"}], tokenize=False, add_generation_prompt=True)


def run_batch(model: Any, tok: Any, prompts: List[str], device: str, max_new_tokens: int, temperature: float, batch_size: int) -> Tuple[List[str], int]:
    outputs: List[str] = []
    cur_bs = batch_size
    idx = 0
    while idx < len(prompts):
        sub_prompts = prompts[idx : idx + cur_bs]
        try:
            enc = tok(sub_prompts, return_tensors="pt", padding=True, truncation=True, max_length=768).to(device)
            plen = enc["input_ids"].shape[1]
            with torch.inference_mode():
                gen_ids = model.generate(
                    **enc, max_new_tokens=max_new_tokens, do_sample=True,
                    temperature=temperature, top_p=0.90, repetition_penalty=1.08,
                    pad_token_id=tok.pad_token_id, use_cache=True,
                )
            for b_i in range(len(sub_prompts)):
                outputs.append(tok.decode(gen_ids[b_i, plen:], skip_special_tokens=True))
            idx += len(sub_prompts)
        except RuntimeError as err:
            s_err = str(err).lower()
            if ("out of memory" in s_err or isinstance(err, torch.cuda.OutOfMemoryError)) and cur_bs > 1:
                gc.collect()
                torch.cuda.empty_cache()
                cur_bs = max(1, cur_bs // 2)
                print(f"    [!] OOM -> bs={cur_bs}", flush=True)
                continue
            if "probability" in s_err or "inf" in s_err or "nan" in s_err:
                gc.collect()
                torch.cuda.empty_cache()
                enc = tok(sub_prompts, return_tensors="pt", padding=True, truncation=True, max_length=768).to(device)
                plen = enc["input_ids"].shape[1]
                with torch.inference_mode():
                    gen_ids = model.generate(**enc, max_new_tokens=max_new_tokens, do_sample=False, pad_token_id=tok.pad_token_id, use_cache=True)
                for b_i in range(len(sub_prompts)):
                    outputs.append(tok.decode(gen_ids[b_i, plen:], skip_special_tokens=True))
                idx += len(sub_prompts)
                continue
            raise
    return outputs, cur_bs


def load_lm(spec: Dict[str, Any], device: str, dtype: torch.dtype) -> Tuple[Any, Any]:
    from transformers import AutoModelForCausalLM, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(spec["model_name"])
    tok.padding_side = "left"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(spec["model_name"], torch_dtype=dtype, low_cpu_mem_usage=True).to(device)
    model.eval()
    return model, tok


def unload_lm(model: Any, tok: Any, tag: str) -> None:
    del model
    del tok
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    print(f"[v] Freed VRAM after [{tag}]", flush=True)


def run_slot(spec: Dict[str, Any], tasks: List[Dict[str, Any]], probe_texts: List[str], device: str, dtype: torch.dtype, ckpt_path: Path) -> List[Dict[str, Any]]:
    active_spec = spec
    model, tok = None, None
    try:
        model, tok = load_lm(active_spec, device, dtype)
        p_prompts = [format_chat_prompt(tok, *build_vi_prompt(t, "rewrite_human", i, 0)) for i, t in enumerate(probe_texts)]
        p_outs, _ = run_batch(model, tok, p_prompts, device, 220, 0.72, len(p_prompts))
        p_clean = [clean_llm_output(o) for o in p_outs]
        ok_n = sum(is_valid_vi_generation(c, s)[0] for c, s in zip(p_clean, probe_texts))
        print(f"[Probe {active_spec['key']}] ok={ok_n}/{len(probe_texts)} | ex={p_clean[0][:100]!r}", flush=True)
        if ok_n < 2:
            unload_lm(model, tok, f"{active_spec['key']}_rejected")
            active_spec = FAST_FALLBACK
            model, tok = load_lm(active_spec, device, dtype)
    except Exception as exc:
        print(f"[!] Load/probe error {active_spec['key']}: {exc} -> fallback {FAST_FALLBACK['key']}", flush=True)
        if model is not None or tok is not None:
            unload_lm(model, tok, f"{active_spec['key']}_err")
        active_spec = FAST_FALLBACK
        model, tok = load_lm(active_spec, device, dtype)

    fam_key = active_spec["key"]
    cur_bs = int(active_spec["batch_size"])
    print(f"\n[*] Generating [{fam_key}] ({active_spec['model_name']}): {len(tasks)} tasks (bs={cur_bs})...", flush=True)
    t0 = time.time()
    try:
        order = sorted(range(len(tasks)), key=lambda i: len(tasks[i]["orig_text"]))
        proc, last_ck, start = 0, 0, 0
        while start < len(tasks):
            b_idx = order[start : start + cur_bs]
            prompts = [format_chat_prompt(tok, *build_vi_prompt(tasks[i]["orig_text"], tasks[i]["mode"], tasks[i]["style_idx"], 0)) for i in b_idx]
            outs, cur_bs = run_batch(model, tok, prompts, device, 260, 0.75, cur_bs)
            for i, o in zip(b_idx, outs):
                cl = clean_llm_output(o)
                ok, _ = is_valid_vi_generation(cl, tasks[i]["orig_text"])
                tasks[i]["generated_text"] = cl
                tasks[i]["gen_ok"] = ok
                tasks[i]["llm_key"] = fam_key
                tasks[i]["llm_model"] = active_spec["model_name"]
            start += len(b_idx)
            proc += len(b_idx)
            if proc - last_ck >= CHECKPOINT_EVERY or proc == len(tasks):
                ok_cnt = sum(1 for t in tasks if t.get("gen_ok"))
                pd.DataFrame(tasks).to_csv(ckpt_path, index=False, encoding="utf-8-sig")
                last_ck = proc
                print(f"    [{fam_key}] {proc}/{len(tasks)} | ok={ok_cnt} | bs={cur_bs} | {time.time()-t0:.1f}s", flush=True)

        failed = [i for i, t in enumerate(tasks) if not t.get("gen_ok")]
        if failed:
            print(f"    [{fam_key} Retry] {len(failed)} failed...", flush=True)
            for s_i in range(0, len(failed), cur_bs):
                b_idx = failed[s_i : s_i + cur_bs]
                prompts = [format_chat_prompt(tok, *build_vi_prompt(tasks[i]["orig_text"], tasks[i]["mode"], tasks[i]["style_idx"], 1)) for i in b_idx]
                outs, cur_bs = run_batch(model, tok, prompts, device, 300, 0.65, cur_bs)
                for i, o in zip(b_idx, outs):
                    cl = clean_llm_output(o)
                    ok, _ = is_valid_vi_generation(cl, tasks[i]["orig_text"])
                    if ok or len(cl.split()) > len(tasks[i].get("generated_text", "").split()):
                        tasks[i]["generated_text"] = cl
                    tasks[i]["gen_ok"] = ok
            pd.DataFrame(tasks).to_csv(ckpt_path, index=False, encoding="utf-8-sig")
    finally:
        unload_lm(model, tok, fam_key)
    print(f"[v] Done [{fam_key}] in {time.time()-t0:.1f}s", flush=True)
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

    tr_hum = select_by_genre_quotas(train_df, 0, TRAIN_HUMAN_QUOTAS, seed=SEED)
    tr_ai = select_stratified(train_df, 1, 600, seed=SEED + 100, boost_genre="AI_VanHoc_Truyen")
    va_hum = select_stratified(val_df, 0, 600, seed=SEED + 200)
    va_ai = select_stratified(val_df, 1, 150, seed=SEED + 300, boost_genre="AI_VanHoc_Truyen")

    def _to_tasks(df_part: pd.DataFrame, split_name: str, mode: str) -> List[Dict[str, Any]]:
        shuf = df_part.sample(frac=1.0, random_state=SEED).sort_values("genre", kind="mergesort")
        return [
            {
                "split": split_name, "mode": mode, "genre": str(r["genre"]),
                "orig_source": str(r.get("source", "")), "orig_text": str(r["text"]),
                "style_idx": idx % len(REWRITE_STYLES_VI),
                "style_name": REWRITE_STYLES_VI[idx % len(REWRITE_STYLES_VI)][0] if mode != "paraphrase_ai" else "paraphrase",
            }
            for idx, (_, r) in enumerate(shuf.iterrows())
        ]

    all_tasks = (
        _to_tasks(tr_hum, "train", "paired_human_rewrite")
        + _to_tasks(tr_ai, "train", "paraphrase_ai")
        + _to_tasks(va_hum, "val", "paired_human_rewrite")
        + _to_tasks(va_ai, "val", "paraphrase_ai")
    )
    buckets: List[List[Dict[str, Any]]] = [[], [], []]
    for i, t in enumerate(all_tasks):
        buckets[i % 3].append(t)

    probe_texts = [
        str(train_df[(train_df["label"] == 0) & (train_df["genre"] == "BaoChi_TruyenThong")].iloc[0]["text"]),
        str(train_df[(train_df["label"] == 0) & (train_df["genre"] == "HocThuat_BachKhoa")].iloc[0]["text"]),
        str(train_df[(train_df["label"] == 0) & (train_df["genre"] == "VanTho_TruyenThong")].iloc[0]["text"]),
    ]

    completed: List[Dict[str, Any]] = []
    for s_idx, spec in enumerate(MODEL_SLOTS):
        completed.extend(run_slot(spec, buckets[s_idx], probe_texts, device, dtype, OUTPUT_DIR / f"ckpt_fast_{s_idx}_{spec['key']}.csv"))

    out_tr, out_va = [], []
    for it in completed:
        if not it.get("gen_ok"):
            continue
        txt = str(it.get("generated_text", "")).strip()
        if sha256_norm(txt) in test_hashes:
            continue
        rec = {
            "text": txt, "label": 1, "genre": it["genre"],
            "source": f"cf_{it['llm_key']}_{it['style_name']}|{it['orig_source']}",
            "word_count": len(txt.split()), "sample_weight": 1.0, "aug_type": it["mode"],
        }
        (out_tr if it["split"] == "train" else out_va).append(rec)

    df_tr = pd.DataFrame(out_tr)
    df_va = pd.DataFrame(out_va)
    for d in (df_tr, df_va):
        if len(d):
            assert len({sha256_norm(t) for t in d["text"]} & test_hashes) == 0

    df_tr.to_csv(OUTPUT_DIR / "vi_v42_extra_train.csv", index=False, encoding="utf-8-sig")
    df_va.to_csv(OUTPUT_DIR / "vi_v42_extra_val.csv", index=False, encoding="utf-8-sig")

    summary = {
        "total_requested": len(all_tasks),
        "train_ok": int(len(df_tr)),
        "val_ok": int(len(df_va)),
        "test_sha256_overlap": 0,
        "elapsed_sec": round(time.time() - t0, 1),
        "train_family_counts": df_tr["source"].str.extract(r"^(cf_[^_]+)")[0].value_counts().to_dict() if len(df_tr) else {},
        "val_family_counts": df_va["source"].str.extract(r"^(cf_[^_]+)")[0].value_counts().to_dict() if len(df_va) else {},
    }
    with open(OUTPUT_DIR / "vi_v42_gen_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"[v] COMPLETE v42-fast in {summary['elapsed_sec']}s | Train={summary['train_ok']} | Val={summary['val_ok']}", flush=True)
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
