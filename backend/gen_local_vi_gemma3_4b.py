"""
Sinh dữ liệu đối chứng Tiếng Việt chuẩn mực/học thuật thế hệ v4.3 bằng Google Gemma-3-4B-it (4-bit NF4)
trực tiếp trên GPU cục bộ (RTX 3050 4 GB VRAM, Ampere BF16).

Tuân thủ tuyệt đối `.agents/rules/ml-unseen-gate.md`:
  - 100% Google Gemma-3 family (`unsloth/gemma-3-4b-it-bnb-4bit`) — CẤM tuyệt đối Qwen/* và Phi-*.
  - Tập trung 100% vào 7 thể loại trang trọng/học thuật đang có FN cao trên Unseen Fluent LLM:
    HocThuat_BachKhoa, CongNghe_KhoaHoc, BaoChi_TruyenThong, Sach_TriThuc,
    GiaoDuc_HocThuat, PhapLuat_ChinhThong, VanHoc_KinhDien.
  - Chỉ lấy nguồn từ `vietnamese_v3_train.csv` và `vietnamese_v3_val.csv`.
  - Kiểm định 0% trùng SHA-256 với `vietnamese_v3_test.csv`.
"""

import gc
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import pandas as pd
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUT_DIR = DATA_DIR / "counterfactual_v4" / "v43_gemma3_4b"

MODEL_KEY = "gemma3_4b"
MODEL_NAME = "unsloth/gemma-3-4b-it-bnb-4bit"
SEED = 4309
INIT_BATCH_SIZE = 4
CHECKPOINT_EVERY = 60
MAX_RETRIES = 3

TRAIN_QUOTAS: Dict[str, int] = {
    "HocThuat_BachKhoa": 270,
    "CongNghe_KhoaHoc": 220,
    "BaoChi_TruyenThong": 190,
    "Sach_TriThuc": 180,
    "GiaoDuc_HocThuat": 130,
    "PhapLuat_ChinhThong": 110,
    "VanHoc_KinhDien": 50,
}  # 1.150 train + 250 validation

VAL_QUOTAS: Dict[str, int] = {
    "HocThuat_BachKhoa": 55,
    "CongNghe_KhoaHoc": 48,
    "BaoChi_TruyenThong": 40,
    "Sach_TriThuc": 37,
    "GiaoDuc_HocThuat": 30,
    "PhapLuat_ChinhThong": 25,
    "VanHoc_KinhDien": 15,
}

REWRITE_STYLES_FORMAL: List[Tuple[str, str]] = [
    (
        "encyclopedic_neutral",
        "Hãy viết lại đoạn văn sau theo văn phong bách khoa trung lập, khách quan, giữ nguyên toàn bộ thông tin, tên riêng và thuật ngữ chuyên môn nhưng đổi hoàn toàn cấu trúc câu.",
    ),
    (
        "formal_knowledge",
        "Hãy biên tập và diễn đạt lại đoạn văn sau như đoạn trích từ sách tri thức hoặc giáo trình đại học bằng tiếng Việt mượt mà, chuẩn mực, không thêm lời bình luận hay mở đầu.",
    ),
    (
        "objective_press",
        "Hãy viết lại đoạn văn sau theo phong cách báo chí chính thống ngắn gọn, súc tích, tránh các cụm sáo rỗng như 'Tóm lại', 'Trong bối cảnh hiện nay', 'Nhìn chung'.",
    ),
    (
        "minimal_edit_paraphrase",
        "Hãy diễn đạt lại từng câu ý của đoạn văn sau bằng từ đồng nghĩa và cách sắp xếp vế câu tự nhiên sao cho giữ sát nội dung, độ dài và sắc thái nguyên bản.",
    ),
    (
        "scholarly_plain",
        "Hãy viết lại đoạn văn sau bằng tiếng Việt học thuật rõ ràng, mạch lạc, không dùng gạch đầu dòng hay tiêu đề phụ, chỉ xuất ra đúng một đoạn văn liền mạch.",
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
    orig = (orig_text or "").casefold().split()
    if cleaned.casefold().split() in (orig, orig[:190]):
        return False, "verbatim"
    return True, "ok"


def select_by_quotas(df: pd.DataFrame, quotas: Dict[str, int], seed: int) -> pd.DataFrame:
    sub = df[df["label"] == 0].copy()
    parts = []
    for i, (g, q) in enumerate(quotas.items()):
        gdf = sub[sub["genre"] == g]
        parts.append(gdf.sample(n=q, random_state=seed + i))
    return pd.concat(parts, axis=0).reset_index(drop=True)


def build_prompt(tok: Any, text: str, style_idx: int, retry: int = 0) -> Tuple[str, int]:
    clipped = " ".join((text or "").split()[:190])
    wc = len(clipped.split())
    wt = max(35, wc)
    _, style_desc = REWRITE_STYLES_FORMAL[style_idx % len(REWRITE_STYLES_FORMAL)]
    extra = " BẮT BUỘC viết 100% tiếng Việt có dấu, dài tối thiểu 40 từ." if retry >= 1 else ""
    usr = (
        f"Bạn là biên tập viên tiếng Việt chuyên nghiệp. Chỉ xuất ra đúng MỘT đoạn văn tiếng Việt có dấu đã viết lại, "
        f"tuyệt đối không giải thích hay thêm mở đầu.{extra}\n"
        f"{style_desc} Giữ độ dài khoảng {wt} từ.\n\nĐoạn văn gốc:\n{clipped}"
    )
    prompt = tok.apply_chat_template([{"role": "user", "content": usr}], tokenize=False, add_generation_prompt=True)
    return prompt, wc


def run_batch(model: Any, tok: Any, prompts: List[str], max_new: int, temp: float, bs: int) -> Tuple[List[str], int]:
    outs: List[str] = []
    cur_bs = bs
    idx = 0
    while idx < len(prompts):
        sub = prompts[idx : idx + cur_bs]
        try:
            enc = tok(sub, return_tensors="pt", padding=True, truncation=True, max_length=640).to("cuda")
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
            del enc, gen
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


def save_progress(tasks, path):
    rows = [t for t in tasks if t["valid"]]
    if rows:
        tmp = path.with_suffix(".csv.tmp")
        pd.DataFrame(rows).to_csv(tmp, index=False, encoding="utf-8-sig")
        os.replace(tmp, path)


def restore_progress(tasks, path, test_hashes):
    if not path.exists():
        return 0
    prev = pd.read_csv(path, keep_default_na=False)
    by_source = {(t["split"], t["orig_text"]): t for t in tasks}
    restored = 0
    for row in prev.to_dict("records"):
        t = by_source.get((row["split"], row["orig_text"]))
        if t is None or t["valid"] or row["genre"] != t["genre"]:
            raise ValueError("Checkpoint không khớp nguồn hoặc trùng lặp")
        text = row["gen_text"].strip()
        if (str(row["valid"]).lower() == "true"
                and is_valid_vi(text, t["orig_text"])[0]
                and sha256_norm(text) not in test_hashes):
            t.update(gen_text=text, valid=True, reason="resumed",
                     style_idx=int(row["style_idx"]), style_name=row["style_name"])
            restored += 1
    return restored


def main() -> None:
    low = MODEL_NAME.lower()
    assert "qwen" not in low and "phi" not in low, f"FORBIDDEN MODEL: {MODEL_NAME}"
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 80, flush=True)
    print(f"  VERITEXT AI v4.3 LOCAL 4-BIT GEN — [{MODEL_KEY}] ({MODEL_NAME})", flush=True)
    print("=" * 80, flush=True)

    df_train = pd.read_csv(DATA_DIR / "vietnamese_v3_train.csv")
    df_val = pd.read_csv(DATA_DIR / "vietnamese_v3_val.csv")
    df_test = pd.read_csv(DATA_DIR / "vietnamese_v3_test.csv")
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

    sources = {sha256_norm(t["orig_text"]) for t in tasks}
    if len(sources) != len(tasks) or sources & test_hashes:
        raise ValueError("Nguồn trùng giữa các tập dữ liệu")
    ckpt_path = OUT_DIR / f"ckpt_{MODEL_KEY}.csv"
    resumed_cnt = restore_progress(tasks, ckpt_path, test_hashes)
    print(f"[*] Resumed {resumed_cnt}/{len(tasks)} mẫu hợp lệ từ {ckpt_path.name}!", flush=True)
    torch.manual_seed(SEED)
    t_load = time.time()
    tok = AutoTokenizer.from_pretrained(MODEL_NAME)
    tok.padding_side = "left"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_NAME,
        device_map={"": 0},
        dtype=torch.bfloat16,
        low_cpu_mem_usage=True,
    )
    model.eval()
    print(f"[v] Loaded {MODEL_NAME} in {time.time()-t_load:.1f}s | VRAM={torch.cuda.memory_allocated(0)/(1024**3):.2f} GB", flush=True)

    pending_order = sorted([i for i, t in enumerate(tasks) if not t["valid"]], key=lambda i: len(tasks[i]["orig_text"]))
    cur_bs = INIT_BATCH_SIZE
    t0 = time.time()
    pos = 0
    done = 0
    last_ckpt = 0
    batch_num = 0

    while pos < len(pending_order):
        b_idx = pending_order[pos : pos + cur_bs]
        built = [build_prompt(tok, tasks[i]["orig_text"], tasks[i]["style_idx"], 0) for i in b_idx]
        prompts = [b[0] for b in built]
        max_wc = max(b[1] for b in built)
        max_new = min(210, max(100, int(max_wc * 1.75)))
        raw_outs, cur_bs = run_batch(model, tok, prompts, max_new=max_new, temp=0.72, bs=cur_bs)
        for ti, ro in zip(b_idx, raw_outs):
            cl = clean_llm_output(ro)
            ok, rsn = is_valid_vi(cl, tasks[ti]["orig_text"])
            tasks[ti]["gen_text"] = cl
            tasks[ti]["valid"] = ok
            tasks[ti]["reason"] = rsn
        pos += len(b_idx)
        done += len(b_idx)
        batch_num += 1
        if batch_num % 25 == 0:
            torch.cuda.empty_cache()
        if done - last_ckpt >= CHECKPOINT_EVERY or pos >= len(pending_order):
            n_ok = sum(1 for t in tasks if t["valid"])
            el = time.time() - t0
            rate = done / max(el, 1e-6)
            eta = (len(pending_order) - done) / max(rate, 1e-6) / 60.0
            print(f"  [{MODEL_KEY}] {resumed_cnt+done}/{len(tasks)} (new={done}/{len(pending_order)}) | ok={n_ok} | bs={cur_bs} | {rate:.2f} samp/s | ETA={eta:.1f}m", flush=True)
            save_progress(tasks, ckpt_path)
            last_ckpt = done

    # Retry failed
    for attempt in range(1, MAX_RETRIES + 1):
        failed = [i for i, t in enumerate(tasks) if not t["valid"]]
        if not failed:
            break
        print(f"[*] Retry #{attempt}: {len(failed)} mẫu...", flush=True)
        p = 0
        while p < len(failed):
            b_idx = failed[p : p + cur_bs]
            p += len(b_idx)
            built = [build_prompt(tok, tasks[i]["orig_text"], tasks[i]["style_idx"] + attempt, attempt) for i in b_idx]
            prompts = [b[0] for b in built]
            raw_outs, cur_bs = run_batch(model, tok, prompts, max_new=240, temp=0.60, bs=cur_bs)
            for ti, ro in zip(b_idx, raw_outs):
                cl = clean_llm_output(ro)
                ok, rsn = is_valid_vi(cl, tasks[ti]["orig_text"])
                if ok:
                    tasks[ti]["gen_text"] = cl
                    tasks[ti]["valid"] = True
                    tasks[ti]["style_idx"] += attempt
                    tasks[ti]["style_name"] = REWRITE_STYLES_FORMAL[tasks[ti]["style_idx"] % len(REWRITE_STYLES_FORMAL)][0]
                    tasks[ti]["reason"] = f"ok_retry{attempt}"
        save_progress(tasks, ckpt_path)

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
            "orig_sha256": sha256_norm(t["orig_text"]),
            "orig_source": t["orig_source"],
            "aug_model": MODEL_NAME,
            "source": f"cf_{MODEL_KEY}_{t['style_name']}",
            "word_count": len(t["gen_text"].split()),
            "sample_weight": 1.0,
            "aug_type": "human_to_ai_rewrite_gemma3_4b",
        }
        if t["split"] == "train":
            rows_train.append(rec)
        else:
            rows_val.append(rec)

    if len(rows_train) + len(rows_val) != len(tasks):
        raise RuntimeError("Chưa đủ số mẫu hợp lệ, giữ checkpoint để chạy tiếp")
    df_tr_out = pd.DataFrame(rows_train)
    df_va_out = pd.DataFrame(rows_val)
    df_tr_out.to_csv(OUT_DIR / f"vi_v43_{MODEL_KEY}_train.csv", index=False, encoding="utf-8-sig")
    df_va_out.to_csv(OUT_DIR / f"vi_v43_{MODEL_KEY}_val.csv", index=False, encoding="utf-8-sig")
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
    (OUT_DIR / f"vi_v43_{MODEL_KEY}_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("[v] SUMMARY:", json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
