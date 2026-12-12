"""Ghép dữ liệu VI v4.3 trên CPU, chỉ giữ các cặp có nguồn cùng tập.

Tập kiểm định có ưu tiên cao nhất, kế đến validation và cuối cùng train.
Đầu vào tăng cường nhận cả CSV cuối và ckpt_<họ>.csv của bộ sinh v4.3.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import unicodedata

import numpy as np
import pandas as pd

if __package__:
    from . import train_vi_safety as safety
else:
    import train_vi_safety as safety


HARD_FORMAL_GENRES = {
    "HocThuat_BachKhoa", "CongNghe_KhoaHoc", "BaoChi_TruyenThong",
    "Sach_TriThuc", "GiaoDuc_HocThuat", "PhapLuat_ChinhThong", "VanHoc_KinhDien",
}
NEW_MODELS = {
    "gemma3_4b": "unsloth/gemma-3-4b-it-bnb-4bit",
    "gemma2_9b": "unsloth/gemma-2-9b-it-bnb-4bit",
    "llama31_8b": "unsloth/Meta-Llama-3.1-8B-Instruct-bnb-4bit",
}
FLUENT_FAMILIES = {"gemma2", "llama32", *NEW_MODELS}
ACCENTED_FAMILIES = {"falcon3", "granite31", "smollm2", "llama1b", "falcon1b", "yi15"}
FAMILIES = sorted(FLUENT_FAMILIES | ACCENTED_FAMILIES, key=len, reverse=True)
BASE_COLUMNS = ["text", "label", "genre", "source"]
OUTPUT_COLUMNS = BASE_COLUMNS + [
    "word_count", "sample_weight", "aug_type", "orig_sha256", "orig_source", "aug_model",
]
MIN_SHARED_GRAMS = 10
MIN_CONTAINMENT = 0.85
REWRITE_PREAMBLE = re.compile(
    r"^[ \t#>*_\ufeff]*(?:(?:vâng|dạ|chắc chắn rồi)[!,.]\s*)?"
    r"(?:(?:dưới đây|sau đây|đây)\s+là\s+)?"
    r"(?:(?:đoạn văn|văn bản|đoạn trích|nội dung|bài viết|phiên bản|bản)"
    r"(?:\s+(?:đã|sau khi))?(?:\s+được)?\s+"
    r"(?:viết lại|diễn đạt lại|chỉnh sửa|biên tập lại)"
    r"|(?:here(?:'s| is) (?:the )?)?(?:rewritten|paraphrased) (?:text|passage|paragraph))"
    r"[^:：\r\n.!?]{0,100}?(?:[:：][*_]*|\r?\n)\s*",
    re.IGNORECASE,
)


def clean_rewrite_preamble(text: str) -> str:
    """Chỉ bỏ tiêu đề biên tập ở đầu đoạn, giữ nguyên nội dung trích dẫn bên trong."""
    candidate = unicodedata.normalize("NFC", text)
    while match := REWRITE_PREAMBLE.match(candidate):
        candidate = candidate[match.end():].strip()
        text = candidate
    return text


def sha256_norm(text: str) -> str:
    # Giữ đúng quy ước băm của các bộ sinh đã lưu orig_sha256.
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def tag_ai_family(source: str, aug_type: str, label: int) -> str:
    if label == 0:
        return "human"
    if aug_type in safety.SEEN_AUG_VALUES:
        return "seen_ai"
    # Sau dấu | là nguồn gốc ban đầu. Chỉ xét tiền tố của bộ sinh.
    generator = source.partition("|")[0].lower()
    for family in FAMILIES:
        if generator.startswith(f"cf_{family}_") or generator == f"cf_{family}":
            return family
    raise ValueError(f"Không nhận diện được họ sinh đối chứng {generator!r}.")


def family_tags(df: pd.DataFrame) -> pd.Series:
    return pd.Series(
        [tag_ai_family(s, a, y) for s, a, y in zip(df.source, df.aug_type, df.label)],
        index=df.index,
    )


def assign_v43_weights(df: pd.DataFrame, hard_genre_mult: float = 1.45) -> pd.DataFrame:
    """Cân bằng 50:50. Ngân sách AI gồm 25% gốc, 47% fluent và 28% còn lại."""
    if not np.isfinite(hard_genre_mult) or hard_genre_mult <= 0:
        raise ValueError("Hệ số thể loại phải hữu hạn và dương.")
    families = family_tags(df).to_numpy()
    present = set(families)
    if not {"human", "seen_ai"} <= present or not df.label.isin([0, 1]).all():
        raise ValueError("Thiếu một trong hai nhãn gốc hoặc nhãn sai.")
    factors = np.where(df.genre.isin(HARD_FORMAL_GENRES), hard_genre_mult, 1.0)
    weights = factors.copy()
    total_human = weights[families == "human"].sum()
    for group, share in [({"seen_ai"}, 0.25), (FLUENT_FAMILIES, 0.47), (ACCENTED_FAMILIES, 0.28)]:
        priors = {f: 1.6 if f in NEW_MODELS else 1.0 for f in sorted(group & present)}
        if not priors:
            raise ValueError(f"Thiếu toàn bộ nhóm AI có tỷ trọng {share:.0%}.")
        for family, prior in priors.items():
            mask = families == family
            budget = total_human * share * prior / sum(priors.values())
            weights[mask] = factors[mask] * (budget / factors[mask].sum())
    # Chỉ làm tròn ở báo cáo. Làm tròn từng mẫu sẽ làm lệch ngân sách thực.
    if not np.isclose(weights[df.label == 1].sum(), total_human, rtol=1e-12):
        raise ValueError("Mất cân bằng trọng số Human và AI.")
    return df.assign(sample_weight=weights)


class ReferenceIndex:
    """Tìm bản trùng hoặc một đoạn gần như chép nguyên từ tập đã giữ riêng."""

    def __init__(self):
        self.hashes = set()
        self.postings = defaultdict(list)
        self.sizes = []

    @staticmethod
    def _grams(normalized):
        words = re.findall(r"\w+", normalized)
        return {" ".join(g) for g in zip(*(words[i:] for i in range(5)))}

    def add(self, texts):
        for text in texts:
            normalized = safety.normalize_vi_text(text)
            digest = sha256_norm(normalized)
            if not normalized or digest in self.hashes:
                continue
            self.hashes.add(digest)
            grams = self._grams(normalized)
            idx = len(self.sizes)
            self.sizes.append(len(grams))
            for gram in grams:
                self.postings[gram].append(idx)

    def overlap(self, normalized):
        if sha256_norm(normalized) in self.hashes:
            return "exact_overlap"
        grams = self._grams(normalized)
        hits = Counter(i for gram in grams for i in self.postings.get(gram, ()))
        for i, count in hits.items():
            # Đo theo đoạn ngắn để phát hiện cả bản trích/cắt ngắn.
            if count >= MIN_SHARED_GRAMS and count >= MIN_CONTAINMENT * min(len(grams), self.sizes[i]):
                return "near_overlap"
        return None


def read_csv(path, columns):
    df = pd.read_csv(path, keep_default_na=False, dtype=str)
    missing = set(columns) - set(df)
    if missing or df.empty:
        raise ValueError(f"{path} rỗng hoặc thiếu cột {sorted(missing)}.")
    if "label" in columns:
        if not df.label.isin(["0", "1"]).all():
            raise ValueError(f"Nhãn ngoài 0/1 trong {path}.")
        df["label"] = df.label.astype(int)
    return df


def read_holdout(test_csv, holdout_dir):
    test = read_csv(test_csv, ["text"])
    test_hashes = safety.text_digests(test)
    if len(test_hashes) != len(test):
        raise ValueError("Tập Test trống hoặc trùng nội bộ.")
    index = ReferenceIndex()
    index.add(test.text)
    for model in ("qwen25", "phi35"):
        path = holdout_dir / f"vi_test_holdout_{model}.csv"
        hold = read_csv(path, ["orig_text", "rewritten_text"])
        if len(hold) != len(test) or safety.text_digests(hold.rename(columns={"orig_text": "text"})) != test_hashes:
            raise ValueError(f"{path} không bao phủ đúng toàn bộ nguồn Test.")
        index.add(hold.rewritten_text)
    return index


def _add_origin(mapping, split, family, generated, orig_sha):
    key = (split, family, sha256_norm(generated))
    if mapping.setdefault(key, orig_sha) != orig_sha:
        raise ValueError(f"Nhiều nguồn khác nhau cho cùng văn bản {family} trong {split}.")


def _load_v43_checkpoint(path, family, split, mapping):
    df = read_csv(path, ["split", "orig_text", "genre", "orig_source", "style_name", "gen_text", "valid"])
    safety.assert_no_holdout_leakage(df, path.name)
    if not df.split.isin(["train", "val"]).all():
        raise ValueError(f"Sai split trong {path}.")
    valid = df.valid.str.strip().str.casefold().isin(["true", "1"])
    df = df.loc[valid & (df.split == split)].copy()
    for row in df.itertuples():
        _add_origin(mapping, split, family, row.gen_text, sha256_norm(row.orig_text))
    return df.assign(
        text=df.gen_text, label=1, source=f"cf_{family}_" + df.style_name,
        aug_type=f"human_to_ai_rewrite_{family}", aug_model=NEW_MODELS[family],
    )


def _read_extra(path, split, mapping):
    checkpoint = path.stem.removeprefix("ckpt_")
    if checkpoint in NEW_MODELS:
        return _load_v43_checkpoint(path, checkpoint, split, mapping)
    df = read_csv(path, BASE_COLUMNS + ["aug_type"])
    # Kiểm tra cả những cột metadata sẽ không được xuất.
    safety.assert_no_holdout_leakage(df, path.name)
    if not df.label.eq(1).all() or ("split" in df and not df.split.eq(split).all()):
        raise ValueError(f"Sai nhãn hoặc tập trong {path}.")
    families = family_tags(df)
    if not set(families) <= NEW_MODELS.keys():
        raise ValueError(f"Họ sinh không hỗ trợ trong {path}.")
    for family in families.unique():
        rows = df.loc[families == family]
        if "aug_model" in rows and not rows.aug_model.str.lower().eq(NEW_MODELS[family].lower()).all():
            raise ValueError(f"Tên mô hình không khớp nguồn trong {path}.")
        if not {"orig_text", "orig_sha256"} & set(rows):
            _load_v43_checkpoint(path.with_name(f"ckpt_{family}.csv"), family, split, mapping)
    return df


def _recover_gemma2(base, originals, split, checkpoints, mapping):
    """Tái hiện lịch chạy v4 khi Kaggle không xuất ckpt_aug_vi_gemma2.

    Đối chiếu thứ tự gốc, hai checkpoint độc lập và metadata Gemma. Chỉ gán
    nguồn khi duy nhất một ánh xạ khả dĩ, không tìm văn bản giống nhất.
    """
    if __package__:
        from .kaggle_jobs.gen_aug_vi_v4 import run_job as v4
    else:
        from kaggle_jobs.gen_aug_vi_v4 import run_job as v4

    def stratified(label, target, seed):
        # pandas 2 dùng quicksort khi value_counts có nhiều nhóm đồng hạng.
        rows = originals[originals.label == label]
        counts = rows.genre.value_counts(sort=False).sort_values(ascending=False, kind="quicksort")
        exact = counts / len(rows) * target
        quotas = exact.astype(int)
        for genre in (exact - quotas).sort_values(ascending=False, kind="stable").head(target - quotas.sum()).index:
            quotas[genre] += 1
        return v4.select_by_genre_quotas(rows, label, quotas.to_dict(), seed)

    seed = v4.SEED
    if split == "train":
        human = v4.select_by_genre_quotas(originals, 0, v4.TRAIN_HUMAN_QUOTAS, seed)
        ai = stratified(1, 400, seed + 100)
    else:
        seed += 200
        human = stratified(0, 800, seed)
        ai = stratified(1, 150, seed + 100)
    tasks = pd.concat([
        v4.assign_families_by_cycle(human, v4.CYCLE_50_35_15, seed + int(split == "val")),
        v4.assign_families_by_cycle(ai, v4.CYCLE_50_35_15, seed + 101),
    ])

    # v4.2 nối thêm bản ghi cuối v4, không xáo trộn lại. Đảo phép hoán vị v4.
    n = len(originals) + sum(int(ck.gen_ok.sum()) for ck in checkpoints.values())
    observed = base[base.source.str.startswith("cf_gemma2_")]
    ordered = base.iloc[:n + len(observed)]
    if split == "train":
        order = np.random.RandomState(v4.SEED).permutation(len(ordered))
        ordered = ordered.iloc[np.argsort(order)]
    if ordered.text.iloc[:len(originals)].tolist() != originals.text.tolist():
        raise ValueError(f"Không khôi phục được thứ tự gốc v4 ({split}).")
    cursor = len(originals)
    for family in ("falcon3", "llama32"):
        ck = checkpoints[family]
        selected = tasks[tasks.llm_key == family]
        outputs = ck.loc[ck.gen_ok, "generated_text"].str.strip().tolist()
        if (selected.text.tolist() != ck.orig_text.tolist()
                or outputs != ordered.text.iloc[cursor:cursor + len(outputs)].tolist()):
            raise ValueError(f"Thứ tự v4 không khớp checkpoint {family} ({split}).")
        cursor += len(outputs)
    selected = tasks[tasks.llm_key == "gemma2"]
    expected = []
    for row in selected.itertuples():
        style = v4.REWRITE_STYLES_VI[row.style_idx][0] if row.label == 0 else "paraphrase"
        expected.append((row.genre, f"cf_gemma2_{style}|{row.source}"))
    observed = ordered.iloc[cursor:]
    actual = list(zip(observed.genre, observed.source))
    if len(expected) == len(actual) + 1:
        # Một bản sinh lỗi trong v4 cũ. Các vị trí đồng hạng sẽ bị loại.
        gaps = [k for k in range(len(expected)) if expected[:k] + expected[k + 1:] == actual]
    elif actual == expected:
        gaps = [len(expected)]
    else:
        gaps = []
    if not gaps:
        raise ValueError(f"Không xác định được nguồn Gemma2 v4 ({split}).")
    ambiguous = 0
    for i, text in enumerate(observed.text):
        if gaps[0] <= i < gaps[-1]:
            ambiguous += 1
            origin = None
        else:
            origin = sha256_norm(selected.text.iat[i + int(i >= gaps[-1])])
        _add_origin(mapping, split, "gemma2", text, origin)
    return {
        "restored_unique": len(observed) - ambiguous,
        "ambiguous": ambiguous,
        "cross_checked_tasks": sum(len(ck) for ck in checkpoints.values()),
    }


def legacy_origins(base, originals, folder, split, mapping):
    """Đối chiếu nguồn các bản ghi v4 và v4.2 thiếu mã băm."""
    checkpoints = {}
    paths = [*sorted((folder / "vi_partial_ds").glob("ckpt_aug_vi_*.csv")),
             *sorted((folder / "v42_extra").glob("ckpt_v42_*.csv"))]
    for path in paths:
        ck = read_csv(path, ["split", "orig_text", "generated_text", "llm_key", "gen_ok"])
        ck = ck[ck.split == split].copy()
        ck["gen_ok"] = ck.gen_ok.str.strip().str.lower().isin(["true", "1"])
        if path.name.startswith("ckpt_aug_vi_"):
            family = path.stem.removeprefix("ckpt_aug_vi_")
            if not ck.llm_key.eq(family).all():
                raise ValueError(f"Họ trong {path} không khớp tên tệp.")
            checkpoints[family] = ck
        forbidden = safety.forbidden_holdout_mask(ck)
        for row in ck[ck.gen_ok & ~forbidden].itertuples():
            _add_origin(mapping, split, row.llm_key, row.generated_text, sha256_norm(row.orig_text))

    if "gemma2" not in checkpoints and base.source.str.startswith("cf_gemma2_").any():
        if not {"falcon3", "llama32"} <= checkpoints.keys():
            raise ValueError("Cần checkpoint Llama và Falcon v4 để đối chiếu nguồn Gemma2.")
        return _recover_gemma2(base, originals, split, checkpoints, mapping)
    return {}


def _origin_hash(record, split, family, mapping):
    # CSV có thể mang trực tiếp mã băm, văn bản gốc hoặc chỉ liên kết qua checkpoint.
    key = (split, family, sha256_norm(record["text"]))
    candidates = set()
    if record.get("orig_sha256"):
        candidates.add(record["orig_sha256"])
    if record.get("orig_text"):
        candidates.add(sha256_norm(record["orig_text"]))
    if key in mapping:
        candidates.add(mapping[key])
    if not candidates:
        if family in NEW_MODELS:  # Retry cũ có thể chưa được ghi lại vào checkpoint.
            return None
        raise ValueError(f"Không có checkpoint chứng minh nguồn {family} trong {split}.")
    if len(candidates) != 1:
        raise ValueError(f"Nguồn mâu thuẫn trong {split} ({family}).")
    return candidates.pop()


def merge_files(base_csv, extra_csvs, raw_csv, split, reference):
    originals = read_csv(raw_csv, BASE_COLUMNS)
    base = read_csv(base_csv, BASE_COLUMNS + ["aug_type"])
    mapping = {}
    legacy = {}
    if "orig_sha256" not in base and safety.get_counterfactual_mask(base).any():
        legacy = legacy_origins(base, originals, base_csv.parent, split, mapping)
    extras = [_read_extra(path, split, mapping) for path in extra_csvs]
    dropped = Counter()
    blocked = safety.forbidden_holdout_mask(base)
    dropped["forbidden_metadata"] = int(blocked.sum())
    df = pd.concat([base.loc[~blocked], *extras], ignore_index=True).fillna("")
    if "split" in df and not df.split.isin(["", split]).all():
        raise ValueError(f"Sai nguồn {split}.")

    by_hash = {sha256_norm(r.text): r for r in originals.itertuples()}
    if len(by_hash) != len(originals):
        raise ValueError(f"Nguồn {split} có bản ghi trùng.")
    forbidden_ids = set(originals.loc[safety.forbidden_holdout_mask(originals), "text"].map(sha256_norm))
    unique = set()
    retained_ids = set()
    kept = []
    cleaned_preambles = 0
    # Xét bản gốc trước để một bản chép y nguyên của AI không thay thế mẫu Human.
    generated = safety.get_counterfactual_mask(df)
    records = df.to_dict("records")
    for idx in np.argsort(generated, kind="stable"):
        row = records[idx]
        text = row["text"].strip()
        label = row["label"]
        family = tag_ai_family(row["source"], row["aug_type"], label)
        if generated[idx]:
            if label != 1:
                raise ValueError("Bản viết lại phải mang nhãn AI.")
            origin = _origin_hash(row, split, family, mapping)
            if origin is None:
                dropped["unverified_origin"] += 1
                continue
            expected_label = int(row["aug_type"] == "paraphrase_ai")
            expected_source = row.get("orig_source") or row["source"].partition("|")[2]
        else:
            origin = sha256_norm(text)
            expected_label = label
            expected_source = row["source"]
        source = by_hash.get(origin)
        if (source is None or source.label != expected_label or source.genre != row["genre"]
                or (expected_source and expected_source != source.source)):
            raise ValueError(f"Nguồn sai tập, nhãn hoặc thể loại trong {split} ({family}, dòng {idx}).")
        if origin in forbidden_ids or (generated[idx] and origin not in retained_ids):
            dropped["excluded_origin"] += 1
            continue
        if family in NEW_MODELS:
            # Checkpoint dùng mã băm đầu ra thô. Chỉ làm sạch sau khi xác minh
            # nguồn và trước khi đếm từ, kiểm tra trùng lặp.
            cleaned = clean_rewrite_preamble(text)
            cleaned_preambles += int(cleaned != text)
            text = cleaned
        words = text.split()
        normalized = safety.normalize_vi_text(text)
        if not normalized or (family in NEW_MODELS and len(words) < 18):
            dropped["invalid_text"] += 1
            continue
        if normalized in unique:
            dropped["duplicate"] += 1
            continue
        reason = reference.overlap(normalized)
        if reason:
            dropped[reason] += 1
            continue
        unique.add(normalized)
        if not generated[idx]:
            retained_ids.add(origin)
        row.update(
            text=text, orig_source=source.source, orig_sha256=origin, word_count=len(words),
            sample_weight=1.0, aug_model=NEW_MODELS.get(family, row.get("aug_model", "")),
        )
        kept.append((idx, row))

    out = pd.DataFrame([row for _, row in sorted(kept)], columns=OUTPUT_COLUMNS)
    tags = family_tags(out)
    for path, extra in zip(extra_csvs, extras):
        if extra.empty or not set(family_tags(extra)) <= set(tags):
            raise ValueError(f"Không có dữ liệu bổ sung hợp lệ từ {path} ({split}).")
    if split == "train":
        out = assign_v43_weights(out)
    # Giữ thứ tự và các cột v3 để huấn luyện lại mô hình neo với dữ liệu gốc.
    anchor = originals.loc[originals.text.map(sha256_norm).isin(retained_ids)].copy()
    return out, anchor, {
        "dropped": dict(dropped), "legacy_gemma2": legacy, "cleaned_preambles": cleaned_preambles,
    }


def build_dataset(args):
    data_dir = args.test_csv.parent
    reference = read_holdout(args.test_csv, args.holdout_dir or data_dir / "unseen_holdout")
    test_hashes = reference.hashes.copy()
    val, anchor_val, val_audit = merge_files(
        args.base_val, args.extra_vals, data_dir / "vietnamese_v3_val.csv", "val", reference,
    )
    reference.add(val.text)
    train, anchor_train, train_audit = merge_files(
        args.base_train, args.extra_trains, data_dir / "vietnamese_v3_train.csv", "train", reference,
    )
    del reference
    safety.assert_split_isolation(val, args.test_csv, train, data_dir=data_dir)
    train_hashes, val_hashes = safety.text_digests(train), safety.text_digests(val)
    overlaps = {
        "train_val_origin_overlap": len(set(train.orig_sha256) & set(val.orig_sha256)),
        "train_val_sha256_overlap": len(train_hashes & val_hashes),
        "test_sha256_overlap": len((train_hashes | val_hashes) & test_hashes),
    }
    if any(overlaps.values()):
        raise ValueError(f"Dữ liệu giao nhau sau khi ghép {overlaps}.")
    tags_train, tags_val = family_tags(train), family_tags(val)
    if set(tags_train) & NEW_MODELS.keys() != set(tags_val) & NEW_MODELS.keys():
        raise ValueError("Các họ v4.3 không đồng nhất giữa train và validation.")
    summary = {
        "train_rows": len(train), "val_rows": len(val),
        "anchor_train_rows": len(anchor_train), "anchor_val_rows": len(anchor_val),
        "train_weight_human": float(train.loc[train.label == 0, "sample_weight"].sum()),
        "train_weight_ai": float(train.loc[train.label == 1, "sample_weight"].sum()),
        "train_weight_by_family": train.sample_weight.groupby(tags_train).sum().to_dict(),
        "train_families": tags_train.value_counts().to_dict(),
        "val_families": tags_val.value_counts().to_dict(),
        "train_audit": train_audit,
        "val_audit": val_audit,
        "near_duplicate_rule": {"word_ngram": 5, "min_shared": MIN_SHARED_GRAMS, "containment": MIN_CONTAINMENT},
        **overlaps,
    }
    return train, val, anchor_train, anchor_val, summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="Ghép dữ liệu VI v4.3 với đối chiếu nguồn")
    for option in ("base_train", "base_val", "test_csv", "out_train", "out_val"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--extra_trains", type=Path, nargs="+", required=True)
    parser.add_argument("--extra_vals", type=Path, nargs="+", required=True)
    parser.add_argument("--holdout_dir", type=Path)
    parser.add_argument("--out_summary", type=Path)
    parser.add_argument("--anchor_train_csv", type=Path)
    parser.add_argument("--anchor_val_csv", type=Path)
    args = parser.parse_args(argv)
    if bool(args.anchor_train_csv) != bool(args.anchor_val_csv):
        parser.error("Phải chỉ định đồng thời --anchor_train_csv và --anchor_val_csv.")
    csvs = [args.out_train, args.out_val, args.anchor_train_csv, args.anchor_val_csv]
    paths = [p.resolve() for p in [*csvs, args.out_summary] if p]
    if len(set(paths)) != len(paths) or any(path.exists() for path in paths):
        raise FileExistsError("Tệp đầu ra đã tồn tại hoặc trùng đường dẫn.")
    train, val, anchor_train, anchor_val, summary = build_dataset(args)
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
    for path, frame in zip(csvs, [train, val, anchor_train, anchor_val]):
        if path:
            frame.to_csv(path, mode="x", index=False, encoding="utf-8-sig")
    report = json.dumps(summary, indent=2, ensure_ascii=False)
    if args.out_summary:
        with args.out_summary.open("x", encoding="utf-8") as output:
            output.write(report + "\n")
    print(report)


if __name__ == "__main__":
    main()
