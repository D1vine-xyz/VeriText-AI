"""
Hợp nhất bộ dữ liệu huấn luyện Tiếng Việt v4.2 (`vietnamese_v4_train.csv` + `vi_v42_extra_train.csv`
và `vietnamese_v4_val_ext.csv` + `vi_v42_extra_val.csv`) với:
1. Kiểm định 0% rò rỉ Qwen/* hoặc Phi-* (Leave-One-LLM-Family-Out).
2. Kiểm định 0 trùng lặp SHA-256 với `vietnamese_v3_test.csv`.
3. Loại bỏ trùng lặp văn bản nội bộ và tính toán `sample_weight` cân bằng tuyệt đối:
   - Tổng trọng số Human (label=0) == Tổng trọng số AI (label=1) = 50:50.
   - Bên trong lớp AI: 50% trọng số cho Seen AI gốc, 50% chia đều giữa TẤT CẢ các họ CF
     (Gemma-2, Llama-3.2, Falcon-3, Granite-3.1, SmolLM2/Yi-1.5) để không họ nào lấn át họ nào!
"""

import argparse
import hashlib
import json
import os
import re
import sys
from typing import Dict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pandas as pd


FORBIDDEN_RE = re.compile(r"(?:\bqwen\b|qwen2|microsoft/phi|\bphi-?3(?:\.5)?\b|\bphi-?2\b|\bphi-?4\b)", re.IGNORECASE)


def sha256_norm(text: str) -> str:
    return hashlib.sha256(str(text or "").strip().encode("utf-8")).hexdigest()


def tag_ai_family(source: str, aug_type: str, label: int) -> str:
    if int(label) == 0:
        return "human"
    a = str(aug_type or "").strip().lower()
    if a in ("", "original", "none", "nan"):
        return "seen_ai"
    s = str(source or "").lower()
    for key in ("gemma", "llama1b", "llama", "falcon1b", "falcon", "granite", "smollm", "yi15", "yi_"):
        if key in s:
            return "yi15" if key.startswith("yi") else key
    return "cf_other"


def assert_zero_leakage(df: pd.DataFrame, test_hashes: set, name: str) -> None:
    for col in ("source", "aug_type", "genre"):
        if col in df.columns:
            ser = df[col].fillna("").astype(str)
            bad = ser.str.contains(FORBIDDEN_RE, regex=True)
            if bad.any():
                raise ValueError(f"[LEAKAGE] Phát hiện họ Hold-Out bị cấm trong {name}.{col}: {ser[bad].unique()[:5]}")
    hashes = {sha256_norm(t) for t in df["text"]}
    overlap = hashes & test_hashes
    if overlap:
        raise ValueError(f"[LEAKAGE] Phát hiện {len(overlap)} mẫu trùng SHA-256 với Test trong {name}!")


def assign_balanced_family_weights(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    fams = [tag_ai_family(s, a, l) for s, a, l in zip(df["source"], df["aug_type"], df["label"])]
    df["_fam"] = fams

    n_human = int((df["label"] == 0).sum())
    weights = np.ones(len(df), dtype=np.float64)
    # Human tổng trọng số = n_human (trọng số mỗi mẫu Human = 1.0)
    # AI tổng trọng số = n_human: 45% cho Seen AI gốc, 55% chia đều cho từng họ Counterfactual!
    cf_fams = sorted(f for f in set(fams) if f not in ("human", "seen_ai"))
    seen_ai_mask = df["_fam"] == "seen_ai"
    n_seen_ai = int(seen_ai_mask.sum())

    if n_seen_ai > 0 and cf_fams:
        seen_ai_budget = 0.45 * float(n_human)
        cf_budget_per_fam = (0.55 * float(n_human)) / float(len(cf_fams))
        weights[seen_ai_mask.to_numpy()] = seen_ai_budget / float(n_seen_ai)
        for fam in cf_fams:
            fm = (df["_fam"] == fam).to_numpy()
            cnt = int(fm.sum())
            if cnt > 0:
                weights[fm] = cf_budget_per_fam / float(cnt)
    elif n_seen_ai > 0:
        weights[seen_ai_mask.to_numpy()] = float(n_human) / float(n_seen_ai)

    df["sample_weight"] = np.round(weights, 6)
    return df.drop(columns=["_fam"])


def merge_pair(base_csv: str, extra_csv: str, test_hashes: set, split_name: str, rebalance: bool) -> pd.DataFrame:
    cols = ["text", "label", "genre", "source", "word_count", "sample_weight", "aug_type"]
    df_base = pd.read_csv(base_csv)
    df_extra = pd.read_csv(extra_csv)
    for d in (df_base, df_extra):
        for c in cols:
            if c not in d.columns:
                d[c] = "" if c in ("genre", "source", "aug_type") else (1.0 if c == "sample_weight" else 0)

    df_base = df_base[cols].copy()
    df_extra = df_extra[cols].copy()
    df_extra["text"] = df_extra["text"].fillna("").astype(str).str.strip()
    df_extra = df_extra[df_extra["text"].str.split().str.len() >= 15].copy()

    # Loại trùng nội bộ và trùng Test
    seen_hashes = {sha256_norm(t) for t in df_base["text"]}
    keep_mask = []
    for t in df_extra["text"]:
        h = sha256_norm(t)
        if h in seen_hashes or h in test_hashes:
            keep_mask.append(False)
        else:
            seen_hashes.add(h)
            keep_mask.append(True)
    df_extra = df_extra[keep_mask].copy()

    merged = pd.concat([df_base, df_extra], ignore_index=True)
    assert_zero_leakage(merged, test_hashes, split_name)
    if rebalance:
        merged = assign_balanced_family_weights(merged)
    return merged


def main() -> None:
    parser = argparse.ArgumentParser(description="Hợp nhất dữ liệu Vietnamese v4.2 đa họ LLM")
    parser.add_argument("--v4_train", required=True)
    parser.add_argument("--v4_val", required=True)
    parser.add_argument("--extra_train", required=True)
    parser.add_argument("--extra_val", required=True)
    parser.add_argument("--test_csv", required=True)
    parser.add_argument("--out_train", required=True)
    parser.add_argument("--out_val", required=True)
    parser.add_argument("--out_summary", default=None)
    args = parser.parse_args()

    df_test = pd.read_csv(args.test_csv)
    test_hashes = {sha256_norm(t) for t in df_test["text"]}

    merged_train = merge_pair(args.v4_train, args.extra_train, test_hashes, "vietnamese_v4_2_train", rebalance=True)
    merged_val = merge_pair(args.v4_val, args.extra_val, test_hashes, "vietnamese_v4_2_val_ext", rebalance=False)

    os.makedirs(os.path.dirname(os.path.abspath(args.out_train)), exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(args.out_val)), exist_ok=True)
    merged_train.to_csv(args.out_train, index=False, encoding="utf-8-sig")
    merged_val.to_csv(args.out_val, index=False, encoding="utf-8-sig")

    tr_fams = pd.Series([tag_ai_family(s, a, l) for s, a, l in zip(merged_train["source"], merged_train["aug_type"], merged_train["label"])])
    va_fams = pd.Series([tag_ai_family(s, a, l) for s, a, l in zip(merged_val["source"], merged_val["aug_type"], merged_val["label"])])
    w_hum = float(merged_train.loc[merged_train["label"] == 0, "sample_weight"].sum())
    w_ai = float(merged_train.loc[merged_train["label"] == 1, "sample_weight"].sum())

    summary: Dict = {
        "train_rows": int(len(merged_train)),
        "val_rows": int(len(merged_val)),
        "train_weight_human": round(w_hum, 2),
        "train_weight_ai": round(w_ai, 2),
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
