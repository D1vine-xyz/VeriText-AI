"""
Kaggle Tesla T4 Job (v4.3 Fluent-1): Sinh dữ liệu đối chứng Tiếng Việt học thuật/chuẩn mực
bằng Meta Llama-3.1-8B-Instruct (4-bit NF4 — ungated, 100% NGOÀI họ Hold-Out Qwen/Phi).

Tuân thủ tuyệt đối `.agents/rules/ml-unseen-gate.md`:
  - CẤM tuyệt đối Qwen/* và Phi-* (chỉ dùng Meta Llama-3.1-8B-Instruct).
  - Tập trung 96% vào 7 thể loại trang trọng/học thuật đang bị FN cao trên Unseen Fluent LLM:
    HocThuat_BachKhoa, CongNghe_KhoaHoc, BaoChi_TruyenThong, Sach_TriThuc,
    GiaoDuc_HocThuat, PhapLuat_ChinhThong, VanHoc_KinhDien.
  - Chỉ đọc `vietnamese_v3_train.csv` & `vietnamese_v3_val.csv`; kiểm định 0% trùng SHA-256 với Test.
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
SEED = 4301
CHECKPOINT_EVERY = 150
MAX_RETRIES = 2

MODEL_KEY = "llama31_8b"
MODEL_NAME = "unsloth/Meta-Llama-3.1-8B-Instruct-bnb-4bit"
ATTN_IMPL = "sdpa"
INIT_BATCH_SIZE = 12

TRAIN_QUOTAS: Dict[str, int] = {
    "HocThuat_BachKhoa": 300,
    "CongNghe_KhoaHoc": 260,
    "BaoChi_TruyenThong": 220,
    "Sach_TriThuc": 200,
    "GiaoDuc_HocThuat": 160,
    "PhapLuat_ChinhThong": 140,
    "VanHoc_KinhDien": 70,
    "CNTT_KyThuat_ThucTe": 20,
    "HocThuat_Web_Pre2020": 20,
    "Blog_TuThuat_Ngoi1": 10,
}  # Total = 1,400

VAL_QUOTAS: Dict[str, int] = {
    "HocThuat_BachKhoa": 65,
    "CongNghe_KhoaHoc": 55,
    "BaoChi_TruyenThong": 45,
    "Sach_TriThuc": 45,
    "GiaoDuc_HocThuat": 35,
    "PhapLuat_ChinhThong": 30,
    "VanHoc_KinhDien": 15,
    "CNTT_KyThuat_ThucTe": 5,
    "HocThuat_Web_Pre2020": 5,
}  # Total = 300

REWRITE_STYLES_FORMAL: List[Tuple[str, str]] = [
    (
        "encyclopedic_neutral",
        "Hãy viết lại đoạn văn sau theo văn phong bách khoa trung lập, khách quan, giữ nguyên toàn bộ thông tin, tên riêng và thuật ngữ chuyên môn nhưng diễn đạt bằng cấu trúc câu hoàn toàn mới.",
    ),
    (
        "formal_knowledge",
        "Hãy biên tập và diễn đạt lại đoạn văn sau như một đoạn trích sách tri thức/giáo trình chuẩn mực bằng tiếng Việt mượt mà, tự nhiên, không thêm lời bình luận hay mở bài thừa.",
    ),
    (
        "objective_press",
        "Hãy viết lại đoạn văn sau theo phong cách báo chí chính thống ngắn gọn, súc tích, tránh các từ nối sáo rỗng như 'Tóm lại', 'Trong bối cảnh hiện nay', 'Nhìn chung'.",
    ),
    (
        "faithful_paraphrase",
        "Hãy diễn đạt lại từng câu ý của đoạn văn sau bằng từ đồng nghĩa và cách sắp xếp vế câu mới sao cho giữ đúng 100% nội dung gốc và độ dài tương đương.",
    ),
    (
        "scholarly_plain",
        "Hãy viết lại đoạn văn sau bằng tiếng Việt học thuật rõ ràng, mạch lạc, không dùng dấu đầu dòng hay tiêu đề phụ, chỉ xuất ra đúng một đoạn văn liền mạch.",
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
    return (sum(1 for ch in s if ch in VI_DIACRITIC_CHARS) / len(s)) if s else 0.0


def is_valid_vi(cleaned: str, orig_text: str) -> Tuple[bool, str]:
    words = cleaned.split()
    if len(words) < 18:
        return False, f"too_short({len(words)})"
    if sum(1 for ch in cleaned if "\u4e00" <= ch <= "\u9fff") > 4:
        return False, "cjk_leak"
    ratio = vi_diacritic_ratio(cleaned)
    if ratio < 0.020:
        return False, f"low_diacritics({ratio:.4f})"
    clipped_orig = " ".join((orig_text or "").split()[:220]).strip().lower()
    if cleaned.strip().lower() == clipped_orig:
        return False, "verbatim"
    return True, "ok"


def select_by_quotas(df: pd.DataFrame, quotas: Dict[str, int], seed: int) -> pd.DataFrame:
    sub = df[df["label"] == 0].copy()
    parts = []
    for i, (g, q) in enumerate(quotas.items()):
        gdf = sub[sub["genre"] == g]
        if len(gdf) == 0:
            continue
        take = min(q, len(gdf))
        parts.append(gdf.sample(n=take, random_state=seed + i))
    return pd.concat(parts, axis=0).reset_index(drop=True)


def build_prompt(text: str, style_idx: int, retry: int = 0) -> Tuple[str, str]:
    clipped = " ".join((text or "").split()[:220])
    wt = max(40, len(clipped.split()))
    sys_p = (
        "Bạn là biên tập viên tiếng Việt chuyên nghiệp. "
        "Chỉ xuất ra đúng MỘT đoạn văn tiếng Việt có dấu đã viết lại, tuyệt đối không giải thích hay mở đầu."
    )
    if retry >= 1:
        sys_p += " BẮT BUỘC viết 100% tiếng Việt có dấu chuẩn, dài tối thiểu 45 từ, không dùng tiếng Anh."
    _, style_desc = REWRITE_STYLES_FORMAL[style_idx % len(REWRITE_STYLES_FORMAL)]
    usr_p = f"{style_desc} Giữ độ dài khoảng {wt} từ.\n\nĐoạn văn gốc:\n{clipped}"
    return sys_p, usr_p


def format_chat(tok: Any, sys_p: str, usr_p: str) -> str:
    try:
        return tok.apply_chat_template(
            [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}],
            tokenize=False,
            add_generation_prompt=True,
        )
    except Exception:
        return tok.apply_chat_template(
            [{"role": "user", "content": f"{sys_p}\n\n{usr_p}"}],
            tokenize=False,
            add_generation_prompt=True,
        )


def run_batch(model: Any, tok: Any, prompts: List[str], max_new: int, temp: float, bs: int) -> Tuple[List[str], int]:
    outs: List[str] = []
    cur_bs = bs
    idx = 0
    while idx < len(prompts):
        sub = prompts[idx : idx + cur_bs]
        try:
            enc = tok(sub, return_tensors="pt", padding=True, truncation=True, max_length=1024).to(model.device)
            plen = enc["input_ids"].shape[1]
            with torch.inference_mode():
                gen = model.generate(
                    **enc,
                    max_new_tokens=max_new,
                    do_sample=True,
                    temperature=temp,
                    top_p=0.90,
                    repetition_penalty=1.06,
                    pad_token_id=tok.pad_token_id,
                    use_cache=True,
                )
            for b_i in range(len(sub)):
                outs.append(tok.decode(gen[b_i, plen:], skip_special_tokens=True))
            idx += len(sub)
        except RuntimeError as err:
            es = str(err).lower()
            if ("out of memory" in es or isinstance(err, torch.cuda.OutOfMemoryError)) and cur_bs > 1:
                gc.collect()
                torch.cuda.empty_cache()
                cur_bs = max(1, cur_bs // 2)
                print(f"  [!] OOM -> batch_size={cur_bs}", flush=True)
                continue
            raise
    return outs, cur_bs


def main() -> None:
    low = MODEL_NAME.lower()
    assert "qwen" not in low and "phi" not in low, f"FORBIDDEN MODEL: {MODEL_NAME}"

    print("=" * 78, flush=True)
    print(f"  VERITEXT AI v4.3 FLUENT-8B/9B GEN — [{MODEL_KEY}] ({MODEL_NAME})", flush=True)
    print("=" * 78, flush=True)
    if torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        print(f"[*] GPU: {props.name} ({props.total_memory / (1024**3):.2f} GB)", flush=True)

    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q", "-U", "bitsandbytes", "accelerate", "transformers"],
        check=True,
    )

    if os.path.exists(CLONE_DIR):
        shutil.rmtree(CLONE_DIR, ignore_errors=True)
    subprocess.run(["git", "clone", "--depth", "1", REPO_URL, CLONE_DIR], check=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    data_dir = Path(CLONE_DIR) / "backend" / "data"
    df_train = pd.read_csv(data_dir / "vietnamese_v3_train.csv")
    df_val = pd.read_csv(data_dir / "vietnamese_v3_val.csv")
    df_test = pd.read_csv(data_dir / "vietnamese_v3_test.csv")
    test_hashes: Set[str] = set(df_test["text"].fillna("").astype(str).map(sha256_norm))

    sel_train = select_by_quotas(df_train, TRAIN_QUOTAS, SEED)
    sel_val = select_by_quotas(df_val, VAL_QUOTAS, SEED + 500)
    print(f"[*] Selected: Train={len(sel_train)} | Val={len(sel_val)} | Total={len(sel_train)+len(sel_val)}", flush=True)

    tasks: List[Dict[str, Any]] = []
    for split_name, df_sub in [("train", sel_train), ("val", sel_val)]:
        for i, row in df_sub.iterrows():
            style_name, _ = REWRITE_STYLES_FORMAL[i % len(REWRITE_STYLES_FORMAL)]
            tasks.append({
                "split": split_name,
                "orig_text": str(row["text"]),
                "genre": str(row["genre"]),
                "orig_source": str(row.get("source", "")),
                "style_idx": i,
                "style_name": style_name,
                "gen_text": "",
                "valid": False,
                "reason": "",
            })

    from transformers import AutoModelForCausalLM, AutoTokenizer

    t_load = time.time()
    tok = AutoTokenizer.from_pretrained(MODEL_NAME)
    tok.padding_side = "left"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    try:
        model = AutoModelForCausalLM.from_pretrained(
            MODEL_NAME,
            device_map="auto",
            attn_implementation=ATTN_IMPL,
            low_cpu_mem_usage=True,
        )
    except Exception:
        model = AutoModelForCausalLM.from_pretrained(
            MODEL_NAME,
            device_map="auto",
            low_cpu_mem_usage=True,
        )
    model.eval()
    print(f"[v] Loaded {MODEL_NAME} in {time.time()-t_load:.1f}s", flush=True)

    order = sorted(range(len(tasks)), key=lambda i: len(tasks[i]["orig_text"]))
    cur_bs = INIT_BATCH_SIZE
    ckpt_path = OUTPUT_DIR / f"ckpt_{MODEL_KEY}.csv"
    t0 = time.time()
    pos = 0
    done = 0
    last_ckpt = 0

    while pos < len(order):
        b_idx = order[pos : pos + cur_bs]
        prompts = [format_chat(tok, *build_prompt(tasks[i]["orig_text"], tasks[i]["style_idx"], 0)) for i in b_idx]
        raw_outs, cur_bs = run_batch(model, tok, prompts, max_new=300, temp=0.72, bs=cur_bs)
        for ti, ro in zip(b_idx, raw_outs):
            cl = clean_llm_output(ro)
            ok, rsn = is_valid_vi(cl, tasks[ti]["orig_text"])
            tasks[ti]["gen_text"] = cl
            tasks[ti]["valid"] = ok
            tasks[ti]["reason"] = rsn
        pos += len(b_idx)
        done += len(b_idx)
        if done - last_ckpt >= CHECKPOINT_EVERY or pos >= len(order):
            n_ok = sum(1 for t in tasks if t["valid"])
            el = time.time() - t0
            rate = done / max(el, 1e-6)
            eta = (len(order) - done) / max(rate, 1e-6) / 60.0
            print(f"  [{MODEL_KEY}] {done}/{len(order)} | ok={n_ok} | {rate:.2f} samp/s | ETA={eta:.1f}m", flush=True)
            pd.DataFrame([t for t in tasks if t["valid"]]).to_csv(ckpt_path, index=False, encoding="utf-8")
            last_ckpt = done

    # Retry failed samples
    for attempt in range(1, MAX_RETRIES + 1):
        failed = [i for i, t in enumerate(tasks) if not t["valid"]]
        if not failed:
            break
        print(f"[*] Retry #{attempt}: {len(failed)} mẫu...", flush=True)
        for p in range(0, len(failed), cur_bs):
            b_idx = failed[p : p + cur_bs]
            prompts = [format_chat(tok, *build_prompt(tasks[i]["orig_text"], tasks[i]["style_idx"] + attempt, attempt)) for i in b_idx]
            raw_outs, cur_bs = run_batch(model, tok, prompts, max_new=320, temp=0.60, bs=cur_bs)
            for ti, ro in zip(b_idx, raw_outs):
                cl = clean_llm_output(ro)
                ok, rsn = is_valid_vi(cl, tasks[ti]["orig_text"])
                if ok:
                    tasks[ti]["gen_text"] = cl
                    tasks[ti]["valid"] = True
                    tasks[ti]["reason"] = f"ok_retry{attempt}"

    # Export clean train & val CSVs with 0% Test SHA-256 leakage guarantee
    rows_train, rows_val = [], []
    leak_dropped = 0
    for t in tasks:
        if not t["valid"]:
            continue
        if sha256_norm(t["gen_text"]) in test_hashes:
            leak_dropped += 1
            continue
        rec = {
            "text": t["gen_text"],
            "label": 1,
            "genre": t["genre"],
            "source": f"cf_{MODEL_KEY}_{t['style_name']}",
            "aug_type": "human_to_ai_rewrite_fluent8b",
            "aug_model": MODEL_NAME,
            "orig_source": t["orig_source"],
        }
        if t["split"] == "train":
            rows_train.append(rec)
        else:
            rows_val.append(rec)

    df_tr_out = pd.DataFrame(rows_train)
    df_va_out = pd.DataFrame(rows_val)
    df_tr_out.to_csv(OUTPUT_DIR / f"vi_v43_{MODEL_KEY}_train.csv", index=False, encoding="utf-8")
    df_va_out.to_csv(OUTPUT_DIR / f"vi_v43_{MODEL_KEY}_val.csv", index=False, encoding="utf-8")
    summary = {
        "model_key": MODEL_KEY,
        "model_name": MODEL_NAME,
        "total_requested": len(tasks),
        "train_valid": len(df_tr_out),
        "val_valid": len(df_va_out),
        "leak_dropped": leak_dropped,
        "elapsed_min": round((time.time() - t0) / 60.0, 2),
        "genre_counts_train": df_tr_out["genre"].value_counts().to_dict() if len(df_tr_out) else {},
    }
    (OUTPUT_DIR / f"vi_v43_{MODEL_KEY}_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("[v] SUMMARY:", json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
