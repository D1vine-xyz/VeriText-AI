"""Kiểm tra nguồn và cách ly dữ liệu VI trước khi train, hiệu chuẩn hoặc stacking."""

import hashlib
from pathlib import Path
import re
import unicodedata
from typing import Optional

import numpy as np
import pandas as pd


# Sailor2-8B được huấn luyện tiếp từ Qwen2.5-7B, kể cả bản Chat.
# https://huggingface.co/sail/Sailor2-8B-Chat#model-summary
FORBIDDEN_HOLDOUT_PATTERN = re.compile(
    r"qwen|sailor[\s_-]*2|(?<![a-z])phi(?=$|[^a-z])", re.IGNORECASE
)
TEXT_COLUMNS = {"text", "orig_text", "original_text", "rewritten_text", "gen_text", "generated_text"}
SEEN_AUG_VALUES = {
    "", "none", "nan", "null", "original", "original_paired_human",
    "orig", "seen", "base", "clean", "raw", "0", "false",
}


def normalize_vi_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def forbidden_holdout_mask(df: pd.DataFrame) -> pd.Series:
    """Kiểm tra mọi metadata, kể cả llm_model và nguồn gốc sau dấu |."""
    mask = pd.Series(False, index=df.index)
    for col in df.columns:
        if str(col).strip().lower() not in TEXT_COLUMNS:
            values = df[col].astype("string").str.normalize("NFKC")
            mask |= values.str.contains(FORBIDDEN_HOLDOUT_PATTERN, na=False).astype(bool)
    return mask


def assert_no_holdout_leakage(df: pd.DataFrame, split_name: str) -> None:
    bad = forbidden_holdout_mask(df)
    if bad.any():
        raise ValueError(
            f"[ANTI-LEAKAGE VIOLATION] {split_name} có {int(bad.sum())} dòng "
            f"chứa nguồn Qwen/Sailor2/Phi, ví dụ chỉ số {df.index[bad][:5].tolist()}."
        )


def get_counterfactual_mask(df: pd.DataFrame) -> np.ndarray:
    if "aug_type" in df:
        values = df["aug_type"].fillna("").astype(str).str.strip().str.lower()
        return (~values.isin(SEEN_AUG_VALUES)).to_numpy(dtype=bool)
    if "is_counterfactual" in df:
        values = df["is_counterfactual"].fillna(0).astype(str).str.strip().str.lower()
        return values.isin({"1", "true", "yes"}).to_numpy(dtype=bool)
    return np.zeros(len(df), dtype=bool)


def text_digests(df: pd.DataFrame) -> set[str]:
    texts = (normalize_vi_text(t) for t in df["text"].dropna())
    return {hashlib.sha256(t.encode("utf-8")).hexdigest() for t in texts if t}


def source_groups(df: pd.DataFrame) -> np.ndarray:
    """Gom bản viết lại với nguồn gốc theo quy ước SHA-256 của bộ sinh."""
    cf_mask = get_counterfactual_mask(df)
    origins = df.get("orig_sha256", pd.Series("", index=df.index)).fillna("").astype(str)
    orig_texts = df.get("orig_text", pd.Series("", index=df.index)).fillna("").astype(str)
    aliases = {}
    groups = []
    for row, (text, origin, original, is_cf) in enumerate(zip(df["text"], origins, orig_texts, cf_mask)):
        key = origin.strip().lower()
        raw = original.strip() if is_cf else str(text).strip()
        if raw:
            raw_key = hashlib.sha256(raw.encode("utf-8")).hexdigest()
            norm_key = hashlib.sha256(normalize_vi_text(raw).encode("utf-8")).hexdigest()
            if key and key not in (raw_key, norm_key):
                raise ValueError(f"orig_sha256 không khớp văn bản gốc ở dòng {row}.")
            aliases[raw_key] = norm_key
            key = norm_key
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            raise ValueError(f"Thiếu orig_sha256 hợp lệ để chia nhóm ở dòng {row}.")
        groups.append(key)
    return np.asarray([aliases.get(key, key) for key in groups])


def assert_split_isolation(
    val: pd.DataFrame,
    test_file: Optional[str],
    train: Optional[pd.DataFrame] = None,
    *,
    data_dir: Optional[Path] = None,
) -> None:
    """Chỉ đọc văn bản Test để đối chiếu SHA-256, không dùng nhãn hay đưa vào mô hình."""
    data_dir = data_dir or Path(__file__).resolve().parent / "data"
    splits = {"VAL": val}
    if train is not None:
        splits["TRAIN"] = train

    used: set[str] = set()
    for name, frame in splits.items():
        assert_no_holdout_leakage(frame, name)
        digests = text_digests(frame)
        if not digests or len(digests) != len(frame):
            raise ValueError(f"[ANTI-LEAKAGE VIOLATION] {name} có văn bản rỗng hoặc trùng sau chuẩn hóa.")
        if "orig_sha256" in frame:
            digests.update(source_groups(frame))
            digests.update(filter(None, frame["orig_sha256"].dropna().astype(str).str.strip().str.lower()))
        if digests & used:
            raise ValueError("[ANTI-LEAKAGE VIOLATION] TRAIN và VAL có văn bản hoặc nguồn gốc trùng nhau.")
        used.update(digests)

    test_paths = {(data_dir / "vietnamese_v3_test.csv").resolve()}
    if test_file:
        test_paths.add(Path(test_file).resolve())
    for path in test_paths:
        if path.is_file():
            texts = pd.read_csv(path, usecols=["text"])
            held_out = text_digests(texts)
            held_out.update(hashlib.sha256(t.strip().encode("utf-8")).hexdigest() for t in texts["text"].dropna())
            if used & held_out:
                raise ValueError(f"[ANTI-LEAKAGE VIOLATION] Trùng tập Test {path.name}.")
    for path in (data_dir / "unseen_holdout").glob("vi_test_holdout_*.csv"):
        texts = pd.read_csv(path, usecols=["orig_text", "rewritten_text"])
        for col in texts:
            if used & text_digests(texts[[col]].rename(columns={col: "text"})):
                raise ValueError(f"[ANTI-LEAKAGE VIOLATION] Trùng {path.name}, cột {col}.")
