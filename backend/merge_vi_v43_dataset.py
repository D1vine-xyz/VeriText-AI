"""
Hợp nhất bộ dữ liệu huấn luyện Tiếng Việt thế hệ v4.3 (`vietnamese_v4_3_train.csv` & `vietnamese_v4_3_val_ext.csv`):
  - Nguồn cơ sở: `vietnamese_v4_2_train.csv` / `vietnamese_v4_2_val_ext.csv` (Seen + gemma2, llama32, falcon3, granite31, smollm2).
  - Bổ sung nhóm Fluent chuẩn mực mới (v4.3): `gemma3_4b` (và tùy chọn `llama31_8b`, `gemma2_9b`).
  - Bảo đảm 0% rò rỉ Qwen/* hoặc Phi-* và 0 trùng lặp SHA-256 với `vietnamese_v3_test.csv`.
  - Phân bổ `sample_weight` đối xứng theo thể loại (Paired Hard-Genre Weighting `1.45x` cho cả Human lẫn AI
    ở 7 thể loại học thuật/tri thức/báo chí/pháp luật) và cân bằng Fluent vs Accented:
      * Human : AI = 50% : 50%
      * Trong AI: 25% Seen AI | 47% Fluent LLMs (ưu tiên Gemma-3-4B / Llama-3.1-8B) | 28% Accented/Small LLMs.
"""

import argparse
import hashlib
import json
import os
import re
import sys
from typing import Dict, List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pandas as pd

FORBIDDEN_RE = re.compile(
    r"(?:\bqwen\b|qwen2|microsoft/phi|\bphi-?3(?:\.5)?\b|\bphi-?2\b|\bphi-?4\b|\bphi_3\b)",
    re.IGNORECASE,
)

HARD_FORMAL_GENRES = {
    "HocThuat_BachKhoa",
    "CongNghe_KhoaHoc",
    "BaoChi_TruyenThong",
    "Sach_TriThuc",
    "GiaoDuc_HocThuat",
    "PhapLuat_ChinhThong",
    "VanHoc_KinhDien",
}

FLUENT_FAMILIES = {"gemma3_4b", "gemma2_9b", "llama31_8b", "gemma2", "llama32"}
ACCENTED_FAMILIES = {"falcon3", "granite31", "smollm2", "llama1b", "falcon1b", "yi15", "cf_other"}


def sha256_norm(text: str) -> str:
    return hashlib.sha256(str(text or "").strip().encode("utf-8")).hexdigest()


def tag_ai_family(source: str, aug_type: str, label: int) -> str:
    if int(label) == 0:
        return "human"
    a = str(aug_type or "").strip().lower()
    if a in ("", "original", "none", "nan"):
        return "seen_ai"
    s = str(source or "").lower()
    if "gemma3_4b" in s or "gemma3" in s:
        return "gemma3_4b"
    if "gemma2_9b" in s or "gemma9b" in s:
        return "gemma2_9b"
    if "llama31_8b" in s or "llama8b" in s:
        return "llama31_8b"
    if "gemma" in s:
        return "gemma2"
    if "llama1b" in s:
        return "llama1b"
    if "llama" in s:
        return "llama32"
    if "falcon1b" in s:
        return "falcon1b"
    if "falcon" in s:
        return "falcon3"
    if "granite" in s:
        return "granite31"
    if "smollm" in s:
        return "smollm2"
    if "yi15" in s or "yi_" in s:
        return "yi15"
    return "cf_other"


def assert_zero_leakage(df: pd.DataFrame, test_hashes: set, name: str) -> None:
    for col in ("source", "aug_type", "aug_model", "genre"):
        if col in df.columns:
            ser = df[col].fillna("").astype(str)
            bad = ser.str.contains(FORBIDDEN_RE, regex=True)
            if bad.any():
                raise ValueError(f"[LEAKAGE] Phát hiện họ Hold-Out bị cấm trong {name}.{col}: {ser[bad].unique()[:5]}")
    hashes = {sha256_norm(t) for t in df["text"]}
    overlap = hashes & test_hashes
    if overlap:
        raise ValueError(f"[LEAKAGE] Phát hiện {len(overlap)} mẫu trùng SHA-256 với Test trong {name}!")


def assign_v43_weights(df: pd.DataFrame, hard_genre_mult: float = 1.45) -> pd.DataFrame:
    df = df.copy()
    fams = np.array([tag_ai_family(s, a, l) for s, a, l in zip(df["source"], df["aug_type"], df["label"])], dtype=object)
    genres = df["genre"].fillna("").astype(str).to_numpy()
    g_mult = np.where(np.isin(genres, list(HARD_FORMAL_GENRES)), float(hard_genre_mult), 1.0)

    weights = np.ones(len(df), dtype=np.float64)
    hum_mask = df["label"].to_numpy(dtype=int) == 0
    weights[hum_mask] = g_mult[hum_mask]
    total_hum_w = float(weights[hum_mask].sum())

    # Phân bổ tổng trọng số AI = total_hum_w (50:50 chuẩn xác)
    seen_ai_mask = fams == "seen_ai"
    present_fluent = sorted(f for f in set(fams) if f in FLUENT_FAMILIES)
    present_accent = sorted(f for f in set(fams) if f in ACCENTED_FAMILIES)

    seen_budget = 0.25 * total_hum_w
    fluent_budget = 0.47 * total_hum_w
    accent_budget = 0.28 * total_hum_w

    if seen_ai_mask.any():
        raw_s = g_mult[seen_ai_mask]
        weights[seen_ai_mask] = seen_budget * (raw_s / float(raw_s.sum()))

    if present_fluent:
        # Ưu tiên trọng số cao hơn 1.6x cho họ thế hệ mới lớn hơn (gemma3_4b / llama31_8b / gemma2_9b)
        fam_priors = {f: (1.6 if f in ("gemma3_4b", "llama31_8b", "gemma2_9b") else 1.0) for f in present_fluent}
        prior_sum = sum(fam_priors.values())
        for f in present_fluent:
            fm = fams == f
            fbudget = fluent_budget * (fam_priors[f] / prior_sum)
            raw_f = g_mult[fm]
            weights[fm] = fbudget * (raw_f / float(raw_f.sum()))

    if present_accent:
        per_acc = accent_budget / float(len(present_accent))
        for f in present_accent:
            fm = fams == f
            raw_a = g_mult[fm]
            weights[fm] = per_acc * (raw_a / float(raw_a.sum()))

    df["sample_weight"] = np.round(weights, 6)
    return df


def merge_files(base_csv: str, extra_csvs: List[str], test_hashes: set, split_name: str, rebalance: bool) -> pd.DataFrame:
    cols = ["text", "label", "genre", "source", "word_count", "sample_weight", "aug_type"]
    df_base = pd.read_csv(base_csv)
    for c in cols:
        if c not in df_base.columns:
            df_base[c] = "" if c in ("genre", "source", "aug_type") else (1.0 if c == "sample_weight" else 0)
    df_base = df_base[cols].copy()
    seen_hashes = {sha256_norm(t) for t in df_base["text"]}

    parts = [df_base]
    for path in extra_csvs:
        if not path or not os.path.exists(path):
            continue
        df_ex = pd.read_csv(path)
        for c in cols:
            if c not in df_ex.columns:
                df_ex[c] = "" if c in ("genre", "source", "aug_type") else (1.0 if c == "sample_weight" else 0)
        df_ex = df_ex[cols].copy()
        df_ex["text"] = df_ex["text"].fillna("").astype(str).str.strip()
        df_ex = df_ex[df_ex["text"].str.split().str.len() >= 15].copy()
        keep = []
        for t in df_ex["text"]:
            h = sha256_norm(t)
            if h in seen_hashes or h in test_hashes:
                keep.append(False)
            else:
                seen_hashes.add(h)
                keep.append(True)
        parts.append(df_ex[keep].copy())

    merged = pd.concat(parts, ignore_index=True)
    assert_zero_leakage(merged, test_hashes, split_name)
    if rebalance:
        merged = assign_v43_weights(merged, hard_genre_mult=1.45)
    return merged


def main() -> None:
    parser = argparse.ArgumentParser(description="Hợp nhất dữ liệu Vietnamese v4.3 (thêm Gemma-3-4B / 8B Fluent)")
    parser.add_argument("--base_train", required=True)
    parser.add_argument("--base_val", required=True)
    parser.add_argument("--extra_trains", nargs="+", required=True)
    parser.add_argument("--extra_vals", nargs="+", required=True)
    parser.add_argument("--test_csv", required=True)
    parser.add_argument("--out_train", required=True)
    parser.add_argument("--out_val", required=True)
    parser.add_argument("--out_summary", default=None)
    args = parser.parse_args()

    df_test = pd.read_csv(args.test_csv)
    test_hashes = {sha256_norm(t) for t in df_test["text"]}

    merged_train = merge_files(args.base_train, args.extra_trains, test_hashes, "vietnamese_v4_3_train", rebalance=True)
    merged_val = merge_files(args.base_val, args.extra_vals, test_hashes, "vietnamese_v4_3_val_ext", rebalance=False)

    os.makedirs(os.path.dirname(os.path.abspath(args.out_train)), exist_ok=True)
    merged_train.to_csv(args.out_train, index=False, encoding="utf-8-sig")
    merged_val.to_csv(args.out_val, index=False, encoding="utf-8-sig")

    tr_fams = pd.Series([tag_ai_family(s, a, l) for s, a, l in zip(merged_train["source"], merged_train["aug_type"], merged_train["label"])])
    va_fams = pd.Series([tag_ai_family(s, a, l) for s, a, l in zip(merged_val["source"], merged_val["aug_type"], merged_val["label"])])
    w_by_fam = {
        str(f): round(float(merged_train.loc[(tr_fams == f).to_numpy(), "sample_weight"].sum()), 2)
        for f in sorted(tr_fams.unique())
    }
    summary = {
        "train_rows": int(len(merged_train)),
        "val_rows": int(len(merged_val)),
        "train_weight_human": round(float(merged_train.loc[merged_train["label"] == 0, "sample_weight"].sum()), 2),
        "train_weight_ai": round(float(merged_train.loc[merged_train["label"] == 1, "sample_weight"].sum()), 2),
        "train_weight_by_family": w_by_fam,
        "train_families": tr_fams.value_counts().to_dict(),
        "val_families": va_fams.value_counts().to_dict(),
        "test_sha256_overlap": 0,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if args.out_summary:
        with open(args.out_summary, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
